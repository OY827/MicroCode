import asyncio

from langchain_core.messages import AIMessage

from microcode.agent.graph import arun_graph_turn, run_graph_turn
from microcode.model.langchain import LangChainModelAdapter
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
from microcode.types import AgentStep, ChatMessage
from tests.test_lc_model import ScriptedChatModel


def _echo_registry(ran: list | None = None) -> ToolRegistry:
    seen = ran if ran is not None else []

    def run_echo(input_data: dict, _context) -> ToolResult:
        seen.append(dict(input_data))
        return ToolResult(ok=True, output=f"echo:{input_data['text']}")

    return ToolRegistry(
        [
            ToolDefinition(
                name="echo",
                description="echo tool",
                input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
                validator=lambda value: value,
                run=run_echo,
            )
        ]
    )


class ScriptedAsyncSteps:
    def __init__(self, steps: list[AgentStep]) -> None:
        self.steps = list(steps)
        self.calls = 0
        self.used_anext = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None, on_thinking_delta=None) -> AgentStep:
        raise AssertionError("default graph path should call anext")

    async def anext(self, messages: list[ChatMessage], on_text_delta=None, on_thinking_delta=None) -> AgentStep:
        self.used_anext += 1
        step = self.steps[self.calls]
        self.calls += 1
        if step.thinking and on_thinking_delta is not None:
            from microcode.agent.events import thinking_text

            shown = thinking_text(step.thinking)
            if shown:
                on_thinking_delta(shown)
        if step.content and on_text_delta is not None:
            on_text_delta(step.content)
        return step


def test_async_graph_ends_without_tools() -> None:
    model = ScriptedAsyncSteps([AgentStep(type="assistant", content="hello")])
    messages = asyncio.run(
        arun_graph_turn(
            model=model,
            tools=_echo_registry(),
            messages=[{"role": "user", "content": "hi"}],
            cwd=".",
        )
    )
    assert messages[-1]["content"] == "hello"
    assert model.used_anext == 1
    assert model.calls == 1


def test_async_graph_feeds_tool_result_back_to_model() -> None:
    ran: list = []
    model = ScriptedAsyncSteps(
        [
            AgentStep(type="tool_calls", calls=[{"id": "1", "toolName": "echo", "input": {"text": "hi"}}]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    messages = run_graph_turn(
        model=model,
        tools=_echo_registry(ran),
        messages=[{"role": "user", "content": "go"}],
        cwd=".",
    )
    assert ran == [{"text": "hi"}]
    assert messages[-1]["content"] == "done"
    assert model.calls == 2
    assert model.used_anext == 2


def test_async_stream_emits_text_and_thinking_events() -> None:
    thinking = [{"type": "thinking", "thinking": "plan", "signature": "sig"}]
    model = ScriptedAsyncSteps(
        [AgentStep(type="assistant", content="Hello", thinking=thinking)]
    )
    events: list[dict] = []
    run_graph_turn(
        model=model,
        tools=_echo_registry(),
        messages=[{"role": "user", "content": "hi"}],
        cwd=".",
        on_event=events.append,
    )
    types = [item["type"] for item in events]
    assert "thinking" in types
    assert "text" in types
    assert "final" in types
    assert next(item for item in events if item["type"] == "thinking")["text"] == "plan"


def test_tools_wait_until_async_stream_finishes() -> None:
    ran: list = []
    chat = ScriptedChatModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[{"name": "echo", "args": {"text": "hi"}, "id": "1", "type": "tool_call"}],
            ),
            AIMessage(content="done"),
        ]
    )
    adapter = LangChainModelAdapter(chat, _echo_registry(ran), stream=True)
    events: list[dict] = []
    messages = run_graph_turn(
        model=adapter,
        tools=_echo_registry(ran),
        messages=[{"role": "user", "content": "go"}],
        cwd=".",
        on_event=events.append,
        on_text_delta=lambda _chunk: None,
    )
    assert ran == [{"text": "hi"}]
    assert messages[-1]["content"] == "done"
    tool_starts = [item for item in events if item["type"] == "tool_start"]
    assert tool_starts
    assert tool_starts[0]["input"] == {"text": "hi"}


def test_adapter_anext_streams_text_deltas() -> None:
    chat = ScriptedChatModel(replies=[AIMessage(content="Hello")])
    adapter = LangChainModelAdapter(chat, ToolRegistry([]), stream=True)
    deltas: list[str] = []

    async def collect() -> AgentStep:
        return await adapter.anext([{"role": "user", "content": "hi"}], on_text_delta=deltas.append)

    step = asyncio.run(collect())
    assert deltas == ["Hello"]
    assert step.type == "assistant"
    assert step.content == "Hello"


def test_adapter_rebuilds_chat_client_per_event_loop(monkeypatch) -> None:
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessageChunk
    from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
    from pydantic import ConfigDict

    from microcode.model.config import ModelConfig
    from microcode.model.factory import create_model_adapter

    bound: dict[int, tuple[asyncio.AbstractEventLoop, asyncio.Event]] = {}
    built: list[object] = []

    class LoopBoundChat(BaseChatModel):
        model_config = ConfigDict(arbitrary_types_allowed=True)

        @property
        def _llm_type(self) -> str:
            return "loop-bound"

        def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])

        async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
            loop = asyncio.get_running_loop()
            entry = bound.get(id(self))
            if entry is None:
                event = asyncio.Event()
                bound[id(self)] = (loop, event)
                try:
                    await asyncio.wait_for(event.wait(), 0.01)
                except TimeoutError:
                    pass
            elif entry[0] is not loop:
                await entry[1].wait()
            yield ChatGenerationChunk(message=AIMessageChunk(content="ok"))

    def fake_build(config, protocol):
        chat = LoopBoundChat()
        built.append(chat)
        return chat

    monkeypatch.setattr("microcode.model.factory._build_chat_model", fake_build)
    adapter = create_model_adapter(
        ModelConfig(api_key="sk-test", base_url="https://example.test/v1", model="test-model"),
        ToolRegistry([]),
        stream=True,
    )
    first = asyncio.run(
        adapter.anext([{"role": "user", "content": "one"}], on_text_delta=lambda _chunk: None)
    )
    second = asyncio.run(
        adapter.anext([{"role": "user", "content": "two"}], on_text_delta=lambda _chunk: None)
    )
    assert first.content == "ok"
    assert second.content == "ok"
    assert len(built) == 2
    assert len({id(chat) for chat in built}) == 2
