from pathlib import Path

from microcode.app.repl import apply_local_command, run_user_turn
from microcode.session.plan import PLAN_ONLY_MESSAGE
from microcode.session.store import SessionStore
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext, ToolRegistry
from microcode.types import AgentStep, ChatMessage


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        step = self._steps[self.calls]
        self.calls += 1
        return step


def _session(tmp_path: Path, *, plan_only: bool = False):
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    session.plan_only = plan_only
    session.permission_mode = "yes"
    store.save(session)
    return store, session


def _write_then_done(path: str = "notes.txt", content: str = "changed\n") -> ScriptedModel:
    return ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "write_file",
                        "input": {
                            "path": path,
                            "content": content,
                            "reason": "record the planned edit",
                        },
                    }
                ],
            ),
            AgentStep(type="assistant", content="I would update notes.txt."),
        ]
    )


def test_intercept_blocks_writes_and_still_runs_reads(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("before\n", encoding="utf-8")
    store, session = _session(tmp_path, plan_only=True)
    outputs: list[str] = []

    run_user_turn(
        model=_write_then_done(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="update notes",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: outputs.append(str(output)),
    )

    assert target.read_text(encoding="utf-8") == "before\n"
    assert any(PLAN_ONLY_MESSAGE in item for item in outputs)
    assert any("Close plan-only" in item for item in outputs)

    (tmp_path / "readme.txt").write_text("hello plan\n", encoding="utf-8")
    session = store.load(session.id)
    read_outputs: list[str] = []
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[{"id": "2", "toolName": "read_file", "input": {"path": "readme.txt"}}],
                ),
                AgentStep(type="assistant", content="readme says hello plan"),
            ]
        ),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="read readme",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: read_outputs.append(str(output)),
    )
    assert any("hello plan" in item for item in read_outputs)
    assert store.load(session.id).plan_only is True


def test_plan_list_from_blocked_writes_and_from_text_only(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("before\n", encoding="utf-8")
    store, session = _session(tmp_path, plan_only=True)
    run_user_turn(
        model=_write_then_done(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="plan the edit",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    loaded = store.load(session.id)
    items = loaded.plan.get("items") or []
    assert items
    assert items[0]["action"] == "write_file"
    assert items[0]["target"] == "notes.txt"
    assert items[0]["why"]
    assert "update notes.txt" in str(loaded.plan.get("summary") or "")

    store, session = _session(tmp_path, plan_only=True)
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="assistant",
                    content="1. write_file notes.txt — keep the greeting in sync\n2. edit README.md — mention plan-only",
                )
            ]
        ),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="just plan",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    text_plan = store.load(session.id).plan
    text_items = text_plan.get("items") or []
    assert len(text_items) >= 2
    assert text_items[0]["action"] == "write_file"
    assert "notes.txt" in text_items[0]["target"]
    assert text_plan.get("summary")
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "before\n"


def test_plan_list_is_not_executed_while_plan_only_is_on(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("before\n", encoding="utf-8")
    store, session = _session(tmp_path, plan_only=True)
    run_user_turn(
        model=_write_then_done(content="from-plan\n"),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="plan the write",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    loaded = store.load(session.id)
    assert loaded.plan.get("items")
    apply_local_command(
        "/plan approve",
        model=ScriptedModel([]),
        tools=ToolRegistry([]),
        messages=loaded.messages,
        cwd=str(tmp_path),
        session=loaded,
        store=store,
    )
    assert target.read_text(encoding="utf-8") == "before\n"
    assert store.load(session.id).plan_only is True


def test_approve_records_decision_and_does_not_write(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("before\n", encoding="utf-8")
    store, session = _session(tmp_path, plan_only=True)
    run_user_turn(
        model=_write_then_done(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="plan the write",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    session = store.load(session.id)
    result = apply_local_command(
        "/plan approve",
        model=ScriptedModel([]),
        tools=ToolRegistry([]),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    loaded = store.load(session.id)
    assert result.handled is True
    assert "approved" in result.output
    assert loaded.plan_only is True
    assert loaded.plan_decision == "approved"
    assert target.read_text(encoding="utf-8") == "before\n"

    run_user_turn(
        model=_write_then_done(content="after-approve\n"),
        tools=create_default_tool_registry(),
        messages=loaded.messages,
        user_text="do the write now",
        cwd=str(tmp_path),
        session=loaded,
        store=store,
    )
    assert target.read_text(encoding="utf-8") == "before\n"
    assert store.load(session.id).plan_only is True


def test_continue_after_off_allows_writes(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("before\n", encoding="utf-8")
    store, session = _session(tmp_path, plan_only=True)
    run_user_turn(
        model=_write_then_done(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="plan the write",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    session = store.load(session.id)
    apply_local_command(
        "/plan off",
        model=ScriptedModel([]),
        tools=ToolRegistry([]),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    session = store.load(session.id)
    assert session.plan_only is False
    run_user_turn(
        model=_write_then_done(content="after-off\n"),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="now apply the write",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_approve=lambda _summary: True,
    )
    assert target.read_text(encoding="utf-8") == "after-off\n"


def test_reject_and_missing_decision_keep_plan_only_on(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("before\n", encoding="utf-8")
    store, session = _session(tmp_path, plan_only=True)
    run_user_turn(
        model=_write_then_done(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="plan the write",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    session = store.load(session.id)
    assert session.plan_only is True
    assert session.plan_decision == ""

    result = apply_local_command(
        "/plan reject",
        model=ScriptedModel([]),
        tools=ToolRegistry([]),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    loaded = store.load(session.id)
    assert "rejected" in result.output
    assert loaded.plan_only is True
    assert loaded.plan_decision == "rejected"

    run_user_turn(
        model=_write_then_done(content="after-reject\n"),
        tools=create_default_tool_registry(),
        messages=loaded.messages,
        user_text="try the write",
        cwd=str(tmp_path),
        session=loaded,
        store=store,
    )
    assert target.read_text(encoding="utf-8") == "before\n"
    assert store.load(session.id).plan_only is True


def test_plan_task_opens_plan_only_and_do_closes_it(tmp_path: Path) -> None:
    store, session = _session(tmp_path)
    shown = apply_local_command(
        "/plan",
        model=ScriptedModel([]),
        tools=ToolRegistry([]),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert shown.handled is True
    assert "plan-only: off" in shown.output

    tasked = apply_local_command(
        "/plan 分析目录",
        model=ScriptedModel([]),
        tools=ToolRegistry([]),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert tasked.handled is False
    assert tasked.prompt == "分析目录"
    assert tasked.expand_prompt is False
    assert store.load(session.id).plan_only is True

    model = ScriptedModel([AgentStep(type="assistant", content="planned")])
    messages = run_user_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text=tasked.prompt or "",
        cwd=str(tmp_path),
        session=store.load(session.id),
        store=store,
        expand_prompt=tasked.expand_prompt,
    )
    assert model.calls == 1
    assert any(message.get("content") == "分析目录" for message in messages)

    closed = apply_local_command(
        "/do",
        model=ScriptedModel([]),
        tools=ToolRegistry([]),
        messages=messages,
        cwd=str(tmp_path),
        session=store.load(session.id),
        store=store,
    )
    assert closed.handled is True
    assert store.load(session.id).plan_only is False


def test_plan_only_fork_cannot_write_or_run_commands(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("before\n", encoding="utf-8")
    skill_dir = tmp_path / ".microcode" / "skills" / "audit"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: audit\nmode: fork\ncontext: none\n---\nInspect the workspace.\n",
        encoding="utf-8",
    )
    store, session = _session(tmp_path, plan_only=True)
    outputs: list[str] = []
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "write_file",
                            "input": {
                                "path": "notes.txt",
                                "content": "changed\n",
                                "reason": "fork write",
                            },
                        }
                    ],
                ),
                AgentStep(
                    type="tool_calls",
                    calls=[{"id": "2", "toolName": "Bash", "input": {"command": "echo hi"}}],
                ),
                AgentStep(type="assistant", content="fork stayed read-only"),
            ]
        ),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="/audit",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: outputs.append(str(output)),
    )
    assert target.read_text(encoding="utf-8") == "before\n"
    assert outputs
    loaded = store.load(session.id)
    assert loaded.messages[-1]["content"] == "fork stayed read-only"
    assert not any(item.get("role") == "tool_result" for item in loaded.messages)


def test_plan_only_allows_explore_and_blocks_fork(tmp_path: Path) -> None:
    store, session = _session(tmp_path, plan_only=True)
    tools = create_default_tool_registry()
    tools.execute("ToolSearch", {"query": "select:Agent"}, ToolContext(cwd=str(tmp_path)))
    outputs: list[str] = []
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "Agent",
                            "input": {
                                "description": "search",
                                "prompt": "look",
                                "subagent_type": "explore",
                            },
                        }
                    ],
                ),
                AgentStep(type="assistant", content="explore summary"),
                AgentStep(type="assistant", content="planned"),
            ]
        ),
        tools=tools,
        messages=session.messages,
        user_text="look around",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: outputs.append(str(output)),
    )
    assert any("explore summary" in item for item in outputs)

    store, session = _session(tmp_path, plan_only=True)
    blocked: list[str] = []
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "2",
                            "toolName": "Agent",
                            "input": {"description": "fork", "prompt": "change files"},
                        }
                    ],
                ),
                AgentStep(type="assistant", content="still planning"),
            ]
        ),
        tools=tools,
        messages=session.messages,
        user_text="fork it",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: blocked.append(str(output)),
    )
    assert any("plan-only" in item.lower() or "Close plan-only" in item for item in blocked)

    store, session = _session(tmp_path, plan_only=True)
    general_blocked: list[str] = []
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "3",
                            "toolName": "Agent",
                            "input": {
                                "description": "edit",
                                "prompt": "change",
                                "subagent_type": "general",
                            },
                        }
                    ],
                ),
                AgentStep(type="assistant", content="still planning"),
            ]
        ),
        tools=tools,
        messages=session.messages,
        user_text="edit it",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: general_blocked.append(str(output)),
    )
    assert any("plan-only" in item.lower() or "Close plan-only" in item for item in general_blocked)

    store, session = _session(tmp_path, plan_only=True)
    isolated_blocked: list[str] = []
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "4",
                            "toolName": "Agent",
                            "input": {
                                "description": "edit",
                                "prompt": "change",
                                "subagent_type": "general",
                                "isolation": "worktree",
                            },
                        }
                    ],
                ),
                AgentStep(type="assistant", content="still planning"),
            ]
        ),
        tools=tools,
        messages=session.messages,
        user_text="edit isolated",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: isolated_blocked.append(str(output)),
    )
    assert any("plan-only" in item.lower() or "Close plan-only" in item for item in isolated_blocked)
    assert not (tmp_path / ".microcode" / "worktrees").exists()

    store, session = _session(tmp_path, plan_only=True)
    fork_blocked: list[str] = []
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "5",
                            "toolName": "Agent",
                            "input": {
                                "description": "fork",
                                "prompt": "change files",
                                "isolation": "worktree",
                            },
                        }
                    ],
                ),
                AgentStep(type="assistant", content="still planning"),
            ]
        ),
        tools=tools,
        messages=session.messages,
        user_text="fork isolated",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: fork_blocked.append(str(output)),
    )
    assert any("plan-only" in item.lower() or "Close plan-only" in item for item in fork_blocked)
    assert not (tmp_path / ".microcode" / "worktrees").exists()


def test_plan_only_blocks_team_create(tmp_path: Path) -> None:
    from microcode.hooks.invoke import invoke_tool
    from microcode.teams.manager import reset_team_managers

    reset_team_managers()
    tools = create_default_tool_registry(str(tmp_path))
    blocked = invoke_tool(
        tools,
        "TeamCreate",
        {"team_name": "crew"},
        ToolContext(cwd=str(tmp_path), control_cwd=str(tmp_path)),
        plan_only=True,
    )
    assert not blocked.ok
    assert not (tmp_path / ".microcode" / "teams").exists()
    reset_team_managers()
