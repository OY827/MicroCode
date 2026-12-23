from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk

from microcode.model.messages import agent_step_from_ai_message, to_langchain_messages
from microcode.tools.registry import ToolRegistry
from microcode.types import AgentStep, ChatMessage


class LangChainModelAdapter:
    """ModelAdapter whose next() calls an injected LangChain chat model."""

    def __init__(self, chat: Any, tools: ToolRegistry, *, config: Any = None, stream: bool = True) -> None:
        self.chat = chat
        self.tools = tools
        self.config = config
        self.stream = stream

    def next(
        self,
        messages: list[ChatMessage],
        on_text_delta: Any = None,
        on_thinking_delta: Any = None,
    ) -> AgentStep:
        converted = to_langchain_messages(messages)
        runnable = self._bound()
        if self.stream and (on_text_delta is not None or on_thinking_delta is not None):
            return agent_step_from_ai_message(
                _consume_stream(runnable, converted, on_text_delta, on_thinking_delta)
            )
        return agent_step_from_ai_message(runnable.invoke(converted))

    def _bound(self) -> Any:
        listed = self.tools.list()
        if not listed:
            return self.chat
        return self.chat.bind_tools(listed)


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
    if not chunks:
        return AIMessage(content="")
    combined = chunks[0]
    for chunk in chunks[1:]:
        combined = combined + chunk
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
