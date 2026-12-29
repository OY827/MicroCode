import time

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from pydantic import ConfigDict

from microcode.agent.graph import run_graph_turn
from microcode.model.langchain import LangChainModelAdapter
from microcode.model.usage import UsageLedger
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
from microcode.types import AgentStep, ChatMessage, TokenUsage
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


def test_stop_reason_loop_detected_after_three_unknown_tools() -> None:
    from microcode.agent.loop_guard import LOOP_DETECTED_MESSAGE

    model = ScriptedSteps(
        [
            AgentStep(type="tool_calls", calls=[{"id": "1", "toolName": "missing_tool", "input": {}}]),
            AgentStep(type="tool_calls", calls=[{"id": "2", "toolName": "missing_tool", "input": {}}]),
            AgentStep(type="tool_calls", calls=[{"id": "3", "toolName": "missing_tool", "input": {}}]),
            AgentStep(type="assistant", content="should not run"),
        ]
    )
    messages, events = _collect(model)
    assert model.calls == 3
    assert messages[-1] == {"role": "assistant", "content": LOOP_DETECTED_MESSAGE}
    stop = next(item for item in events if item["type"] == "stop")
    assert stop["reason"] == "loop_detected"
    assert stop["detail"] == "unknown_tool"
    final = next(item for item in events if item["type"] == "final")
    assert final["text"] == LOOP_DETECTED_MESSAGE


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


def test_usage_event_reports_per_call_and_ledger_totals() -> None:
    ledger = UsageLedger()
    model = ScriptedSteps(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "echo", "input": {"text": "hi"}}],
                usage=TokenUsage(input_tokens=100, output_tokens=20),
            ),
            AgentStep(
                type="assistant",
                content="done",
                usage=TokenUsage(input_tokens=150, output_tokens=30),
            ),
        ]
    )
    _messages, events = _collect(model, usage=ledger)
    usage_events = [item for item in events if item["type"] == "usage"]
    assert len(usage_events) == 2
    first, second = usage_events
    assert first["input_tokens"] == 100
    assert first["output_tokens"] == 20
    assert first["total_input_tokens"] == 100
    assert first["total_output_tokens"] == 20
    assert first["calls"] == 1
    assert first["estimated"] is False
    assert second["input_tokens"] == 150
    assert second["output_tokens"] == 30
    assert second["total_input_tokens"] == 250
    assert second["total_output_tokens"] == 50
    assert second["calls"] == 2
    assert second["estimated"] is False
    assert ledger.input_tokens == 250
    assert ledger.output_tokens == 50
    assert ledger.calls == 2


def test_usage_event_estimates_tokens_and_accumulates_without_ledger() -> None:
    model = ScriptedSteps(
        [
            AgentStep(type="tool_calls", calls=[{"id": "1", "toolName": "echo", "input": {"text": "hi"}}]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    _messages, events = _collect(model)
    usage_events = [item for item in events if item["type"] == "usage"]
    assert len(usage_events) == 2
    first, second = usage_events
    assert first["estimated"] is True
    assert second["estimated"] is True
    assert first["input_tokens"] > 0
    assert first["output_tokens"] > 0
    assert first["calls"] == 1
    assert second["calls"] == 2
    assert second["total_input_tokens"] == first["total_input_tokens"] + second["input_tokens"]
    assert second["total_output_tokens"] == first["total_output_tokens"] + second["output_tokens"]
    assert second["total_input_tokens"] > first["total_input_tokens"]


def test_usage_event_emitted_once_after_overflow_retry() -> None:
    class OverflowOnce:
        def __init__(self) -> None:
            self.calls = 0

        def next_without_tools(self, messages, on_text_delta=None):
            return AgentStep(type="assistant", content="summary")

        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("prompt too long")
            return AgentStep(
                type="assistant",
                content="recovered",
                usage=TokenUsage(input_tokens=12, output_tokens=3),
            )

    model = OverflowOnce()
    _messages, events = _collect(model)
    assert model.calls == 2
    usage_events = [item for item in events if item["type"] == "usage"]
    assert len(usage_events) == 1
    assert usage_events[0]["input_tokens"] == 12
    assert usage_events[0]["output_tokens"] == 3
    assert usage_events[0]["calls"] == 1
    assert usage_events[0]["estimated"] is False


def _duration_registry(*definitions: ToolDefinition) -> ToolRegistry:
    return ToolRegistry(list(definitions))


def _timed_tool(
    name: str,
    *,
    delay: float = 0.04,
    error: bool = False,
    concurrency_safe: bool = False,
) -> ToolDefinition:
    def run(_input, _context) -> ToolResult:
        time.sleep(delay)
        if error:
            raise RuntimeError("boom")
        return ToolResult(ok=True, output=name)

    return ToolDefinition(
        name=name,
        description=name,
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=run,
        is_concurrency_safe=(lambda _input: True) if concurrency_safe else (lambda _input: False),
    )


def test_tool_result_event_has_duration_ms_on_serial_plan_unknown_and_error_paths() -> None:
    model = ScriptedSteps(
        [
            AgentStep(type="tool_calls", calls=[{"id": "1", "toolName": "echo", "input": {}}]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    _messages, serial_events = _collect(model, tools=_duration_registry(_timed_tool("echo")))
    serial = next(item for item in serial_events if item["type"] == "tool_result")
    assert isinstance(serial["duration_ms"], int)
    assert serial["duration_ms"] >= 15

    plan_model = ScriptedSteps(
        [
            AgentStep(type="tool_calls", calls=[{"id": "1", "toolName": "echo", "input": {}}]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    _messages, plan_events = _collect(
        plan_model,
        tools=_duration_registry(_timed_tool("echo")),
        plan_only=True,
    )
    blocked = next(item for item in plan_events if item["type"] == "tool_result")
    assert blocked["is_error"] is True
    assert isinstance(blocked["duration_ms"], int)
    assert blocked["duration_ms"] >= 0

    unknown_model = ScriptedSteps(
        [
            AgentStep(type="tool_calls", calls=[{"id": "1", "toolName": "missing_tool", "input": {}}]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    _messages, unknown_events = _collect(unknown_model, tools=_duration_registry(_timed_tool("echo")))
    unknown = next(item for item in unknown_events if item["type"] == "tool_result")
    assert unknown["is_error"] is True
    assert isinstance(unknown["duration_ms"], int)
    assert unknown["duration_ms"] >= 0

    error_model = ScriptedSteps(
        [
            AgentStep(type="tool_calls", calls=[{"id": "1", "toolName": "broken", "input": {}}]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    _messages, error_events = _collect(
        error_model,
        tools=_duration_registry(_timed_tool("broken", error=True)),
    )
    failed = next(item for item in error_events if item["type"] == "tool_result")
    assert failed["is_error"] is True
    assert isinstance(failed["duration_ms"], int)
    assert failed["duration_ms"] >= 15


def test_parallel_tool_results_include_real_duration_ms() -> None:
    model = ScriptedSteps(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {"id": "1", "toolName": "list_files", "input": {}},
                    {"id": "2", "toolName": "read_file", "input": {"path": "a.py"}},
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )
    tools = _duration_registry(
        _timed_tool("list_files", delay=0.05, concurrency_safe=True),
        _timed_tool("read_file", delay=0.05, concurrency_safe=True),
    )
    _messages, events = _collect(model, tools=tools)
    results = [item for item in events if item["type"] == "tool_result"]
    assert [item["name"] for item in results] == ["list_files", "read_file"]
    for item in results:
        assert isinstance(item["duration_ms"], int)
        assert item["duration_ms"] >= 20


def test_cli_and_tui_ignore_usage_event(capsys) -> None:
    from microcode.app.main import _print_event
    from microcode.tui.app import ScreenState, _tool_callbacks

    usage = {
        "type": "usage",
        "model": "mock",
        "input_tokens": 3,
        "output_tokens": 1,
        "total_input_tokens": 3,
        "total_output_tokens": 1,
        "calls": 1,
        "estimated": True,
    }
    _print_event(usage)
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""

    state = ScreenState()
    callbacks = _tool_callbacks(state, lambda: None)
    callbacks["on_event"](usage)
    assert state.transcript == []
