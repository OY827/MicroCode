from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import ConfigDict

from microcode.model.langchain import LangChainModelAdapter
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
from microcode.types import ChatMessage


class ScriptedChatModel(BaseChatModel):
    replies: list[Any] = []
    cursor: int = 0
    bound_tools: list[Any] = []

    model_config = ConfigDict(arbitrary_types_allowed=True)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        self.bound_tools = list(tools)
        return self

    def _take(self) -> AIMessage:
        message = self.replies[self.cursor]
        self.cursor += 1
        return message

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._take())])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        message = self._take()
        text = message.content if isinstance(message.content, str) else ""
        if text:
            yield ChatGenerationChunk(
                message=AIMessageChunk(content=text, usage_metadata=message.usage_metadata)
            )
        if message.tool_calls:
            yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_calls=message.tool_calls))
        if not text and not message.tool_calls:
            yield ChatGenerationChunk(message=AIMessageChunk(content=""))

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        for chunk in self._stream(messages, stop=stop, run_manager=run_manager, **kwargs):
            yield chunk


def _echo_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            ToolDefinition(
                name="echo",
                description="echo tool",
                input_schema={
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
                validator=lambda value: value,
                run=lambda value, _context: ToolResult(ok=True, output=value["text"]),
            )
        ]
    )


def test_adapter_returns_assistant_text() -> None:
    chat = ScriptedChatModel(
        replies=[
            AIMessage(
                content="hello",
                usage_metadata={"input_tokens": 4, "output_tokens": 1, "total_tokens": 5},
            )
        ]
    )
    adapter = LangChainModelAdapter(chat, ToolRegistry([]), stream=False)
    step = adapter.next([{"role": "user", "content": "hi"}])
    assert step.type == "assistant"
    assert step.content == "hello"
    assert step.usage is not None
    assert step.usage.input_tokens == 4


def test_adapter_returns_tool_calls_and_binds_tools() -> None:
    chat = ScriptedChatModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[{"name": "echo", "args": {"text": "hi"}, "id": "1", "type": "tool_call"}],
            )
        ]
    )
    adapter = LangChainModelAdapter(chat, _echo_registry(), stream=False)
    step = adapter.next([{"role": "user", "content": "say hi"}])
    assert step.type == "tool_calls"
    assert step.calls == [{"id": "1", "toolName": "echo", "input": {"text": "hi"}}]
    assert chat.bound_tools[0].name == "echo"


def test_adapter_streams_text_deltas() -> None:
    chat = ScriptedChatModel(replies=[AIMessage(content="Hello")])
    adapter = LangChainModelAdapter(chat, ToolRegistry([]), stream=True)
    deltas: list[str] = []
    step = adapter.next([{"role": "user", "content": "hi"}], on_text_delta=deltas.append)
    assert deltas == ["Hello"]
    assert step.type == "assistant"
    assert step.content == "Hello"


def test_adapter_uses_last_stream_usage_instead_of_summing_chunks() -> None:
    class CumulativeUsageChat(ScriptedChatModel):
        def _stream(self, messages, stop=None, run_manager=None, **kwargs):
            for index, (text, out) in enumerate([("Hel", 1), ("lo", 2), ("!", 3)], start=1):
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content=text,
                        usage_metadata={
                            "input_tokens": 35,
                            "output_tokens": out,
                            "total_tokens": 35 + out,
                        },
                    )
                )

        def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Hello!"))])

    chat = CumulativeUsageChat()
    adapter = LangChainModelAdapter(chat, ToolRegistry([]), stream=True)
    deltas: list[str] = []
    step = adapter.next([{"role": "user", "content": "hi"}], on_text_delta=deltas.append)
    assert deltas == ["Hel", "lo", "!"]
    assert step.content == "Hello!"
    assert step.usage is not None
    assert step.usage.input_tokens == 35
    assert step.usage.output_tokens == 3


def test_adapter_streams_thinking_and_keeps_replay_blocks() -> None:
    thinking = [{"type": "thinking", "thinking": "plan", "signature": "sig"}]

    class ThinkingChat(ScriptedChatModel):
        def _stream(self, messages, stop=None, run_manager=None, **kwargs):
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content=[
                        {"type": "thinking", "thinking": "plan", "signature": "sig", "index": 0},
                        {"type": "text", "text": "Hello"},
                    ]
                )
            )

        def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
            return ChatResult(
                generations=[
                    ChatGeneration(
                        message=AIMessage(content=[*thinking, {"type": "text", "text": "Hello"}])
                    )
                ]
            )

    chat = ThinkingChat(replies=[AIMessage(content="unused")])
    adapter = LangChainModelAdapter(chat, ToolRegistry([]), stream=True)
    thinking_deltas: list[str] = []
    text_deltas: list[str] = []
    step = adapter.next(
        [{"role": "user", "content": "hi"}],
        on_text_delta=text_deltas.append,
        on_thinking_delta=thinking_deltas.append,
    )
    assert thinking_deltas == ["plan"]
    assert text_deltas == ["Hello"]
    assert step.thinking == thinking
    assert step.content == "Hello"


def test_adapter_passes_prior_tool_result() -> None:
    seen: list[ChatMessage] = []

    class RecordingChat(ScriptedChatModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
            seen.extend(messages)
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    chat = RecordingChat(replies=[AIMessage(content="done")])
    adapter = LangChainModelAdapter(chat, ToolRegistry([]), stream=False)
    adapter.next(
        [
            {"role": "user", "content": "go"},
            {
                "role": "assistant_tool_call",
                "toolUseId": "1",
                "toolName": "echo",
                "input": {"text": "x"},
            },
            {"role": "tool_result", "toolUseId": "1", "content": "echo:x"},
        ]
    )
    assert seen[0].content == "go"
    assert seen[1].tool_calls[0]["name"] == "echo"
    assert seen[2].content == "echo:x"
