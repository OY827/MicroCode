from __future__ import annotations

import asyncio
import threading
from typing import Any, Callable

from langchain_core.messages import AIMessage, AIMessageChunk

from microcode.model.messages import agent_step_from_ai_message, to_langchain_messages
from microcode.tools.registry import ToolRegistry
from microcode.types import AgentStep, ChatMessage


class LangChainModelAdapter:
    """ModelAdapter whose next() calls an injected LangChain chat model."""

    def __init__(
        self,
        chat: Any,
        tools: ToolRegistry,
        *,
        config: Any = None,
        stream: bool = True,
        chat_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.chat = chat
        self.tools = tools
        self.config = config
        self.stream = stream
        self._chat_factory = chat_factory
        self._loop_lock = threading.Lock()
        self._default_loop: asyncio.AbstractEventLoop | None = None
        self._loop_chats: dict[int, tuple[asyncio.AbstractEventLoop, Any]] = {}

    def _chat_for_loop(self) -> Any:
        """Async HTTP clients are bound to the loop that first awaits them.

        Teammates and sub-agents run in their own threads and event loops. Reusing the
        parent chat client there raises "bound to a different event loop", so each loop
        gets its own chat instance built from the original model config.
        """

        if self._chat_factory is None:
            return self.chat
        loop = asyncio.get_running_loop()
        key = id(loop)
        with self._loop_lock:
            for stale_key, (stale_loop, _chat) in list(self._loop_chats.items()):
                if stale_loop.is_closed():
                    self._loop_chats.pop(stale_key, None)
            entry = self._loop_chats.get(key)
            if entry is not None and entry[0] is loop:
                return entry[1]
            if self._default_loop is None or self._default_loop is loop:
                self._default_loop = loop
                chat = self.chat
            else:
                chat = self._chat_factory()
            self._loop_chats[key] = (loop, chat)
            return chat

    def next(
        self,
        messages: list[ChatMessage],
        on_text_delta: Any = None,
        on_thinking_delta: Any = None,
    ) -> AgentStep:
        return self._complete(messages, bind_tools=True, on_text_delta=on_text_delta, on_thinking_delta=on_thinking_delta)

    def next_without_tools(
        self,
        messages: list[ChatMessage],
        on_text_delta: Any = None,
        on_thinking_delta: Any = None,
    ) -> AgentStep:
        """Summary calls must not see tool schemas."""

        return self._complete(messages, bind_tools=False, on_text_delta=on_text_delta, on_thinking_delta=on_thinking_delta)

    def _complete(
        self,
        messages: list[ChatMessage],
        *,
        bind_tools: bool,
        on_text_delta: Any = None,
        on_thinking_delta: Any = None,
    ) -> AgentStep:
        converted = to_langchain_messages(messages)
        runnable = self._bound(self.chat) if bind_tools else self.chat
        if self.stream and (on_text_delta is not None or on_thinking_delta is not None):
            return agent_step_from_ai_message(
                _consume_stream(runnable, converted, on_text_delta, on_thinking_delta)
            )
        return agent_step_from_ai_message(runnable.invoke(converted))

    async def anext(
        self,
        messages: list[ChatMessage],
        on_text_delta: Any = None,
        on_thinking_delta: Any = None,
    ) -> AgentStep:
        converted = to_langchain_messages(messages)
        chat = self._chat_for_loop()
        runnable = self._bound(chat)
        if self.stream and (on_text_delta is not None or on_thinking_delta is not None):
            if _chat_defines(chat, "_astream"):
                message = await _consume_astream(
                    runnable, converted, on_text_delta, on_thinking_delta
                )
            else:
                # Default astream falls back to a worker thread. Keep interrupts
                # inside that worker so the graph can still catch them.
                message = await asyncio.to_thread(
                    _consume_stream, runnable, converted, on_text_delta, on_thinking_delta
                )
            return agent_step_from_ai_message(message)
        if _chat_defines(chat, "_agenerate"):
            message = await runnable.ainvoke(converted)
        else:
            # Default ainvoke runs _generate in LangChain's executor. On Windows,
            # KeyboardInterrupt escaping that worker can cancel the event loop.
            message = await _ainvoke_interrupt_safe(runnable, converted)
        return agent_step_from_ai_message(message)

    def _bound(self, chat: Any | None = None) -> Any:
        target = self.chat if chat is None else chat
        listed = self.tools.list()
        if not listed:
            return target
        return target.bind_tools(listed)


def _chat_defines(chat: Any, name: str) -> bool:
    """True when this chat class overrides a LangChain async generation hook."""

    from langchain_core.language_models.chat_models import BaseChatModel

    method = getattr(type(chat), name, None)
    default = getattr(BaseChatModel, name, None)
    return callable(method) and method is not default


_INTERRUPT = object()


async def _ainvoke_interrupt_safe(runnable: Any, messages: list) -> Any:
    """Call the chat runnable without letting a worker KeyboardInterrupt kill the loop."""

    def body() -> Any:
        try:
            return runnable.invoke(messages)
        except KeyboardInterrupt:
            return _INTERRUPT

    result = await asyncio.to_thread(body)
    if result is _INTERRUPT:
        raise KeyboardInterrupt
    return result


def _consume_stream(
    runnable: Any,
    messages: list,
    on_text_delta,
    on_thinking_delta=None,
) -> AIMessage:
    chunks: list[AIMessageChunk] = []
    for chunk in runnable.stream(messages):
        piece = chunk if isinstance(chunk, AIMessageChunk) else AIMessageChunk(content=_chunk_text(chunk))
        thinking = _chunk_thinking(piece)
        if thinking and on_thinking_delta is not None:
            on_thinking_delta(thinking)
        text = _chunk_text(piece)
        if text and on_text_delta is not None:
            on_text_delta(text)
        chunks.append(piece)
    return _merge_stream_chunks(chunks)


async def _consume_astream(
    runnable: Any,
    messages: list,
    on_text_delta,
    on_thinking_delta=None,
) -> AIMessage:
    chunks: list[AIMessageChunk] = []
    async for chunk in runnable.astream(messages):
        piece = chunk if isinstance(chunk, AIMessageChunk) else AIMessageChunk(content=_chunk_text(chunk))
        thinking = _chunk_thinking(piece)
        if thinking and on_thinking_delta is not None:
            on_thinking_delta(thinking)
        text = _chunk_text(piece)
        if text and on_text_delta is not None:
            on_text_delta(text)
        chunks.append(piece)
    return _merge_stream_chunks(chunks)


def _merge_stream_chunks(chunks: list[AIMessageChunk]) -> AIMessage:
    """Merge stream chunks without summing cumulative usage metadata.

    Some OpenAI-compatible gateways attach running usage to every chunk. Adding chunks
    with ``+`` sums ``usage_metadata`` and can inflate input tokens by the chunk count.
    Keep the last non-zero usage report instead; content and tool calls still merge.
    """

    if not chunks:
        return AIMessage(content="")
    combined = chunks[0]
    for chunk in chunks[1:]:
        combined = combined + chunk
    usage: dict[str, Any] | None = None
    for chunk in chunks:
        candidate = getattr(chunk, "usage_metadata", None)
        if isinstance(candidate, dict) and (
            candidate.get("input_tokens") or candidate.get("output_tokens")
        ):
            usage = dict(candidate)
    if usage is not None:
        combined.usage_metadata = usage
    return combined


def _chunk_text(chunk: Any) -> str:
    content = getattr(chunk, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    return ""


def _chunk_thinking(chunk: Any) -> str:
    content = getattr(chunk, "content", "")
    parts: list[str] = []
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "thinking":
                text = str(block.get("thinking") or "")
                if text:
                    parts.append(text)
            elif block.get("type") == "redacted_thinking":
                parts.append("[redacted]")
    extra = getattr(chunk, "additional_kwargs", None) or {}
    if isinstance(extra, dict):
        raw = extra.get("thinking") or extra.get("reasoning_content")
        if isinstance(raw, str) and raw:
            parts.append(raw)
    return "".join(parts)
