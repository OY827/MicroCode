import threading
import time
from pathlib import Path

from microcode.agent.cancel import TurnCancel
from microcode.agent.loop import INTERRUPTED_MESSAGE, run_agent_turn
from microcode.app.repl import run_user_turn
from microcode.session.store import SessionStore
from microcode.tools.registry import ToolContext, ToolDefinition, ToolRegistry, ToolResult
from microcode.types import AgentStep, ChatMessage


class ScriptedModel:
    def __init__(self, steps: list[AgentStep], delay: float = 0) -> None:
        self._steps = steps
        self.delay = delay
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        if self.delay:
            time.sleep(self.delay)
        step = self._steps[min(self.calls, len(self._steps) - 1)]
        self.calls += 1
        return step


def _tool(name: str, run) -> ToolDefinition:
    return ToolDefinition(
        name=name,
        description=name,
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=run,
    )


def _cancel_soon(token: TurnCancel, delay: float = 0.08) -> None:
    def fire() -> None:
        time.sleep(delay)
        token.cancel()

    threading.Thread(target=fire, daemon=True).start()


def test_cancel_during_model_ends_turn_and_skips_tools() -> None:
    ran: list[str] = []

    def write(_input, _context) -> ToolResult:
        ran.append("write")
        return ToolResult(ok=True, output="wrote")

    token = TurnCancel()
    events: list[dict] = []
    _cancel_soon(token)
    messages = run_agent_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[{"id": "1", "toolName": "write_file", "input": {}}],
                ),
                AgentStep(type="assistant", content="should not run"),
            ],
            delay=0.35,
        ),
        tools=ToolRegistry([_tool("write_file", write)]),
        messages=[{"role": "user", "content": "go"}],
        cwd=".",
        engine="graph",
        cancel=token,
        on_event=events.append,
    )
    assert ran == []
    assert messages[-1]["content"] == INTERRUPTED_MESSAGE
    assert next(item for item in events if item["type"] == "stop")["reason"] == "cancelled"


def test_cancel_during_tool_keeps_finished_results_and_marks_the_rest() -> None:
    marks: list[str] = []
    finished = threading.Event()

    def first(_input, _context) -> ToolResult:
        marks.append("first")
        return ToolResult(ok=True, output="first-ok")

    def second(_input, _context) -> ToolResult:
        time.sleep(0.4)
        marks.append("second-late")
        finished.set()
        return ToolResult(ok=True, output="second-late")

    token = TurnCancel()
    _cancel_soon(token, delay=0.12)
    messages = run_agent_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {"id": "1", "toolName": "echo", "input": {}},
                        {"id": "2", "toolName": "slow_tool", "input": {}},
                    ],
                ),
                AgentStep(type="assistant", content="should not run"),
            ]
        ),
        tools=ToolRegistry([_tool("echo", first), _tool("slow_tool", second)]),
        messages=[{"role": "user", "content": "go"}],
        cwd=".",
        engine="graph",
        cancel=token,
    )
    results = [item for item in messages if item.get("role") == "tool_result"]
    assert results[0]["content"] == "first-ok"
    assert results[1]["content"] == INTERRUPTED_MESSAGE
    assert messages[-1]["content"] == INTERRUPTED_MESSAGE
    snapshot = [dict(item) for item in messages]
    finished.wait(1)
    assert marks[-1] == "second-late"
    assert messages == snapshot


def test_session_consistent_after_cancel_has_no_unrecorded_write(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("before\n", encoding="utf-8")

    def write(_input, context: ToolContext) -> ToolResult:
        time.sleep(0.35)
        Path(context.cwd, "notes.txt").write_text("after\n", encoding="utf-8")
        return ToolResult(ok=True, output="wrote")

    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    session.permission_mode = "yes"
    store.save(session)
    token = TurnCancel()
    _cancel_soon(token, delay=0.08)
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[{"id": "1", "toolName": "write_file", "input": {}}],
                ),
                AgentStep(type="assistant", content="should not run"),
            ]
        ),
        tools=ToolRegistry([_tool("write_file", write)]),
        messages=session.messages,
        user_text="write notes",
        cwd=str(tmp_path),
        session=session,
        store=store,
        cancel=token,
    )
    loaded = store.load(session.id)
    results = [item for item in loaded.messages if item.get("role") == "tool_result"]
    assert results
    assert results[-1]["content"] == INTERRUPTED_MESSAGE
    assert loaded.messages[-1]["content"] == INTERRUPTED_MESSAGE
    snapshot = [dict(item) for item in loaded.messages]
    time.sleep(0.45)
    reloaded = store.load(session.id)
    assert reloaded.messages == snapshot
    assert not any(item.get("content") == "wrote" for item in reloaded.messages)

    follow = run_user_turn(
        model=ScriptedModel([AgentStep(type="assistant", content="continued")]),
        tools=ToolRegistry([_tool("write_file", write)]),
        messages=loaded.messages,
        user_text="continue",
        cwd=str(tmp_path),
        session=loaded,
        store=store,
    )
    assert follow[-1]["content"] == "continued"


def test_cancel_during_wait_ends_turn_and_does_not_approve(tmp_path: Path) -> None:
    asked: list[str] = []
    started = threading.Event()

    def write(input_data, context: ToolContext) -> ToolResult:
        if not context.approve("Write notes.txt?"):
            return ToolResult(ok=False, output="rejected")
        Path(context.cwd, "notes.txt").write_text("wrote\n", encoding="utf-8")
        return ToolResult(ok=True, output="wrote")

    def approve(summary: str):
        asked.append(summary)
        started.set()
        time.sleep(2)
        return True

    token = TurnCancel()

    def fire() -> None:
        started.wait(2)
        token.cancel()

    threading.Thread(target=fire, daemon=True).start()
    messages = run_agent_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[{"id": "1", "toolName": "write_file", "input": {}}],
                ),
                AgentStep(type="assistant", content="should not run"),
            ]
        ),
        tools=ToolRegistry([_tool("write_file", write)]),
        messages=[{"role": "user", "content": "go"}],
        cwd=str(tmp_path),
        engine="graph",
        cancel=token,
        on_approve=approve,
    )
    assert asked
    assert not (tmp_path / "notes.txt").exists()
    assert messages[-1]["content"] == INTERRUPTED_MESSAGE
    results = [item for item in messages if item.get("role") == "tool_result"]
    assert results[-1]["content"] == INTERRUPTED_MESSAGE
