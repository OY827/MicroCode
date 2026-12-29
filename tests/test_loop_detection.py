from __future__ import annotations

from pathlib import Path

import pytest
from langgraph.errors import GraphRecursionError

from microcode.agent.graph import compile_turn_graph
from microcode.agent.loop import run_agent_turn
from microcode.agent.loop_guard import (
    LOOP_DETECTED_MESSAGE,
    LOOP_DETECTED_REASON,
    LoopGuardState,
    call_signature,
    guard_from_dict,
    initial_guard_state,
    is_unknown_tool_output,
    observe_tool_result,
)
from microcode.agent.tape import TurnTape, load_tape
from microcode.model.messages import to_langchain_messages
from microcode.session.graph_store import open_graph_saver
from microcode.session.plan import PLAN_ONLY_MESSAGE
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
from microcode.types import AgentStep
from microcode.workspace.mcp_catalog import McpCatalog


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self.steps = list(steps)
        self.calls = 0
        self.seen: list[list[dict]] = []

    def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
        self.seen.append(list(messages))
        if self.calls >= len(self.steps):
            raise AssertionError("model called after the turn should have ended")
        step = self.steps[self.calls]
        self.calls += 1
        return step


def _call(name: str, call_id: str, payload: dict | None = None) -> dict:
    return {"id": call_id, "toolName": name, "input": payload if payload is not None else {}}


def _failing_tool(name: str = "fail_tool", log: list | None = None) -> ToolDefinition:
    def run(input_data, _context) -> ToolResult:
        if log is not None:
            log.append(dict(input_data))
        return ToolResult(ok=False, output=f"{name} error: nope")

    return ToolDefinition(
        name=name,
        description=name,
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=run,
    )


def _echo_tool(log: list | None = None) -> ToolDefinition:
    def run(input_data, _context) -> ToolResult:
        if log is not None:
            log.append(dict(input_data))
        return ToolResult(ok=True, output=f"echo:{input_data}")

    return ToolDefinition(
        name="echo",
        description="echo",
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=run,
    )


def _run(
    model: ScriptedModel,
    tools: ToolRegistry,
    tmp_path: Path,
    *,
    engine: str = "graph",
    **kwargs,
):
    events: list[dict] = []
    printed: list[str] = []
    persisted: list[dict] = []
    tape = TurnTape(tmp_path, session_id="session-1")
    messages = run_agent_turn(
        model=model,
        tools=tools,
        messages=[{"role": "user", "content": "go"}],
        cwd=str(tmp_path),
        engine=engine,
        tape=tape,
        on_event=events.append,
        on_assistant_message=printed.append,
        on_message_append=persisted.extend,
        **kwargs,
    )
    return messages, events, printed, persisted


def _stops(events: list[dict]) -> list[dict]:
    return [event for event in events if event.get("type") == "stop"]


def _results(messages: list[dict]) -> list[dict]:
    return [message for message in messages if message.get("role") == "tool_result"]


# ---------------------------------------------------------------------------
# Shared guard unit tests (4.1)
# ---------------------------------------------------------------------------


def test_guard_unknown_count_increments_and_resets_on_known_tools() -> None:
    state = initial_guard_state()
    assert state == LoopGuardState()

    first = observe_tool_result(
        state,
        tool_name="missing_tool",
        input_data={"path": "a"},
        ok=False,
        output="Unknown tool: missing_tool",
    )
    assert first.state.unknown_count == 1
    assert first.triggered is False

    second = observe_tool_result(
        first.state,
        tool_name="missing_tool",
        input_data={"path": "b"},
        ok=False,
        output="Unknown tool: missing_tool",
    )
    assert second.state.unknown_count == 2
    assert second.triggered is False

    reset = observe_tool_result(
        second.state,
        tool_name="read_file",
        input_data={"path": "x"},
        ok=False,
        output="read_file error: denied",
    )
    assert reset.state.unknown_count == 0
    assert reset.triggered is False

    hidden = observe_tool_result(
        reset.state,
        tool_name="hidden_mcp",
        input_data={},
        ok=False,
        output="hidden_mcp is not discovered. Call ToolSearch with query 'select:hidden_mcp' first.",
    )
    assert hidden.state.unknown_count == 0
    assert hidden.triggered is False


def test_guard_threshold_is_three_and_message_mentions_both_conditions() -> None:
    state = initial_guard_state()
    outcomes = []
    for index in range(3):
        outcome = observe_tool_result(
            state,
            tool_name=f"missing_{index}",
            input_data={"n": index},
            ok=False,
            output="Unknown tool: missing",
        )
        state = outcome.state
        outcomes.append(outcome)
    assert [item.triggered for item in outcomes] == [False, False, True]
    assert outcomes[-1].reason == LOOP_DETECTED_REASON
    assert outcomes[-1].detail == "unknown_tool"
    assert outcomes[-1].message == LOOP_DETECTED_MESSAGE
    assert "unknown" in LOOP_DETECTED_MESSAGE.lower()
    assert "failed" in LOOP_DETECTED_MESSAGE.lower()
    assert "repeated" in LOOP_DETECTED_MESSAGE.lower()


def test_guard_failure_signature_respects_key_order_and_resets() -> None:
    assert call_signature("tool", {"a": 1, "b": 2}) == call_signature(
        "tool", {"b": 2, "a": 1}
    )
    assert call_signature("tool", {"a": 1}) != call_signature("other", {"a": 1})

    state = initial_guard_state()
    first = observe_tool_result(
        state, tool_name="tool", input_data={"a": 1, "b": 2}, ok=False, output="bad"
    )
    second = observe_tool_result(
        first.state, tool_name="tool", input_data={"b": 2, "a": 1}, ok=False, output="bad"
    )
    assert first.state.failure_count == 1
    assert second.state.failure_count == 2
    assert second.triggered is False

    changed = observe_tool_result(
        second.state, tool_name="tool", input_data={"a": 9}, ok=False, output="bad"
    )
    assert changed.state.failure_count == 1
    assert changed.triggered is False

    third = observe_tool_result(
        changed.state, tool_name="tool", input_data={"a": 9}, ok=False, output="bad"
    )
    assert third.state.failure_count == 2

    success = observe_tool_result(
        third.state, tool_name="tool", input_data={"a": 9}, ok=True, output="ok"
    )
    assert success.state.failure_count == 0
    assert success.state.failure_signature == ""
    assert success.triggered is False

    again = observe_tool_result(
        success.state, tool_name="tool", input_data={"a": 9}, ok=False, output="bad"
    )
    assert again.state.failure_count == 1
    assert again.triggered is False


def test_guard_repeated_failure_threshold_and_state_roundtrip() -> None:
    state = initial_guard_state()
    for _ in range(2):
        outcome = observe_tool_result(
            state, tool_name="tool", input_data={"a": 1}, ok=False, output="bad"
        )
        state = outcome.state
        assert outcome.triggered is False
    triggered = observe_tool_result(
        state, tool_name="tool", input_data={"a": 1}, ok=False, output="bad"
    )
    assert triggered.triggered is True
    assert triggered.detail == "repeated_failure"
    assert triggered.reason == LOOP_DETECTED_REASON

    restored = guard_from_dict(triggered.state.to_dict())
    assert restored == triggered.state
    assert guard_from_dict(None) == initial_guard_state()
    assert guard_from_dict({"unknown_count": "bad"}) == initial_guard_state()
    assert is_unknown_tool_output("Unknown tool: x")
    assert not is_unknown_tool_output("x is not discovered. Call ToolSearch first.")


# ---------------------------------------------------------------------------
# Graph engine integration (4.2)
# ---------------------------------------------------------------------------


def test_graph_stops_after_three_rounds_of_unknown_tools(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "1", {})]),
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "2", {})]),
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "3", {})]),
            AgentStep(type="assistant", content="should not run"),
        ]
    )
    tools = ToolRegistry([_echo_tool()])
    messages, events, printed, persisted = _run(model, tools, tmp_path)

    assert model.calls == 3
    assert [item["content"] for item in _results(messages)] == [
        "Unknown tool: missing_tool",
        "Unknown tool: missing_tool",
        "Unknown tool: missing_tool",
    ]
    assert messages[-1] == {"role": "assistant", "content": LOOP_DETECTED_MESSAGE}
    assert printed == [LOOP_DETECTED_MESSAGE]
    assert any(
        item.get("role") == "assistant" and item.get("content") == LOOP_DETECTED_MESSAGE
        for item in persisted
    )
    stops = _stops(events)
    assert len(stops) == 1
    assert stops[0]["reason"] == LOOP_DETECTED_REASON
    assert stops[0]["detail"] == "unknown_tool"
    assert any(
        event.get("type") == "final" and event.get("text") == LOOP_DETECTED_MESSAGE
        for event in events
    )
    assert len([event for event in events if event.get("type") == "tool_result"]) == 3
    rows = load_tape(tmp_path)
    assert any(
        row.get("kind") == "stop"
        and row.get("reason") == LOOP_DETECTED_REASON
        and row.get("detail") == "unknown_tool"
        for row in rows
    )
    assert len([row for row in rows if row.get("kind") == "tool"]) == 3


def test_graph_known_tool_success_resets_unknown_count(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "1")]),
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "2")]),
            AgentStep(type="tool_calls", calls=[_call("echo", "3", {"text": "ok"})]),
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "4")]),
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "5")]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    tools = ToolRegistry([_echo_tool()])
    messages, events, _printed, _persisted = _run(model, tools, tmp_path)

    assert model.calls == 6
    assert messages[-1] == {"role": "assistant", "content": "done"}
    assert any(item["content"].startswith("echo:") for item in _results(messages))
    assert all(stop["reason"] != LOOP_DETECTED_REASON for stop in _stops(events))


def test_graph_stops_after_three_identical_failed_calls(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "1", {"path": "a"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "2", {"path": "a"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "3", {"path": "a"})]),
            AgentStep(type="assistant", content="should not run"),
        ]
    )
    messages, events, printed, _persisted = _run(
        model, ToolRegistry([_failing_tool()]), tmp_path
    )

    assert model.calls == 3
    assert len(_results(messages)) == 3
    assert all(item["isError"] is True for item in _results(messages))
    assert messages[-1] == {"role": "assistant", "content": LOOP_DETECTED_MESSAGE}
    assert printed == [LOOP_DETECTED_MESSAGE]
    stop = _stops(events)[-1]
    assert stop["reason"] == LOOP_DETECTED_REASON
    assert stop["detail"] == "repeated_failure"


def test_graph_changed_params_and_success_reset_failure_count(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "1", {"path": "a"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "2", {"path": "a"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "3", {"path": "b"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "4", {"path": "b"})]),
            AgentStep(type="tool_calls", calls=[_call("echo", "5", {"text": "ok"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "6", {"path": "a"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "7", {"path": "a"})]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    messages, events, _printed, _persisted = _run(
        model, ToolRegistry([_failing_tool(), _echo_tool()]), tmp_path
    )

    assert model.calls == 8
    assert messages[-1] == {"role": "assistant", "content": "done"}
    assert all(stop["reason"] != LOOP_DETECTED_REASON for stop in _stops(events))


def test_graph_key_order_counts_as_same_failed_signature(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "1", {"a": 1, "b": 2})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "2", {"b": 2, "a": 1})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "3", {"a": 1, "b": 2})]),
            AgentStep(type="assistant", content="should not run"),
        ]
    )
    messages, events, _printed, _persisted = _run(
        model, ToolRegistry([_failing_tool()]), tmp_path
    )

    assert model.calls == 3
    assert messages[-1]["content"] == LOOP_DETECTED_MESSAGE
    assert _stops(events)[-1]["detail"] == "repeated_failure"


def test_graph_stops_mid_response_before_later_write_batch(tmp_path: Path) -> None:
    ran: list[str] = []

    def run_write(input_data, _context) -> ToolResult:
        ran.append(str(input_data))
        return ToolResult(ok=True, output="written")

    write_tool = ToolDefinition(
        name="write_tool",
        description="write",
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=run_write,
    )
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _call("missing_tool", "1"),
                    _call("missing_tool", "2"),
                    _call("missing_tool", "3"),
                    _call("write_tool", "4", {"path": "notes.txt"}),
                ],
            ),
            AgentStep(type="assistant", content="should not run"),
        ]
    )
    messages, events, _printed, _persisted = _run(
        model, ToolRegistry([write_tool]), tmp_path
    )

    assert model.calls == 1
    assert ran == []
    assert [item["toolName"] for item in _results(messages)] == [
        "missing_tool",
        "missing_tool",
        "missing_tool",
    ]
    assert messages[-1]["content"] == LOOP_DETECTED_MESSAGE
    assert _stops(events)[-1]["reason"] == LOOP_DETECTED_REASON


def test_graph_known_read_in_same_response_resets_unknown_count(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _call("missing_tool", "1"),
                    _call("missing_tool", "2"),
                    _call("echo", "3", {"text": "ok"}),
                    _call("missing_tool", "4"),
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )
    messages, events, _printed, _persisted = _run(
        model, ToolRegistry([_echo_tool()]), tmp_path
    )

    assert model.calls == 2
    assert [item["toolName"] for item in _results(messages)] == [
        "missing_tool",
        "missing_tool",
        "echo",
        "missing_tool",
    ]
    assert messages[-1] == {"role": "assistant", "content": "done"}
    assert all(stop["reason"] != LOOP_DETECTED_REASON for stop in _stops(events))


def test_graph_plan_only_blocked_writes_count_as_repeated_failure(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": str(index),
                        "toolName": "write_file",
                        "input": {"path": "notes.txt", "content": "x"},
                    }
                ],
            )
            for index in range(1, 4)
        ]
        + [AgentStep(type="assistant", content="should not run")]
    )
    tools = create_default_tool_registry(str(tmp_path))
    messages, events, _printed, _persisted = _run(
        model, tools, tmp_path, plan_only=True
    )

    assert model.calls == 3
    results = _results(messages)
    assert len(results) == 3
    assert all(PLAN_ONLY_MESSAGE in item["content"] or "Close plan-only" in item["content"] for item in results)
    assert messages[-1]["content"] == LOOP_DETECTED_MESSAGE
    assert _stops(events)[-1]["detail"] == "repeated_failure"
    assert not (tmp_path / "notes.txt").exists()


def test_graph_tool_exception_counts_as_repeated_failure(tmp_path: Path) -> None:
    def broken(_input, _context) -> ToolResult:
        raise RuntimeError("boom")

    tools = ToolRegistry(
        [
            ToolDefinition(
                name="broken_tool",
                description="broken",
                input_schema={"type": "object", "properties": {}},
                validator=lambda value: value,
                run=broken,
            )
        ]
    )
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("broken_tool", str(index))])
            for index in range(1, 4)
        ]
        + [AgentStep(type="assistant", content="should not run")]
    )
    messages, events, _printed, _persisted = _run(model, tools, tmp_path)

    assert model.calls == 3
    assert [item["content"] for item in _results(messages)] == ["broken_tool error: boom"] * 3
    assert messages[-1]["content"] == LOOP_DETECTED_MESSAGE
    assert _stops(events)[-1]["detail"] == "repeated_failure"


def test_graph_hidden_mcp_hints_do_not_count_as_unknown(tmp_path: Path) -> None:
    hidden = ToolDefinition(
        name="hidden_mcp",
        description="hidden",
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=lambda _input, _context: ToolResult(ok=True, output="ok"),
    )
    tools = ToolRegistry([hidden])
    tools.mcp_catalog = McpCatalog([hidden])
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("hidden_mcp", "1", {"q": "a"})]),
            AgentStep(type="tool_calls", calls=[_call("hidden_mcp", "2", {"q": "b"})]),
            AgentStep(type="tool_calls", calls=[_call("hidden_mcp", "3", {"q": "c"})]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    messages, events, _printed, _persisted = _run(model, tools, tmp_path)

    assert model.calls == 4
    results = _results(messages)
    assert len(results) == 3
    assert all("not discovered" in item["content"] for item in results)
    assert all("Unknown tool" not in item["content"] for item in results)
    assert messages[-1] == {"role": "assistant", "content": "done"}
    assert all(stop["reason"] != LOOP_DETECTED_REASON for stop in _stops(events))


def test_graph_checkpoint_resume_preserves_guard_counts_and_new_turn_resets(
    tmp_path: Path,
) -> None:
    class CountingModel:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            self.calls += 1
            if self.calls == 1:
                return AgentStep(
                    type="tool_calls",
                    calls=[
                        _call("missing_tool", "1", {"i": 1}),
                        _call("missing_tool", "2", {"i": 2}),
                        _call("missing_tool", "3", {"i": 3}),
                    ],
                )
            return AgentStep(type="assistant", content="should not run")

    model = CountingModel()
    tools = ToolRegistry([])
    with open_graph_saver(str(tmp_path)) as saver:
        app = compile_turn_graph(
            model=model, tools=tools, cwd=str(tmp_path), checkpointer=saver
        )
        config = {"configurable": {"thread_id": "thread-1"}, "recursion_limit": 3}
        with pytest.raises(GraphRecursionError):
            app.invoke(
                {
                    "messages": to_langchain_messages([{"role": "user", "content": "go"}]),
                    "step": 0,
                    "pending": [],
                    "route": "model",
                    "outputs": None,
                    "batches": [],
                    "loop_guard": initial_guard_state().to_dict(),
                },
                config=config,
            )
        paused = app.get_state(config)
    assert paused.next == ("tools",)
    assert paused.values["loop_guard"]["unknown_count"] == 2
    assert [item["id"] for item in paused.values["pending"]] == ["3"]

    events: list[dict] = []
    resumed = run_agent_turn(
        model=model,
        tools=tools,
        messages=[{"role": "user", "content": "go"}],
        cwd=str(tmp_path),
        thread_id="thread-1",
        on_event=events.append,
    )
    assert model.calls == 1
    assert [item["content"] for item in _results(resumed)] == [
        "Unknown tool: missing_tool",
        "Unknown tool: missing_tool",
        "Unknown tool: missing_tool",
    ]
    assert resumed[-1]["content"] == LOOP_DETECTED_MESSAGE
    assert _stops(events)[-1]["reason"] == LOOP_DETECTED_REASON

    next_model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "4", {"i": 4})]),
            AgentStep(type="assistant", content="recovered"),
        ]
    )
    next_events: list[dict] = []
    reset = run_agent_turn(
        model=next_model,
        tools=tools,
        messages=[*resumed, {"role": "user", "content": "new turn"}],
        cwd=str(tmp_path),
        thread_id="thread-1",
        on_event=next_events.append,
    )
    assert next_model.calls == 2
    assert reset[-1] == {"role": "assistant", "content": "recovered"}
    assert all(stop["reason"] != LOOP_DETECTED_REASON for stop in _stops(next_events))


# ---------------------------------------------------------------------------
# Sync loop engine (4.3)
# ---------------------------------------------------------------------------


def test_sync_loop_engine_stops_after_three_unknown_tools_like_graph(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "1", {})]),
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "2", {})]),
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "3", {})]),
            AgentStep(type="assistant", content="should not run"),
        ]
    )
    messages, events, printed, persisted = _run(
        model, ToolRegistry([]), tmp_path, engine="loop"
    )

    assert model.calls == 3
    assert [item["content"] for item in _results(messages)] == [
        "Unknown tool: missing_tool",
        "Unknown tool: missing_tool",
        "Unknown tool: missing_tool",
    ]
    assert messages[-1] == {"role": "assistant", "content": LOOP_DETECTED_MESSAGE}
    assert printed == [LOOP_DETECTED_MESSAGE]
    assert any(
        item.get("role") == "assistant" and item.get("content") == LOOP_DETECTED_MESSAGE
        for item in persisted
    )
    assert [event for event in events if event.get("type") == "stop"] == [
        {
            "type": "stop",
            "reason": LOOP_DETECTED_REASON,
            "detail": "unknown_tool",
        }
    ]
    assert any(
        event.get("type") == "final" and event.get("text") == LOOP_DETECTED_MESSAGE
        for event in events
    )
    rows = load_tape(tmp_path)
    assert any(
        row.get("kind") == "stop" and row.get("reason") == LOOP_DETECTED_REASON
        for row in rows
    )


def test_sync_loop_engine_allows_two_abnormal_calls_and_recovers(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "1")]),
            AgentStep(type="tool_calls", calls=[_call("missing_tool", "2")]),
            AgentStep(type="tool_calls", calls=[_call("echo", "3", {"text": "ok"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "4", {"path": "a"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "5", {"path": "a"})]),
            AgentStep(type="assistant", content="done"),
        ]
    )
    messages, events, _printed, _persisted = _run(
        model, ToolRegistry([_failing_tool(), _echo_tool()]), tmp_path, engine="loop"
    )

    assert model.calls == 6
    assert messages[-1] == {"role": "assistant", "content": "done"}
    assert all(stop["reason"] != LOOP_DETECTED_REASON for stop in _stops(events))


def test_sync_loop_engine_repeated_failure_matches_graph_message(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "1", {"path": "a"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "2", {"path": "a"})]),
            AgentStep(type="tool_calls", calls=[_call("fail_tool", "3", {"path": "a"})]),
            AgentStep(type="assistant", content="should not run"),
        ]
    )
    messages, events, printed, _persisted = _run(
        model, ToolRegistry([_failing_tool()]), tmp_path, engine="loop"
    )

    assert model.calls == 3
    assert messages[-1]["content"] == LOOP_DETECTED_MESSAGE
    assert printed == [LOOP_DETECTED_MESSAGE]
    assert _stops(events)[-1]["detail"] == "repeated_failure"
