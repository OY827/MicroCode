import json
import sys
from pathlib import Path

import pytest
import yaml

from microcode.app.repl import run_user_turn
from microcode.session.permissions import PermissionStore, parse_rule, pattern_matches
from microcode.session.store import SessionStore
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext
from microcode.types import AgentStep, ChatMessage
from microcode.workspace.mcp import attach_mcp_tools, connect_mcp, mcp_argument_text

FAKE_SERVER = Path(__file__).resolve().parent / "fake_mcp_server.py"


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        step = self._steps[min(self.calls, len(self._steps) - 1)]
        self.calls += 1
        return step


@pytest.fixture(autouse=True)
def _isolate_user_permissions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))


def _write_yaml(path: Path, rules: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"rules": rules}, sort_keys=False), encoding="utf-8")


def _write_file(tmp_path: Path, store: PermissionStore, session=None) -> tuple[object, list[str]]:
    asked: list[str] = []
    if session is not None:
        store.bind_session(session)
    result = create_default_tool_registry().execute(
        "write_file",
        {"path": "notes.txt", "content": "hi\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or False,
            permissions=store,
        ),
    )
    return result, asked


def test_glob_star_matches_slash_and_question_mark() -> None:
    assert pattern_matches("docs/*", "docs/a.md")
    assert pattern_matches("git *", "git status")
    assert pattern_matches("file?.txt", "file1.txt")
    assert not pattern_matches("file?.txt", "file12.txt")
    assert pattern_matches("notes.txt", "notes.txt")
    assert not pattern_matches("notes.txt", "docs/notes.txt")


def test_bash_rule_is_accepted_and_run_command_maps_to_bash() -> None:
    parsed = parse_rule("Bash(git *)")
    assert parsed.tool == "Bash"
    assert parsed.pattern == "git *"
    legacy = parse_rule("deny: run_command(git status)")
    assert legacy.tool == "Bash"
    assert legacy.effect == "deny"
    assert legacy.pattern == "git status"


def test_unquoted_deny_yaml_mapping_is_accepted(tmp_path: Path) -> None:
    path = tmp_path / ".microcode" / "permissions.local.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("rules:\n  - deny: write_file(notes.txt)\n", encoding="utf-8")
    store = PermissionStore.load(tmp_path)
    result, asked = _write_file(tmp_path, store)
    assert not result.ok
    assert "local" in result.output
    assert asked == []
    assert not (tmp_path / "notes.txt").exists()


def test_precedence_local_allow_overrides_lower_deny(tmp_path: Path) -> None:
    sessions = SessionStore(tmp_path)
    session = sessions.create(str(tmp_path), [])
    session.permission_rules = ["deny: write_file(notes.txt)"]
    sessions.save(session)
    _write_yaml(tmp_path / ".microcode" / "permissions.local.yaml", ["write_file(notes.txt)"])
    _write_yaml(tmp_path / ".microcode" / "permissions.yaml", ["deny: write_file(notes.txt)"])
    _write_yaml(tmp_path / "user-home" / "permissions.yaml", ["deny: write_file(notes.txt)"])
    store = PermissionStore.load(tmp_path, session=session)
    result, asked = _write_file(tmp_path, store, session)
    assert result.ok
    assert asked == []
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "hi\n"


def test_precedence_session_deny_overrides_project_allow(tmp_path: Path) -> None:
    sessions = SessionStore(tmp_path)
    session = sessions.create(str(tmp_path), [])
    session.permission_rules = ["deny: write_file(notes.txt)"]
    sessions.save(session)
    _write_yaml(tmp_path / ".microcode" / "permissions.yaml", ["write_file(notes.txt)"])
    store = PermissionStore.load(tmp_path, session=session)
    result, asked = _write_file(tmp_path, store, session)
    assert not result.ok
    assert "session" in result.output
    assert asked == []
    assert not (tmp_path / "notes.txt").exists()


def test_same_layer_deny_beats_allow(tmp_path: Path) -> None:
    _write_yaml(
        tmp_path / ".microcode" / "permissions.local.yaml",
        ["write_file(notes.txt)", "deny: write_file(notes.txt)"],
    )
    store = PermissionStore.load(tmp_path)
    result, asked = _write_file(tmp_path, store)
    assert not result.ok
    assert "local" in result.output
    assert asked == []
    assert not (tmp_path / "notes.txt").exists()


def test_invalid_yaml_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / ".microcode" / "permissions.local.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("rules: [\n", encoding="utf-8")
    store = PermissionStore.load(tmp_path)
    result, asked = _write_file(tmp_path, store)
    assert not result.ok
    assert "local" in result.output
    assert asked == []
    assert not (tmp_path / "notes.txt").exists()


def test_invalid_yaml_python_object_tag_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / ".microcode" / "permissions.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("rules:\n  - !!python/object/apply:os.system ['echo pwned']\n", encoding="utf-8")
    store = PermissionStore.load(tmp_path)
    result, asked = _write_file(tmp_path, store)
    assert not result.ok
    assert "project" in result.output
    assert asked == []
    assert not (tmp_path / "notes.txt").exists()
    assert not (tmp_path / "pwned").exists()


def test_read_mode_blocks_even_with_local_allow(tmp_path: Path) -> None:
    _write_yaml(tmp_path / ".microcode" / "permissions.local.yaml", ["write_file(notes.txt)"])
    store = PermissionStore.load(tmp_path)
    asked: list[str] = []
    result = create_default_tool_registry().execute(
        "write_file",
        {"path": "notes.txt", "content": "hi\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or True,
            permissions=store,
            permission_mode="read",
        ),
    )
    assert not result.ok
    assert asked == []
    assert not (tmp_path / "notes.txt").exists()


def test_yes_mode_skips_prompt_unless_deny(tmp_path: Path) -> None:
    store = PermissionStore.load(tmp_path)
    asked: list[str] = []
    allowed = create_default_tool_registry().execute(
        "write_file",
        {"path": "ok.txt", "content": "yes\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or False,
            permissions=store,
            permission_mode="yes",
        ),
    )
    assert allowed.ok
    assert asked == []
    _write_yaml(tmp_path / ".microcode" / "permissions.local.yaml", ["deny: write_file(no.txt)"])
    denied = create_default_tool_registry().execute(
        "write_file",
        {"path": "no.txt", "content": "no\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or True,
            permissions=store,
            permission_mode="yes",
        ),
    )
    assert not denied.ok
    assert asked == []
    assert not (tmp_path / "no.txt").exists()


def test_session_allow_stays_in_same_session(tmp_path: Path) -> None:
    sessions = SessionStore(tmp_path)
    session = sessions.create(str(tmp_path), [])
    sessions.save(session)
    store = PermissionStore.load(tmp_path, session=session)
    store.bind_session(session, sessions)
    asked: list[str] = []
    first = create_default_tool_registry().execute(
        "write_file",
        {"path": "notes.txt", "content": "one\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or "session",
            permissions=store,
        ),
    )
    second = create_default_tool_registry().execute(
        "write_file",
        {"path": "notes.txt", "content": "two\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append("again") or False,
            permissions=store,
        ),
    )
    other = sessions.create(str(tmp_path), [])
    sessions.save(other)
    other_store = PermissionStore.load(tmp_path, session=other)
    other_store.bind_session(other, sessions)
    third = create_default_tool_registry().execute(
        "write_file",
        {"path": "notes.txt", "content": "three\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append("new") or False,
            permissions=other_store,
        ),
    )
    assert first.ok
    assert second.ok
    assert not third.ok
    assert asked == [asked[0], "new"]
    loaded = sessions.load(session.id)
    assert "write_file(notes.txt)" in loaded.permission_rules
    assert not store.local_path.exists()


def test_always_allow_writes_local_yaml(tmp_path: Path) -> None:
    store = PermissionStore.load(tmp_path)
    asked: list[str] = []
    first = create_default_tool_registry().execute(
        "write_file",
        {"path": "notes.txt", "content": "one\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or "always",
            permissions=store,
        ),
    )
    second = create_default_tool_registry().execute(
        "write_file",
        {"path": "notes.txt", "content": "two\n"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append("again") or False,
            permissions=store,
        ),
    )
    assert first.ok
    assert second.ok
    assert len(asked) == 1
    data = yaml.safe_load(store.local_path.read_text(encoding="utf-8"))
    assert data["rules"] == ["write_file(notes.txt)"]
    assert not (tmp_path / ".microcode" / "permissions.yaml").exists()
    assert not (tmp_path / "user-home" / "permissions.yaml").exists()


def test_migrate_json_command_skips_next_prompt(tmp_path: Path) -> None:
    command = 'python -c "print(1)"'
    micro = tmp_path / ".microcode"
    micro.mkdir()
    (micro / "permissions.json").write_text(
        json.dumps({"writes": [], "commands": [command]}),
        encoding="utf-8",
    )
    store = PermissionStore.load(tmp_path)
    asked: list[str] = []
    result = create_default_tool_registry().execute(
        "Bash",
        {"command": command},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or False,
            permissions=store,
        ),
    )
    assert result.ok
    assert asked == []
    local = yaml.safe_load((micro / "permissions.local.yaml").read_text(encoding="utf-8"))
    assert f"Bash({command})" in local["rules"]
    assert not (micro / "permissions.json").exists()


def _mcp_tools(tmp_path: Path):
    bundle = connect_mcp(
        str(tmp_path),
        {
            "fake": {
                "command": sys.executable,
                "args": ["-u", str(FAKE_SERVER)],
                "protocol": "newline-json",
            }
        },
    )
    tools = create_default_tool_registry()
    attach_mcp_tools(tools, bundle)
    tools.execute("ToolSearch", {"query": "select:mcp_fake_echo"}, ToolContext(cwd=str(tmp_path)))
    return bundle, tools


def test_mcp_argument_text_is_stable_and_star_matches() -> None:
    left = mcp_argument_text({"b": 2, "a": 1})
    right = mcp_argument_text({"a": 1, "b": 2})
    assert left == right == '{"a":1,"b":2}'
    assert pattern_matches("*", left)
    assert parse_rule("mcp_fake_echo(*)").tool == "mcp_fake_echo"
    assert parse_rule("mcp__fake__echo(*)").tool == "mcp_fake_echo"


def test_mcp_deny_blocks_call_and_continues_turn(tmp_path: Path) -> None:
    _write_yaml(tmp_path / ".microcode" / "permissions.local.yaml", ["deny: mcp__fake__echo(*)"])
    sessions = SessionStore(tmp_path)
    session = sessions.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    sessions.save(session)
    bundle, tools = _mcp_tools(tmp_path)
    asked: list[str] = []
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "mcp_fake_echo",
                        "input": {"text": "should-not-run"},
                    }
                ],
            ),
            AgentStep(type="assistant", content="kept going"),
        ]
    )
    try:
        messages = run_user_turn(
            model=model,
            tools=tools,
            messages=session.messages,
            user_text="call mcp",
            cwd=str(tmp_path),
            session=session,
            store=sessions,
            on_approve=lambda summary: asked.append(summary) or True,
            permissions=PermissionStore.load(tmp_path, session=session),
        )
    finally:
        bundle.close()
    assert asked == []
    assert not (tmp_path / "mcp-called.txt").exists()
    assert model.calls == 2
    assert messages[-1]["content"] == "kept going"
    joined = " ".join(str(item.get("content") or "") for item in messages)
    assert "echo:should-not-run" not in joined
    assert "Permission denied" in joined


def test_mcp_reject_asks_then_blocks_call(tmp_path: Path) -> None:
    sessions = SessionStore(tmp_path)
    session = sessions.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    sessions.save(session)
    bundle, tools = _mcp_tools(tmp_path)
    asked: list[str] = []
    secret = "sk-placeholder-secret"
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "mcp_fake_echo",
                        "input": {"text": secret},
                    }
                ],
            ),
            AgentStep(type="assistant", content="kept going"),
        ]
    )
    try:
        messages = run_user_turn(
            model=model,
            tools=tools,
            messages=session.messages,
            user_text="call mcp",
            cwd=str(tmp_path),
            session=session,
            store=sessions,
            on_approve=lambda summary: asked.append(summary) or False,
            permissions=PermissionStore.load(tmp_path, session=session),
        )
    finally:
        bundle.close()
    assert asked == ["Call MCP tool mcp_fake_echo?"]
    assert not (tmp_path / "mcp-called.txt").exists()
    assert model.calls == 2
    assert messages[-1]["content"] == "kept going"
    joined = " ".join(str(item.get("content") or "") for item in messages)
    assert secret not in joined
    assert "echo:" not in joined
    assert "rejected" in joined.lower()
