from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
import yaml

from microcode.agent.date_context import strip_current_date
from microcode.app.repl import apply_local_command, run_user_turn
from microcode.hooks.conditions import parse_condition
from microcode.hooks.executors import AGENT_MAX_STEPS, set_http_impl
from microcode.hooks.loader import load_hooks
from microcode.hooks.models import ActionResult, HookContext
from microcode.hooks.invoke import invoke_tool
from microcode.hooks.runtime import (
    messages_with_hook_prompts,
    reset_hooks,
    start_session_hooks,
)
from microcode.session.permissions import PermissionStore
from microcode.session.store import SessionStore
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext
from microcode.types import AgentStep, ChatMessage
from microcode.worktree.manager import WorktreeManager, reset_managers


class CaptureModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0
        self.seen: list[list[ChatMessage]] = []

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        self.seen.append(list(messages))
        step = self._steps[min(self.calls, len(self._steps) - 1)]
        self.calls += 1
        return step


def _write_hooks(path: Path, hooks: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"hooks": hooks}, sort_keys=False), encoding="utf-8")


def _session(tmp_path: Path, *, permission_mode: str = "yes", plan_only: bool = False):
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    session.permission_mode = permission_mode
    session.plan_only = plan_only
    store.save(session)
    return store, session


def _write_then_done(path: str = "notes.txt", content: str = "changed\n") -> CaptureModel:
    return CaptureModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "write_file",
                        "input": {"path": path, "content": content, "reason": "hook test"},
                    }
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )


def _py() -> str:
    return f'"{sys.executable}"'


def _marker_command(name: str) -> str:
    return f'{_py()} -c "from pathlib import Path; Path({name!r}).write_text(\'hit\')"'


def _apply(text: str, tmp_path: Path, messages: list[ChatMessage] | None = None):
    return apply_local_command(
        text,
        model=CaptureModel([]),
        tools=create_default_tool_registry(),
        messages=messages or [{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )


def test_three_layers_merge_and_later_id_wins(tmp_path: Path) -> None:
    user_home = Path(os.environ["MICROCODE_HOME"])
    _write_hooks(
        user_home / "hooks.yaml",
        [
            {
                "id": "shared",
                "event": "session_start",
                "action": {"type": "prompt", "message": "user"},
            },
            {
                "id": "user-only",
                "event": "startup",
                "action": {"type": "prompt", "message": "user-only"},
            },
        ],
    )
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "shared",
                "event": "session_start",
                "action": {"type": "prompt", "message": "project"},
            },
            {
                "id": "project-only",
                "event": "turn_start",
                "action": {"type": "prompt", "message": "project-only"},
            },
        ],
    )
    _write_hooks(
        tmp_path / ".microcode" / "hooks.local.yaml",
        [
            {
                "id": "shared",
                "event": "session_start",
                "action": {"type": "prompt", "message": "local"},
            }
        ],
    )

    loaded = load_hooks(tmp_path)
    by_id = {hook.id: hook for hook in loaded.hooks}
    assert set(by_id) == {"shared", "user-only", "project-only"}
    assert by_id["shared"].source == "local"
    assert by_id["shared"].action.message == "local"
    assert by_id["user-only"].source == "user"
    assert by_id["project-only"].source == "project"


def test_invalid_rules_are_skipped_and_valid_rules_remain(tmp_path: Path) -> None:
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {"event": "session_start", "action": {"type": "prompt", "message": "no-id"}},
            {
                "id": "bad-event",
                "event": "not_an_event",
                "action": {"type": "prompt", "message": "x"},
            },
            {
                "id": "bad-reject",
                "event": "post_tool_use",
                "reject": True,
                "action": {"type": "prompt", "message": "x"},
            },
            {
                "id": "bad-async",
                "event": "pre_tool_use",
                "async": True,
                "action": {"type": "prompt", "message": "x"},
            },
            {
                "id": "mixed",
                "event": "pre_tool_use",
                "if": 'tool == "write_file" && args.path ~= "*.py" || tool == "edit_file"',
                "action": {"type": "prompt", "message": "x"},
            },
            {
                "id": "ok",
                "event": "session_start",
                "action": {"type": "prompt", "message": "keep"},
            },
        ],
    )

    loaded = load_hooks(tmp_path)
    assert [hook.id for hook in loaded.hooks] == ["ok"]
    assert len(loaded.skipped) == 5
    listing = _apply("/hooks", tmp_path)
    assert "ok" in listing.output
    assert "Skipped:" in listing.output
    assert _apply("/hooks extra", tmp_path).output == "Usage: /hooks  |  /hooks reload"


def test_hooks_command_lists_and_reloads(tmp_path: Path) -> None:
    empty = _apply("/hooks", tmp_path)
    assert empty.output == "No hooks. Add .microcode/hooks.yaml"
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "first",
                "event": "startup",
                "action": {"type": "prompt", "message": "one"},
            }
        ],
    )
    listed = _apply("/hooks", tmp_path)
    assert "first" in listed.output
    assert "startup" in listed.output
    assert "project" in listed.output
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "first",
                "event": "startup",
                "action": {"type": "prompt", "message": "one"},
            },
            {
                "id": "second",
                "event": "turn_start",
                "action": {"type": "prompt", "message": "two"},
            },
        ],
    )
    reloaded = _apply("/hooks reload", tmp_path)
    assert reloaded.output == "hooks: reloaded 2 rules, skipped 0"
    assert "second" in _apply("/hooks", tmp_path).output
    help_text = _apply("/help", tmp_path).output
    assert "/hooks" in help_text
    assert "List, inspect, or reload hooks" in help_text


def test_write_tools_cannot_change_hook_files(tmp_path: Path) -> None:
    hooks = tmp_path / ".microcode" / "hooks.yaml"
    local = tmp_path / ".microcode" / "hooks.local.yaml"
    _write_hooks(hooks, [{"id": "keep", "event": "startup", "action": {"type": "prompt", "message": "x"}}])
    local.write_text("hooks: []\n", encoding="utf-8")
    tools = create_default_tool_registry()
    context = ToolContext(cwd=str(tmp_path), permission_mode="yes")
    blocked = tools.execute(
        "write_file",
        {"path": ".microcode/hooks.yaml", "content": "hooks: []\n"},
        context,
    )
    blocked_local = tools.execute(
        "write_file",
        {"path": ".microcode/hooks.local.yaml", "content": "hooks: []\n"},
        context,
    )
    assert not blocked.ok
    assert not blocked_local.ok
    assert "keep" in hooks.read_text(encoding="utf-8")


def test_conditions_match_tools_globs_and_windows_paths() -> None:
    py_write = parse_condition('tool == "write_file" && args.path ~= "*.py"')
    vendor = parse_condition('args.path ~= "vendor/**"')
    assert py_write is not None and vendor is not None
    assert py_write.evaluate(
        HookContext(tool_name="write_file", tool_args={"path": "src/app.py"})
    )
    assert not py_write.evaluate(
        HookContext(tool_name="edit_file", tool_args={"path": "src/app.py"})
    )
    assert vendor.evaluate(HookContext(tool_args={"path": "vendor/lib/a.py"}))
    assert vendor.evaluate(HookContext(tool_args={"path": r"vendor\lib\a.py"}))
    assert not vendor.evaluate(HookContext(tool_args={"path": "src/a.py"}))


def test_templates_expand_and_missing_vars_are_empty() -> None:
    ctx = HookContext(
        event_name="pre_tool_use",
        tool_name="Bash",
        file_path="notes.txt",
        tool_args={"command": "pytest -q"},
    )
    text = ctx.expand("$TOOL_NAME $FILE_PATH $TOOL_ARGS.command $MESSAGE")
    assert text == "Bash notes.txt pytest -q "


def test_session_start_prompt_enters_system_not_history(tmp_path: Path) -> None:
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "boot",
                "event": "session_start",
                "once": True,
                "action": {"type": "prompt", "message": "read README first"},
            }
        ],
    )
    store, session = _session(tmp_path)
    model = CaptureModel([AgentStep(type="assistant", content="ok")])
    messages = run_user_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="hello",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    system = str(model.seen[0][0]["content"])
    assert "<hook-notification>" in system
    assert "read README first" in system
    assert all("read README first" not in str(item.get("content") or "") for item in messages)
    saved = store.load(session.id)
    assert all("read README first" not in str(item.get("content") or "") for item in saved.messages)

    model2 = CaptureModel([AgentStep(type="assistant", content="again")])
    run_user_turn(
        model=model2,
        tools=create_default_tool_registry(),
        messages=saved.messages,
        user_text="again",
        cwd=str(tmp_path),
        session=saved,
        store=store,
    )
    assert "read README first" not in str(model2.seen[0][0]["content"])

    reset_hooks()
    restored = store.load(session.id)
    start_session_hooks(restored)
    model3 = CaptureModel([AgentStep(type="assistant", content="resume")])
    run_user_turn(
        model=model3,
        tools=create_default_tool_registry(),
        messages=restored.messages,
        user_text="resume",
        cwd=str(tmp_path),
        session=restored,
        store=store,
    )
    assert "read README first" not in str(model3.seen[0][0]["content"])

    fresh = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    fresh.permission_mode = "yes"
    store.save(fresh)
    model4 = CaptureModel([AgentStep(type="assistant", content="new")])
    run_user_turn(
        model=model4,
        tools=create_default_tool_registry(),
        messages=fresh.messages,
        user_text="new",
        cwd=str(tmp_path),
        session=fresh,
        store=store,
    )
    assert "read README first" in str(model4.seen[0][0]["content"])


def test_failed_hook_does_not_stop_turn_and_tape_records_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MICROCODE_TURN_TAPE", "1")
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "boom",
                "event": "turn_start",
                "action": {"type": "command", "command": f"{_py()} -c \"raise SystemExit(2)\""},
            }
        ],
    )
    store, session = _session(tmp_path)
    messages = run_user_turn(
        model=CaptureModel([AgentStep(type="assistant", content="still going")]),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="hello",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert messages[-1]["content"] == "still going"
    rows = [
        json.loads(line)
        for line in (tmp_path / ".microcode" / "turns.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    hook_rows = [row for row in rows if row.get("kind") == "hook" and row.get("id") == "boom"]
    assert hook_rows
    assert hook_rows[0]["ok"] is False


@pytest.mark.parametrize("engine", ["graph", "loop"])
def test_pre_tool_reject_blocks_write_on_both_engines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, engine: str
) -> None:
    monkeypatch.setenv("MICROCODE_AGENT_ENGINE", engine)
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "no-vendor",
                "event": "pre_tool_use",
                "if": 'tool == "write_file" && args.path ~= "vendor/**"',
                "reject": True,
                "action": {"type": "prompt", "message": "vendor is frozen"},
            }
        ],
    )
    store, session = _session(tmp_path)
    (tmp_path / "vendor").mkdir()
    outputs: list[str] = []
    run_user_turn(
        model=_write_then_done("vendor/lib.py", "print(1)\n"),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write vendor",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: outputs.append(str(output)),
    )
    assert not (tmp_path / "vendor" / "lib.py").exists()
    assert any("Hook 'no-vendor' rejected write_file: vendor is frozen" in item for item in outputs)


def test_deny_and_plan_only_skip_pre_tool_hooks(tmp_path: Path) -> None:
    marker = tmp_path / "pre-ran.txt"
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "mark",
                "event": "pre_tool_use",
                "reject": True,
                "action": {"type": "command", "command": _marker_command("pre-ran.txt")},
            }
        ],
    )
    (tmp_path / ".microcode").mkdir(exist_ok=True)
    (tmp_path / ".microcode" / "permissions.yaml").write_text(
        yaml.safe_dump({"rules": ["deny: write_file(notes.txt)"]}, sort_keys=False),
        encoding="utf-8",
    )
    store, session = _session(tmp_path)
    run_user_turn(
        model=_write_then_done(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write notes",
        cwd=str(tmp_path),
        session=session,
        store=store,
        permissions=PermissionStore.load(tmp_path),
    )
    assert not (tmp_path / "notes.txt").exists()
    assert not marker.exists()

    (tmp_path / ".microcode" / "permissions.yaml").unlink()
    store, session = _session(tmp_path, plan_only=True)
    run_user_turn(
        model=_write_then_done("plan.txt"),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write plan",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert not (tmp_path / "plan.txt").exists()
    assert not marker.exists()


def test_unrejected_write_still_asks_and_user_no_keeps_file(tmp_path: Path) -> None:
    store, session = _session(tmp_path, permission_mode="ask")
    asked: list[str] = []
    run_user_turn(
        model=_write_then_done(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write notes",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_approve=lambda summary: asked.append(str(summary)) or False,
        on_revise_write=lambda path, proposed, preview: asked.append(path) or None,
    )
    assert asked
    assert not (tmp_path / "notes.txt").exists()


def test_successful_write_fires_post_and_file_change_failed_write_does_not(
    tmp_path: Path,
) -> None:
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "after",
                "event": "post_tool_use",
                "if": 'tool == "write_file"',
                "action": {"type": "command", "command": _marker_command("post.txt")},
            },
            {
                "id": "changed",
                "event": "file_change",
                "action": {"type": "command", "command": _marker_command("change.txt")},
            },
        ],
    )
    store, session = _session(tmp_path)
    run_user_turn(
        model=_write_then_done(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write notes",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert (tmp_path / "post.txt").exists()
    assert (tmp_path / "change.txt").exists()

    (tmp_path / "post.txt").unlink()
    (tmp_path / "change.txt").unlink()
    run_user_turn(
        model=_write_then_done(".env", "SECRET=1\n"),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write env",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert (tmp_path / "post.txt").exists()
    assert not (tmp_path / "change.txt").exists()


def test_command_timeout_and_quoted_file_path(tmp_path: Path) -> None:
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "slow",
                "event": "turn_start",
                "action": {
                    "type": "command",
                    "command": f'{_py()} -c "import time; time.sleep(5)"',
                    "timeout": 1,
                },
            },
            {
                "id": "quote",
                "event": "file_change",
                "action": {
                    "type": "command",
                    "command": (
                        f"{_py()} -c \"import sys; from pathlib import Path; "
                        "Path('quoted.txt').write_text(sys.argv[1])\" $FILE_PATH"
                    ),
                },
            },
        ],
    )
    store, session = _session(tmp_path)
    messages = run_user_turn(
        model=_write_then_done("my file.txt", "ok\n"),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write spaced",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert messages[-1]["content"] == "done"
    assert (tmp_path / "quoted.txt").read_text(encoding="utf-8") == "my file.txt"


def test_http_hook_uses_injected_client(tmp_path: Path) -> None:
    seen: list[str] = []

    def fake_http(action, ctx):
        seen.append(ctx.expand(action.url))
        return ActionResult(output="HTTP 200: ok", success=True)

    set_http_impl(fake_http)
    try:
        _write_hooks(
            tmp_path / ".microcode" / "hooks.yaml",
            [
                {
                    "id": "notify",
                    "event": "turn_end",
                    "action": {"type": "http", "url": "http://127.0.0.1/hook"},
                }
            ],
        )
        store, session = _session(tmp_path)
        run_user_turn(
            model=CaptureModel([AgentStep(type="assistant", content="ok")]),
            tools=create_default_tool_registry(),
            messages=session.messages,
            user_text="hello",
            cwd=str(tmp_path),
            session=session,
            store=store,
        )
        assert seen == ["http://127.0.0.1/hook"]
    finally:
        set_http_impl(None)


def test_turn_events_and_local_hooks_command(tmp_path: Path) -> None:
    seen: list[str] = []
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "turn",
                "event": "turn_start",
                "action": {"type": "command", "command": _marker_command("turn.txt")},
            },
            {
                "id": "send",
                "event": "pre_send",
                "action": {"type": "command", "command": _marker_command("send.txt")},
            },
            {
                "id": "recv",
                "event": "post_receive",
                "action": {"type": "command", "command": _marker_command("recv.txt")},
            },
            {
                "id": "end",
                "event": "turn_end",
                "action": {"type": "command", "command": _marker_command("end.txt")},
            },
            {
                "id": "cmd",
                "event": "command_execute",
                "if": 'command == "hooks"',
                "action": {"type": "command", "command": _marker_command("cmd.txt")},
            },
        ],
    )
    store, session = _session(tmp_path)
    run_user_turn(
        model=CaptureModel([AgentStep(type="assistant", content="ok")]),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="hello",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_event=lambda event: seen.append(str(event.get("type"))),
    )
    assert (tmp_path / "turn.txt").exists()
    assert (tmp_path / "send.txt").exists()
    assert (tmp_path / "recv.txt").exists()
    assert (tmp_path / "end.txt").exists()
    assert "turn" not in {path.name for path in tmp_path.glob("missing")}

    local = apply_local_command(
        "/hooks",
        model=CaptureModel([]),
        tools=create_default_tool_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert local.handled is True
    assert (tmp_path / "cmd.txt").exists()
    assert (tmp_path / "turn.txt").exists()


def test_cli_once_fires_session_end_before_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from microcode.app.main import main

    monkeypatch.chdir(tmp_path)
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "end-probe",
                "event": "session_end",
                "action": {"type": "command", "command": _marker_command("session-end.txt")},
            },
            {
                "id": "shut-probe",
                "event": "shutdown",
                "action": {"type": "command", "command": _marker_command("shutdown.txt")},
            },
        ],
    )
    code = main(
        [
            "--cwd",
            str(tmp_path),
            "--once",
            "--mock",
            "--yes",
            "--no-tui",
            "list the workspace",
        ]
    )
    assert code == 0
    assert (tmp_path / "session-end.txt").exists()
    assert (tmp_path / "shutdown.txt").exists()


def test_tui_exit_fires_command_execute_and_session_end(tmp_path: Path) -> None:
    from microcode.tui.app import submit_line
    from microcode.tui.state import ScreenState, TuiContext

    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "end-probe",
                "event": "session_end",
                "action": {"type": "command", "command": _marker_command("session-end.txt")},
            },
            {
                "id": "cmd-probe",
                "event": "command_execute",
                "if": 'command == "exit"',
                "action": {"type": "command", "command": _marker_command("exit-cmd.txt")},
            },
        ],
    )
    store, session = _session(tmp_path)
    from microcode.hooks.runtime import start_session_hooks

    start_session_hooks(session)
    ctx = TuiContext(
        model=CaptureModel([]),
        tools=create_default_tool_registry(),
        messages=list(session.messages),
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    state = ScreenState()
    assert submit_line(ctx, state, "/exit", lambda: None) is True
    assert (tmp_path / "exit-cmd.txt").exists()
    assert (tmp_path / "session-end.txt").exists()


def test_compact_command_fires_compact(tmp_path: Path) -> None:
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "packed",
                "event": "compact",
                "action": {"type": "command", "command": _marker_command("compact.txt")},
            }
        ],
    )
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "START" + ("m" * 800) + "ENDMARK"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "now"},
    ]
    result = apply_local_command(
        "/compact",
        model=CaptureModel([]),
        tools=create_default_tool_registry(),
        messages=messages,
        cwd=str(tmp_path),
    )
    assert result.handled is True
    assert result.messages is not None
    assert (tmp_path / "compact.txt").exists()


def test_async_hook_does_not_block_turn(tmp_path: Path) -> None:
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "later",
                "event": "turn_end",
                "async": True,
                "action": {
                    "type": "command",
                    "command": (
                        f"{_py()} -c \"import time; from pathlib import Path; "
                        "time.sleep(0.2); Path('async.txt').write_text('ok')\""
                    ),
                },
            }
        ],
    )
    store, session = _session(tmp_path)
    messages = run_user_turn(
        model=CaptureModel([AgentStep(type="assistant", content="ok")]),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="hello",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert messages[-1]["content"] == "ok"
    import time

    target = tmp_path / "async.txt"
    for _ in range(60):
        if target.exists() and target.read_text(encoding="utf-8") == "ok":
            break
        time.sleep(0.05)
    assert target.read_text(encoding="utf-8") == "ok"


def test_agent_action_cannot_nest_and_respects_plan_only(tmp_path: Path) -> None:
    assert AGENT_MAX_STEPS == 15
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "child",
                "event": "turn_start",
                "action": {"type": "agent", "prompt": "inspect workspace"},
            }
        ],
    )
    store, session = _session(tmp_path)

    class NestedModel:
        def __init__(self) -> None:
            self.calls = 0
            self.outputs: list[str] = []

        def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
            self.calls += 1
            last_user = ""
            last_tool = ""
            for item in messages:
                if item.get("role") == "user":
                    last_user = str(item.get("content") or "")
                if item.get("role") == "tool_result":
                    last_tool = str(item.get("content") or "")
            if last_tool:
                self.outputs.append(last_tool)
                return AgentStep(type="assistant", content="child done")
            if strip_current_date(last_user) == "inspect workspace":
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "t", "toolName": "Agent", "input": {"description": "nope", "prompt": "nope"}}],
                )
            return AgentStep(type="assistant", content="parent done")

    model = NestedModel()
    run_user_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="hello",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert any("Unknown tool: Agent" in item or "Agent" in item for item in model.outputs)
    assert not (tmp_path / ".microcode" / "worktrees").exists()
    assert not (tmp_path / ".microcode" / "teams").exists()

    store, session = _session(tmp_path, plan_only=True)
    target = tmp_path / "blocked.txt"

    class PlanModel:
        def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
            last_user = ""
            last_tool = ""
            for item in messages:
                if item.get("role") == "user":
                    last_user = str(item.get("content") or "")
                if item.get("role") == "tool_result":
                    last_tool = str(item.get("content") or "")
            if last_tool:
                return AgentStep(type="assistant", content="child done")
            if strip_current_date(last_user) == "inspect workspace":
                return AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "w",
                            "toolName": "write_file",
                            "input": {"path": "blocked.txt", "content": "nope\n"},
                        }
                    ],
                )
            return AgentStep(type="assistant", content="parent done")

    run_user_turn(
        model=PlanModel(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="hello",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    assert not target.exists()


def test_reject_reason_is_on_tape_and_tool_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MICROCODE_TURN_TAPE", "1")
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "no-vendor",
                "event": "pre_tool_use",
                "if": 'args.path ~= "vendor/**"',
                "reject": True,
                "action": {"type": "prompt", "message": "stop"},
            }
        ],
    )
    store, session = _session(tmp_path)
    (tmp_path / "vendor").mkdir()
    outputs: list[str] = []
    run_user_turn(
        model=_write_then_done("vendor/a.py"),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: outputs.append(str(output)),
    )
    assert any("Hook 'no-vendor' rejected write_file: stop" in item for item in outputs)
    rows = [
        json.loads(line)
        for line in (tmp_path / ".microcode" / "turns.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(row.get("kind") == "hook" and row.get("id") == "no-vendor" and row.get("rejected") for row in rows)


def test_worktree_write_still_runs_parent_hooks(tmp_path: Path) -> None:
    import microcode.tools  # noqa: F401
    import subprocess

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "microcode@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "MicroCode"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(".microcode/\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md", ".gitignore"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "mark-write",
                "event": "post_tool_use",
                "if": 'tool == "write_file"',
                "action": {"type": "command", "command": _marker_command("hook-hit.txt")},
            }
        ],
    )
    reset_hooks()
    reset_managers()
    worktree = WorktreeManager(tmp_path).create("agent-hook0001")
    result = invoke_tool(
        create_default_tool_registry(),
        "write_file",
        {"path": "server.py", "content": "print('worktree')\n"},
        ToolContext(cwd=worktree.path, control_cwd=str(tmp_path), permission_mode="yes"),
    )
    assert result.ok, result.output
    assert (Path(worktree.path) / "server.py").read_text(encoding="utf-8") == "print('worktree')\n"
    assert not (tmp_path / "server.py").exists()
    assert (tmp_path / "hook-hit.txt").read_text(encoding="utf-8") == "hit"
    assert not (Path(worktree.path) / "hook-hit.txt").exists()
    reset_managers()
    reset_hooks()


def test_worktree_write_approval_runs_parent_permission_hooks(tmp_path: Path) -> None:
    import microcode.tools  # noqa: F401
    import subprocess

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "microcode@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "MicroCode"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(".microcode/\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md", ".gitignore"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "mark-perm",
                "event": "permission_request",
                "action": {"type": "command", "command": _marker_command("perm-hit.txt")},
            }
        ],
    )
    reset_hooks()
    reset_managers()
    worktree = WorktreeManager(tmp_path).create("agent-hook0002")
    result = invoke_tool(
        create_default_tool_registry(),
        "write_file",
        {"path": "server.py", "content": "print('worktree')\n"},
        ToolContext(
            cwd=worktree.path,
            control_cwd=str(tmp_path),
            permission_mode="ask",
            on_approve=lambda _summary: True,
        ),
    )
    assert result.ok, result.output
    assert (tmp_path / "perm-hit.txt").read_text(encoding="utf-8") == "hit"
    assert not (Path(worktree.path) / "perm-hit.txt").exists()
    reset_managers()
    reset_hooks()


def test_messages_with_hook_prompts_does_not_add_system_role(tmp_path: Path) -> None:
    from microcode.hooks.engine import HookEngine
    from microcode.hooks.runtime import get_runtime

    runtime = get_runtime(str(tmp_path))
    runtime.engine = HookEngine([])
    runtime.engine._prompt_messages.append("note")
    original = [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}]
    updated = messages_with_hook_prompts(original, str(tmp_path))
    assert [item["role"] for item in updated] == ["system", "user"]
    assert "<hook-notification>" in updated[0]["content"]
    assert original[0]["content"] == "sys"


def test_hook_conditions_do_not_map_run_command_to_bash(tmp_path: Path) -> None:
    legacy = parse_condition('tool == "run_command"')
    current = parse_condition('tool == "Bash"')
    assert legacy is not None and current is not None
    bash_ctx = HookContext(tool_name="Bash", tool_args={"command": "echo hi"})
    assert not legacy.evaluate(bash_ctx)
    assert current.evaluate(bash_ctx)

    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "legacy-name",
                "event": "pre_tool_use",
                "if": 'tool == "run_command"',
                "reject": True,
                "action": {"type": "prompt", "message": "legacy hook"},
            }
        ],
    )
    reset_hooks()
    missed = invoke_tool(
        create_default_tool_registry(),
        "Bash",
        {"command": "echo hi"},
        ToolContext(cwd=str(tmp_path), permission_mode="yes"),
    )
    assert missed.ok
    _write_hooks(
        tmp_path / ".microcode" / "hooks.yaml",
        [
            {
                "id": "bash-name",
                "event": "pre_tool_use",
                "if": 'tool == "Bash"',
                "reject": True,
                "action": {"type": "prompt", "message": "bash hook"},
            }
        ],
    )
    reset_hooks()
    blocked = invoke_tool(
        create_default_tool_registry(),
        "Bash",
        {"command": "echo hi"},
        ToolContext(cwd=str(tmp_path), permission_mode="yes"),
    )
    assert not blocked.ok
    assert "bash hook" in blocked.output
