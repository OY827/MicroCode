from __future__ import annotations

import threading
import time
from pathlib import Path

from microcode.agent.loop import INTERRUPTED_MESSAGE, run_agent_turn
from microcode.session.plan import PLAN_ONLY_MESSAGE
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
from microcode.types import AgentStep


class RecordingModel:
    def __init__(self, steps: list[AgentStep], log: list[str] | None = None) -> None:
        self._steps = list(steps)
        self.calls = 0
        self.seen: list[list[dict]] = []
        self.log = log

    def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
        if self.log is not None:
            self.log.append("model")
        self.seen.append(list(messages))
        step = self._steps[self.calls]
        self.calls += 1
        return step


def _test_tool(
    name: str,
    log: list[str] | None = None,
    *,
    safe: bool = False,
    delay: float = 0.0,
    barrier: threading.Barrier | None = None,
    barrier_labels: frozenset[str] = frozenset(),
    interrupt_labels: frozenset[str] = frozenset(),
) -> ToolDefinition:
    def run(input_data: dict, _context) -> ToolResult:
        payload = input_data if isinstance(input_data, dict) else {}
        label = str(payload.get("label") or payload.get("path") or name)
        if label in interrupt_labels:
            if log is not None:
                log.append(f"interrupt:{label}")
            raise KeyboardInterrupt()
        if log is not None:
            log.append(f"start:{label}")
        try:
            if barrier is not None and (not barrier_labels or label in barrier_labels):
                barrier.wait(timeout=2.0)
            if delay:
                time.sleep(delay)
        except threading.BrokenBarrierError:
            if log is not None:
                log.append(f"broken:{label}")
            return ToolResult(ok=False, output=f"broken:{label}")
        if log is not None:
            log.append(f"end:{label}")
        return ToolResult(ok=True, output=f"{name}:{label}")

    return ToolDefinition(
        name=name,
        description=name,
        input_schema={"type": "object", "properties": {"label": {"type": "string"}}},
        validator=lambda value: value,
        run=run,
        is_concurrency_safe=(lambda _input: True) if safe else (lambda _input: False),
    )


def _tool_call(name: str, call_id: str, label: str) -> dict:
    return {"id": call_id, "toolName": name, "input": {"label": label}}


def _run(
    model,
    tools: ToolRegistry,
    *,
    engine: str = "graph",
    events: list[dict] | None = None,
    plan_only: bool = False,
    max_steps: int = 20,
    cwd: str = ".",
    cancel=None,
) -> list:
    return run_agent_turn(
        model=model,
        tools=tools,
        messages=[{"role": "user", "content": "go"}],
        cwd=cwd,
        engine=engine,
        on_event=events.append if events is not None else None,
        plan_only=plan_only,
        max_steps=max_steps,
        cancel=cancel,
    )


def _result_names(messages: list) -> list[str]:
    return [item["toolName"] for item in messages if item["role"] == "tool_result"]


def _result_contents(messages: list) -> list[str]:
    return [str(item["content"]) for item in messages if item["role"] == "tool_result"]


def _tool_result_events(events: list[dict]) -> list[dict]:
    return [item for item in events if item["type"] == "tool_result"]


def test_read_edit_read_stays_in_model_order_and_model_calls_once_after_batches() -> None:
    log: list[str] = []
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("read_file", "1", "A"),
                    _tool_call("edit_file", "2", "B"),
                    _tool_call("read_file", "3", "C"),
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ],
        log=log,
    )
    tools = ToolRegistry(
        [
            _test_tool("read_file", log, safe=True, delay=0.02),
            _test_tool("edit_file", log, safe=False, delay=0.05),
        ]
    )
    messages = _run(model, tools)

    assert _result_names(messages) == ["read_file", "edit_file", "read_file"]
    assert _result_contents(messages) == ["read_file:A", "edit_file:B", "read_file:C"]
    assert log == [
        "model",
        "start:A",
        "end:A",
        "start:B",
        "end:B",
        "start:C",
        "end:C",
        "model",
    ]
    assert model.calls == 2
    second_request_results = [m for m in model.seen[1] if m.get("role") == "tool_result"]
    assert [m["content"] for m in second_request_results] == [
        "read_file:A",
        "edit_file:B",
        "read_file:C",
    ]


def test_read_edit_read_read_runs_write_then_parallel_tail() -> None:
    log: list[str] = []
    barrier = threading.Barrier(2)
    events: list[dict] = []
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("read_file", "1", "A"),
                    _tool_call("edit_file", "2", "B"),
                    _tool_call("read_file", "3", "C"),
                    _tool_call("read_file", "4", "D"),
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ],
        log=log,
    )
    tools = ToolRegistry(
        [
            _test_tool(
                "read_file",
                log,
                safe=True,
                delay=0.02,
                barrier=barrier,
                barrier_labels=frozenset({"C", "D"}),
            ),
            _test_tool("edit_file", log, safe=False, delay=0.05),
        ]
    )
    messages = _run(model, tools, events=events)

    assert _result_contents(messages) == [
        "read_file:A",
        "edit_file:B",
        "read_file:C",
        "read_file:D",
    ]
    assert _result_names(messages) == ["read_file", "edit_file", "read_file", "read_file"]
    assert "broken:C" not in log and "broken:D" not in log
    assert log[:5] == ["model", "start:A", "end:A", "start:B", "end:B"]
    assert log[-1] == "model"
    tail_starts = [index for index, item in enumerate(log) if item in {"start:C", "start:D"}]
    tail_ends = [index for index, item in enumerate(log) if item in {"end:C", "end:D"}]
    assert len(tail_starts) == 2 and len(tail_ends) == 2
    assert min(tail_starts) > log.index("end:B")
    assert max(tail_starts) < min(tail_ends)
    assert [event["output"] for event in _tool_result_events(events)] == [
        "read_file:A",
        "edit_file:B",
        "read_file:C",
        "read_file:D",
    ]


def test_three_safe_reads_run_concurrently_and_write_back_in_order() -> None:
    log: list[str] = []
    barrier = threading.Barrier(3)
    events: list[dict] = []
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("read_file", "1", "A"),
                    _tool_call("read_file", "2", "B"),
                    _tool_call("read_file", "3", "C"),
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ],
        log=log,
    )
    tools = ToolRegistry([_test_tool("read_file", log, safe=True, barrier=barrier)])
    messages = _run(model, tools, events=events)

    assert "broken:A" not in log and "broken:B" not in log and "broken:C" not in log
    starts = [item for item in log if item.startswith("start:")]
    ends = [item for item in log if item.startswith("end:")]
    assert len(starts) == 3 and len(ends) == 3
    assert max(log.index(item) for item in starts) < min(log.index(item) for item in ends)
    assert _result_contents(messages) == ["read_file:A", "read_file:B", "read_file:C"]
    assert [event["output"] for event in _tool_result_events(events)] == [
        "read_file:A",
        "read_file:B",
        "read_file:C",
    ]
    assert model.calls == 2


def test_read_parallel_overlaps_and_keeps_call_order() -> None:
    log: list[str] = []
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("list_files", "1", "A"),
                    _tool_call("read_file", "2", "B"),
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ],
        log=log,
    )
    tools = ToolRegistry(
        [
            _test_tool("list_files", log, safe=True, delay=0.15),
            _test_tool("read_file", log, safe=True, delay=0.15),
        ]
    )
    messages = _run(model, tools)
    assert _result_names(messages) == ["list_files", "read_file"]
    assert _result_contents(messages) == ["list_files:A", "read_file:B"]
    assert "start:A" in log and "start:B" in log
    assert max(log.index("start:A"), log.index("start:B")) < min(log.index("end:A"), log.index("end:B"))


def test_mixed_batch_reads_do_not_overtake_an_earlier_write() -> None:
    log: list[str] = []
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("edit_file", "1", "A"),
                    _tool_call("read_file", "2", "B"),
                    _tool_call("read_file", "3", "C"),
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ],
        log=log,
    )
    tools = ToolRegistry(
        [
            _test_tool("edit_file", log, safe=False, delay=0.04),
            _test_tool("read_file", log, safe=True, delay=0.02),
        ]
    )
    messages = _run(model, tools)
    assert _result_contents(messages) == ["edit_file:A", "read_file:B", "read_file:C"]
    assert log.index("end:A") < min(log.index("start:B"), log.index("start:C"))
    assert max(log.index("start:B"), log.index("start:C")) < min(log.index("end:B"), log.index("end:C"))


def test_write_class_tools_stay_serial_and_are_not_reads() -> None:
    log: list[str] = []
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("code_review", "1", "A"),
                    _tool_call("git", "2", "B"),
                    _tool_call("load_skill", "3", "C"),
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ],
        log=log,
    )
    tools = ToolRegistry(
        [
            _test_tool("code_review", log, safe=False, delay=0.04),
            _test_tool("git", log, safe=False, delay=0.04),
            _test_tool("load_skill", log, safe=False, delay=0.04),
        ]
    )
    messages = _run(model, tools)
    assert _result_names(messages) == ["code_review", "git", "load_skill"]
    assert log == [
        "model",
        "start:A",
        "end:A",
        "start:B",
        "end:B",
        "start:C",
        "end:C",
        "model",
    ]


def test_single_tool_and_single_read_keep_serial_execution() -> None:
    log: list[str] = []
    tools = ToolRegistry(
        [
            _test_tool("list_files", log, safe=True, delay=0.02),
            _test_tool("echo", log, safe=False, delay=0.02),
        ]
    )
    single = _run(
        RecordingModel(
            [
                AgentStep(type="tool_calls", calls=[_tool_call("list_files", "1", "A")]),
                AgentStep(type="assistant", content="done"),
            ]
        ),
        tools,
    )
    assert _result_names(single) == ["list_files"]

    log.clear()
    mixed = _run(
        RecordingModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        _tool_call("list_files", "1", "A"),
                        _tool_call("echo", "2", "B"),
                    ],
                ),
                AgentStep(type="assistant", content="done"),
            ],
            log=log,
        ),
        tools,
    )
    assert _result_names(mixed) == ["list_files", "echo"]
    assert log == ["model", "start:A", "end:A", "start:B", "end:B", "model"]


def test_parallel_batch_interrupt_writes_results_in_order_and_skips_later_batches() -> None:
    log: list[str] = []
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("read_file", "1", "A"),
                    _tool_call("read_file", "2", "B"),
                    _tool_call("edit_file", "3", "C"),
                ],
            ),
            AgentStep(type="assistant", content="should not run"),
        ],
        log=log,
    )
    tools = ToolRegistry(
        [
            _test_tool(
                "read_file",
                log,
                safe=True,
                interrupt_labels=frozenset({"B"}),
            ),
            _test_tool("edit_file", log, safe=False),
        ]
    )
    messages = _run(model, tools)

    assert _result_contents(messages) == ["read_file:A", INTERRUPTED_MESSAGE]
    assert _result_names(messages) == ["read_file", "read_file"]
    assert messages[-1] == {"role": "assistant", "content": INTERRUPTED_MESSAGE}
    assert "start:C" not in log and "end:C" not in log
    assert model.calls == 1


def test_plan_only_blocks_write_in_ordered_multi_batch_turn(tmp_path: Path) -> None:
    (tmp_path / "readme.txt").write_text("hello plan\n", encoding="utf-8")
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {"id": "1", "toolName": "read_file", "input": {"path": "readme.txt"}},
                    {
                        "id": "2",
                        "toolName": "write_file",
                        "input": {"path": "notes.txt", "content": "changed\n"},
                    },
                    {"id": "3", "toolName": "read_file", "input": {"path": "readme.txt"}},
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )
    tools = create_default_tool_registry(str(tmp_path))
    messages = _run(model, tools, plan_only=True, cwd=str(tmp_path))

    assert _result_names(messages) == ["read_file", "write_file", "read_file"]
    contents = _result_contents(messages)
    assert "hello plan" in contents[0]
    assert PLAN_ONLY_MESSAGE in contents[1] or "Close plan-only" in contents[1]
    assert "hello plan" in contents[2]
    assert not (tmp_path / "notes.txt").exists()
    assert model.calls == 2


def test_unknown_tool_and_exception_stay_ordered_single_call_batches() -> None:
    log: list[str] = []
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("read_file", "1", "A"),
                    _tool_call("missing_tool", "2", "M"),
                    _tool_call("broken_tool", "3", "B"),
                    _tool_call("read_file", "4", "C"),
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ],
        log=log,
    )

    def broken(_input, _context):
        raise RuntimeError("boom")

    tools = ToolRegistry(
        [
            _test_tool("read_file", log, safe=True),
            ToolDefinition(
                name="broken_tool",
                description="broken",
                input_schema={"type": "object", "properties": {}},
                validator=lambda value: value,
                run=broken,
            ),
        ]
    )
    messages = _run(model, tools)
    assert _result_names(messages) == ["read_file", "missing_tool", "broken_tool", "read_file"]
    assert _result_contents(messages) == [
        "read_file:A",
        "Unknown tool: missing_tool",
        "broken_tool error: boom",
        "read_file:C",
    ]
    assert log == ["model", "start:A", "end:A", "start:C", "end:C", "model"]
    assert model.calls == 2


def test_multiple_batches_do_not_hit_recursion_limit_and_max_steps_counts_model_turns() -> None:
    calls = [_tool_call("edit_file", str(index), str(index)) for index in range(100)]
    model = RecordingModel(
        [
            AgentStep(type="tool_calls", calls=calls),
            AgentStep(type="assistant", content="done"),
        ]
    )
    tools = ToolRegistry([_test_tool("edit_file", safe=False)])
    messages = _run(model, tools, max_steps=2)
    assert _result_contents(messages) == [f"edit_file:{index}" for index in range(100)]
    assert messages[-1]["content"] == "done"
    assert model.calls == 2


def test_max_steps_still_limits_model_turns_after_multiple_batches() -> None:
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("read_file", "1", "A"),
                    _tool_call("edit_file", "2", "B"),
                ],
            ),
            AgentStep(type="assistant", content="should not run"),
        ]
    )
    tools = ToolRegistry(
        [
            _test_tool("read_file", safe=True),
            _test_tool("edit_file", safe=False),
        ]
    )
    messages = _run(model, tools, max_steps=1)
    assert _result_contents(messages) == ["read_file:A", "edit_file:B"]
    assert model.calls == 1
    assert messages[-1]["content"] == "Reached the maximum tool step limit for this turn."


def test_sync_loop_engine_runs_model_order_serially() -> None:
    log: list[str] = []
    model = RecordingModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    _tool_call("read_file", "1", "A"),
                    _tool_call("edit_file", "2", "B"),
                    _tool_call("read_file", "3", "C"),
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ],
        log=log,
    )
    tools = ToolRegistry(
        [
            _test_tool("read_file", log, safe=True, delay=0.01),
            _test_tool("edit_file", log, safe=False, delay=0.01),
        ]
    )
    messages = _run(model, tools, engine="loop")
    assert _result_contents(messages) == ["read_file:A", "edit_file:B", "read_file:C"]
    assert log == [
        "model",
        "start:A",
        "end:A",
        "start:B",
        "end:B",
        "start:C",
        "end:C",
        "model",
    ]
