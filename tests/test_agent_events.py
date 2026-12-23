import time

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from pydantic import ConfigDict

from microcode.agent.graph import run_graph_turn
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


class ScriptedSteps:
    def __init__(self, steps: list[AgentStep]) -> None:
        self.steps = list(steps)
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None, on_thinking_delta=None) -> AgentStep:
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


def _collect(model, tools=None, messages=None, **kwargs):
    events: list[dict] = []
    result = run_graph_turn(
        model=model,
        tools=tools or _echo_registry(),
        messages=messages or [{"role": "user", "content": "say hi"}],
        cwd=".",
        on_event=events.append,
        **kwargs,
    )
    return result, events


def _types(events: list[dict]) -> list[str]:
    return [str(item.get("type")) for item in events]


def test_react_ends_without_tools_and_continues_after_tool_results() -> None:
    ran: list = []
    model = ScriptedSteps(
        [
            AgentStep(type="tool_calls", calls=[{"id": "1", "toolName": "echo", "input": {"text": "hi"}}]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    messages, events = _collect(model, tools=_echo_registry(ran))
    assert ran == [{"text": "hi"}]
    assert messages[-1]["content"] == "done"
    assert model.calls == 2
    stop = next(item for item in events if item["type"] == "stop")
    assert stop["reason"] == "no_tool_calls"


def test_tools_wait_for_complete_streamed_response() -> None:
    ran_at: list[float] = []
    stream_ended_at: list[float] = []

    class SlowStream(BaseChatModel):
        model_config = ConfigDict(arbitrary_types_allowed=True)

        @property
        def _llm_type(self) -> str:
            return "slow-stream"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
            raise AssertionError("stream path should be used")

        async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
            for chunk in self._stream(messages, stop=stop, run_manager=run_manager, **kwargs):
                yield chunk

        def _stream(self, messages, stop=None, run_manager=None, **kwargs):
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        {"name": "echo", "args": '{"text":', "id": "1", "index": 0, "type": "tool_call_chunk"}
                    ],
                )
            )
            time.sleep(0.05)
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        {"name": None, "args": '"hi"}', "id": None, "index": 0, "type": "tool_call_chunk"}
                    ],
                )
            )
            stream_ended_at.append(time.perf_counter())

    def run_echo(input_data: dict, _context) -> ToolResult:
        ran_at.append(time.perf_counter())
        assert stream_ended_at, "tool ran before the model stream finished"
        return ToolResult(ok=True, output=f"echo:{input_data['text']}")

    tools = ToolRegistry(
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
    adapter = LangChainModelAdapter(SlowStream(), tools, stream=True)
    replies = {"n": 0}

    class OnceThenDone:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            replies["n"] += 1
            if replies["n"] == 1:
                return adapter.next(messages, on_text_delta=on_text_delta, on_thinking_delta=on_thinking_delta)
            return AgentStep(type="assistant", content="done")

        async def anext(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            replies["n"] += 1
            if replies["n"] == 1:
                return await adapter.anext(
                    messages, on_text_delta=on_text_delta, on_thinking_delta=on_thinking_delta
                )
            return AgentStep(type="assistant", content="done")

    messages, _events = _collect(OnceThenDone(), tools=tools)
    assert ran_at
    assert messages[-1]["content"] == "done"


def test_events_include_user_text_tools_and_final() -> None:
    model = ScriptedSteps(
        [
            AgentStep(
                type="tool_calls",
                content="looking",
                calls=[{"id": "1", "toolName": "echo", "input": {"text": "hi"}}],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )
    _messages, events = _collect(model)
    kinds = _types(events)
    assert "user_message" in kinds
    assert "text" in kinds
    assert "tool_start" in kinds
    assert "tool_result" in kinds
    assert "final" in kinds
    assert events[0]["type"] == "user_message"
    assert events[0]["text"] == "say hi"
    start = next(item for item in events if item["type"] == "tool_start")
    assert start["name"] == "echo"
    result = next(item for item in events if item["type"] == "tool_result")
    assert result["output"] == "echo:hi"
    final = next(item for item in events if item["type"] == "final")
    assert final["text"] == "done"


def test_thinking_events_and_replay_are_unchanged() -> None:
    thinking = [{"type": "thinking", "thinking": "look around", "signature": "sig-1"}]
    seen: list[list] = []

    class ThinkThenAnswer:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            seen.append(list(messages))
            if len(seen) == 1:
                if on_thinking_delta is not None:
                    on_thinking_delta("look around")
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "1", "toolName": "echo", "input": {"text": "hi"}}],
                    thinking=thinking,
                )
            return AgentStep(type="assistant", content="done")

    _messages, events = _collect(ThinkThenAnswer())
    thinking_events = [item for item in events if item["type"] == "thinking"]
    assert thinking_events
    assert thinking_events[0]["text"] == "look around"
    call = next(item for item in seen[1] if item["role"] == "assistant_tool_call")
    assert call["thinking"] == thinking

    silent = ScriptedSteps([AgentStep(type="assistant", content="plain")])
    _plain, plain_events = _collect(silent, messages=[{"role": "user", "content": "hi"}])
    assert not any(item["type"] == "thinking" for item in plain_events)


def test_stop_reason_covers_end_max_cancel_error_and_missing_provider_field() -> None:
    _messages, ended = _collect(ScriptedSteps([AgentStep(type="assistant", content="ok")]))
    assert next(item for item in ended if item["type"] == "stop")["reason"] == "no_tool_calls"

    _messages, provider = _collect(
        ScriptedSteps([AgentStep(type="assistant", content="ok", stop_reason="end_turn")])
    )
    assert next(item for item in provider if item["type"] == "stop")["reason"] == "end_turn"

    looping = ScriptedSteps(
        [
            AgentStep(type="tool_calls", calls=[{"id": "1", "toolName": "echo", "input": {"text": "a"}}]),
            AgentStep(type="tool_calls", calls=[{"id": "2", "toolName": "echo", "input": {"text": "b"}}]),
        ]
    )
    _messages, capped = _collect(looping, max_steps=1)
    assert next(item for item in capped if item["type"] == "stop")["reason"] == "max_steps"

    class Boom:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            raise RuntimeError("401 unauthorized")

    _messages, failed = _collect(Boom())
    assert next(item for item in failed if item["type"] == "error")
    assert next(item for item in failed if item["type"] == "stop")["reason"] == "error"

    class Halt:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            raise KeyboardInterrupt

    _messages, cancelled = _collect(Halt())
    assert next(item for item in cancelled if item["type"] == "stop")["reason"] == "cancelled"


def test_scripted_langchain_message_keeps_provider_stop_reason() -> None:
    chat = ScriptedChatModel(
        replies=[
            AIMessage(
                content="hello",
                response_metadata={"stop_reason": "end_turn"},
            )
        ]
    )
    adapter = LangChainModelAdapter(chat, ToolRegistry([]), stream=False)
    step = adapter.next([{"role": "user", "content": "hi"}])
    assert step.stop_reason == "end_turn"
    assert step.type == "assistant"
