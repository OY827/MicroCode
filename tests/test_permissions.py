from pathlib import Path

import pytest
import yaml

from microcode.session.permissions import (
    PermissionStore,
    format_permission_mode,
    parse_decision,
    parse_mode_command,
    parse_permissions_command,
)
from microcode.session.store import SessionStore
from microcode.app.repl import run_repl, run_user_turn
from microcode.tools.registry import ToolContext
from microcode.tools import create_default_tool_registry
from microcode.types import AgentStep, ChatMessage


@pytest.fixture(autouse=True)
def _isolate_user_permissions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        step = self._steps[self.calls]
        self.calls += 1
        return step


def test_parse_decision() -> None:
    assert parse_decision(True) == (True, False)
    assert parse_decision(False) == (False, False)
    assert parse_decision("y") == (True, False)
    assert parse_decision("yes") == (True, False)
    assert parse_decision("a") == (True, True)
    assert parse_decision("always") == (True, True)
    assert parse_decision("n") == (False, False)
    assert parse_decision("") == (False, False)


def test_parse_permissions_command() -> None:
    assert parse_permissions_command("/permissions") == ("show", "", "")
    assert parse_permissions_command("/permissions clear") == ("clear", "", "")
    assert parse_permissions_command("/permissions remove write notes.txt") == (
        "remove",
        "write",
        "notes.txt",
    )
    assert parse_permissions_command("/permissions remove command pytest -q") == (
        "remove",
        "command",
        "pytest -q",
    )
    assert parse_permissions_command("/permissions remove") == ("help", "", "")
    assert parse_permissions_command("/permissions weird") == ("help", "", "")


def test_store_round_trip(tmp_path: Path) -> None:
    store = PermissionStore.load(tmp_path)
    assert store.allow("write", "notes.txt")
    assert store.allow("command", "pytest -q")
    assert not store.allow("write", "notes.txt")
    store.save()

    loaded = PermissionStore.load(tmp_path)
    assert loaded.is_allowed("write", "notes.txt")
    assert loaded.is_allowed("write", r"notes.txt")
    assert loaded.is_allowed("command", "pytest -q")
    assert not loaded.is_allowed("command", "pytest")
    data = yaml.safe_load((tmp_path / ".microcode" / "permissions.local.yaml").read_text(encoding="utf-8"))
    assert data == {"rules": ["write_file(notes.txt)", "run_command(pytest -q)"]}


def test_store_remove_and_clear(tmp_path: Path) -> None:
    store = PermissionStore.load(tmp_path)
    store.allow("write", "a.txt")
    store.allow("write", "b.txt")
    store.allow("command", "ls")
    assert store.remove("write", "a.txt")
    assert store.writes == ["b.txt"]
    store.clear()
    assert store.writes == []
    assert store.commands == []


def test_always_remembers_write_and_skips_next_prompt(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    store = PermissionStore.load(tmp_path)
    asked: list[str] = []

    def on_approve(summary: str) -> str:
        asked.append(summary)
        return "always"

    first = tools.execute(
        "write_file",
        {"path": "hello.txt", "content": "one\n"},
        ToolContext(cwd=str(tmp_path), on_approve=on_approve, permissions=store),
    )
    second = tools.execute(
        "write_file",
        {"path": "hello.txt", "content": "two\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda _summary: asked.append("again") or False,
            permissions=store,
        ),
    )

    assert first.ok
    assert second.ok
    assert len(asked) == 1
    assert store.writes == ["hello.txt"]
    assert (tmp_path / "hello.txt").read_text(encoding="utf-8") == "two\n"
    data = yaml.safe_load(store.local_path.read_text(encoding="utf-8"))
    assert data["rules"] == ["write_file(hello.txt)"]


def test_yes_once_does_not_remember(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    store = PermissionStore.load(tmp_path)
    asked = 0

    def on_approve(_summary: str) -> bool:
        nonlocal asked
        asked += 1
        return True

    tools.execute(
        "write_file",
        {"path": "hello.txt", "content": "one\n"},
        ToolContext(cwd=str(tmp_path), on_approve=on_approve, permissions=store),
    )
    tools.execute(
        "write_file",
        {"path": "hello.txt", "content": "two\n"},
        ToolContext(cwd=str(tmp_path), on_approve=on_approve, permissions=store),
    )

    assert asked == 2
    assert store.writes == []
    assert not store.local_path.is_file()


def test_auto_approve_does_not_remember(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    store = PermissionStore.load(tmp_path)
    result = tools.execute(
        "write_file",
        {"path": "hello.txt", "content": "hello\n"},
        ToolContext(cwd=str(tmp_path), permissions=store),
    )
    assert result.ok
    assert store.writes == []
    assert not store.local_path.is_file()


def test_remembered_command_skips_prompt(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    command = 'python -c "open(\'ran.txt\', \'w\').write(\'x\')"'
    store = PermissionStore.load(tmp_path)
    store.allow("command", command)
    asked: list[str] = []
    result = tools.execute(
        "run_command",
        {"command": command},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or False,
            permissions=store,
        ),
    )
    assert result.ok
    assert asked == []
    assert (tmp_path / "ran.txt").read_text(encoding="utf-8") == "x"


def test_always_remembers_command(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    store = PermissionStore.load(tmp_path)
    command = 'python -c "print(1)"'
    result = tools.execute(
        "run_command",
        {"command": command},
        ToolContext(cwd=str(tmp_path), on_approve=lambda _summary: "a", permissions=store),
    )
    assert result.ok
    assert store.commands == [command]
    data = yaml.safe_load(store.local_path.read_text(encoding="utf-8"))
    assert data["rules"] == [f"run_command({command})"]


def test_user_turn_uses_remembered_write(tmp_path: Path) -> None:
    store = PermissionStore.load(tmp_path)
    store.allow("write", "notes.txt")
    asked: list[str] = []
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "write_file",
                            "input": {"path": "notes.txt", "content": "hi\n"},
                        }
                    ],
                ),
                AgentStep(type="assistant", content="done"),
            ]
        ),
        tools=create_default_tool_registry(),
        messages=[{"role": "system", "content": "sys"}],
        user_text="write notes",
        cwd=str(tmp_path),
        on_approve=lambda summary: asked.append(summary) or False,
        permissions=store,
    )
    assert asked == []
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "hi\n"


def test_repl_permissions_commands(tmp_path: Path, capsys) -> None:
    store = PermissionStore.load(tmp_path)
    store.allow("write", "notes.txt")
    store.allow("command", "pytest -q")
    store.save()
    lines = iter(
        [
            "/permissions",
            "/permissions remove write notes.txt",
            "/permissions remove write missing.txt",
            "/permissions weird",
            "/permissions clear",
            "/permissions",
            "/exit",
        ]
    )

    run_repl(
        model=ScriptedModel([]),
        tools=create_default_tool_registry(),
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
        permissions=store,
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
    )

    err = capsys.readouterr().err
    assert "notes.txt" in err
    assert "pytest -q" in err
    assert "Removed write notes.txt" in err
    assert "Not found: write missing.txt" in err
    assert "Usage:" in err
    assert "Cleared session and local permission rules." in err
    assert "无规则" in err
    reloaded = PermissionStore.load(tmp_path)
    assert reloaded.writes == []
    assert reloaded.commands == []


def test_parse_mode_command() -> None:
    assert parse_mode_command("/mode") == ("show", "")
    assert parse_mode_command("/mode ask") == ("set", "ask")
    assert parse_mode_command("/mode yes") == ("set", "yes")
    assert parse_mode_command("/mode read") == ("set", "read")
    assert parse_mode_command("/mode weird") == ("help", "")
    assert "read" in format_permission_mode("read")


def test_read_mode_blocks_write_even_if_prompt_would_allow(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    store = PermissionStore.load(tmp_path)
    store.allow("write", "hello.txt")
    result = tools.execute(
        "write_file",
        {"path": "hello.txt", "content": "nope\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda _summary: True,
            permissions=store,
            permission_mode="read",
        ),
    )
    assert not result.ok
    assert "Read-only mode" in result.output
    assert "write to hello.txt" in result.output
    assert not (tmp_path / "hello.txt").exists()


def test_yes_mode_skips_prompt(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    asked: list[str] = []
    result = tools.execute(
        "write_file",
        {"path": "hello.txt", "content": "ok\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or False,
            permission_mode="yes",
        ),
    )
    assert result.ok
    assert asked == []
    assert (tmp_path / "hello.txt").read_text(encoding="utf-8") == "ok\n"


def test_repl_mode_command_persists(tmp_path: Path, capsys) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    lines = iter(["/mode", "/mode read", "/mode weird", "/mode yes", "/exit"])
    run_repl(
        model=ScriptedModel([]),
        tools=create_default_tool_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
        on_approve=lambda _summary: False,
    )
    err = capsys.readouterr().err
    assert "permission mode: ask" in err
    assert "block writes and commands" in err
    assert "Usage:" in err
    assert "auto-approve" in err
    loaded = store.load(session.id)
    assert loaded.permission_mode == "yes"


def test_user_reject_continues_turn(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    asked: list[str] = []
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "write_file",
                        "input": {"path": "notes.txt", "content": "hi\n"},
                    }
                ],
            ),
            AgentStep(type="assistant", content="kept going"),
        ]
    )
    messages = run_user_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write notes",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_approve=lambda summary: asked.append(summary) or False,
        permissions=PermissionStore.load(tmp_path),
    )
    assert asked
    assert not (tmp_path / "notes.txt").exists()
    assert model.calls == 2
    assert messages[-1]["content"] == "kept going"


def test_user_turn_honors_session_read_mode(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    session.permission_mode = "read"
    store.save(session)
    asked: list[str] = []
    run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "write_file",
                            "input": {"path": "notes.txt", "content": "hi\n"},
                        }
                    ],
                ),
                AgentStep(type="assistant", content="done"),
            ]
        ),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="write notes",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_approve=lambda summary: asked.append(summary) or True,
    )
    assert asked == []
    assert not (tmp_path / "notes.txt").exists()
