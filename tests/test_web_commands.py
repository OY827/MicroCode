import json
import socket
import sys
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.server import turns
from microcode.server.app import create_app
from microcode.tui.commands import SLASH_COMMANDS


def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def _parse_sse(text: str) -> list[dict]:
    events: list[dict] = []
    name = None
    data: list[str] = []
    for line in text.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data.append(line.split(":", 1)[1].strip())
        elif line == "" and name is not None:
            events.append({"event": name, "data": json.loads("\n".join(data))})
            name = None
            data = []
    return events


def _live_client(app) -> TestClient:
    client = TestClient(app)
    client.__enter__()
    return client


def _open_session(client: TestClient) -> str:
    created = client.post("/api/sessions")
    assert created.status_code == 201
    return created.json()["id"]


def _finish_turn(client: TestClient, session_id: str, turn_id: str) -> list[dict]:
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())
    return _parse_sse(body)


def _run_text(client: TestClient, session_id: str, text: str) -> list[dict]:
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": text})
    assert started.status_code == 202
    return _finish_turn(client, session_id, started.json()["turn_id"])


def _tokens(events: list[dict]) -> str:
    return "".join(item["data"].get("text", "") for item in events if item["event"] == "token")


def _wait_for_pending(app, turn_id: str) -> None:
    import time

    turn = app.state.turns[turn_id]
    for _ in range(500):
        if turn.pending is not None or turn.finished.is_set():
            return
        time.sleep(0.01)
    raise AssertionError(f"turn {turn_id} never asked for a decision")


class _NoCallModel:
    def next(self, _messages, on_text_delta=None):
        raise AssertionError("model must not be called for slash commands")


def _forbid_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(turns, "_model_for", lambda *_args: _NoCallModel())


def test_commands_endpoint_matches_slash_commands(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))

    response = client.get("/api/commands")

    assert response.status_code == 200
    commands = response.json()["commands"]
    assert {item["name"] for item in commands} == {command.name for command in SLASH_COMMANDS}
    assert all(item["hint"] and item["usage"] for item in commands)
    help_command = next(item for item in commands if item["name"] == "/help")
    assert "/h" in help_command["aliases"]
    assert "/?" in help_command["aliases"]


def test_commands_endpoint_lists_file_and_skill_commands(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    command_dir = tmp_path / ".microcode" / "commands"
    command_dir.mkdir(parents=True)
    (command_dir / "hello.md").write_text("Say hello to $ARGUMENTS\n", encoding="utf-8")
    skill_dir = tmp_path / ".microcode" / "skills" / "pytest"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: pytest\n---\n# Pytest\n\nRun tests with pytest -q.\n",
        encoding="utf-8",
    )
    client = _live_client(create_app(str(tmp_path), mock=True))

    response = client.get("/api/commands")
    names = {item["name"] for item in response.json()["commands"]}
    assert "/hello" in names
    assert "/pytest" in names
    help_command = next(item for item in response.json()["commands"] if item["name"] == "/help")
    assert "/h" in help_command["aliases"]


def test_status_readiness_compact_run_without_model(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)

    status = _run_text(client, session_id, "/status")
    status_text = _tokens(status)
    assert str(tmp_path) in status_text
    assert "tokens:" in status_text
    assert "200000" in status_text
    assert "auto compact at 167000" in status_text
    assert "80000" not in status_text
    assert status[-1]["event"] == "done"
    assert status[-1]["data"]["reload"] is False

    readiness = _run_text(client, session_id, "/readiness")
    assert _tokens(readiness)
    assert readiness[-1]["event"] == "done"

    compact = _run_text(client, session_id, "/compact")
    assert _tokens(compact)
    assert compact[-1]["event"] == "done"
    # /compact always returns a messages list, so the browser refreshes history
    # while keeping the summary token (keep_events).
    assert compact[-1]["data"]["reload"] is True
    assert compact[-1]["data"]["keep_events"] is True

    # Pure local commands do not touch the saved history.
    stored = json.loads(
        (tmp_path / ".microcode" / "sessions" / f"{session_id}.json").read_text(encoding="utf-8")
    )
    assert stored["messages"] == []


def test_web_hooks_command_lists_same_ids_as_cli(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    hooks_dir = tmp_path / ".microcode"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    (hooks_dir / "hooks.yaml").write_text(
        "hooks:\n  - id: boot\n    event: session_start\n    action:\n      type: prompt\n      message: hello from hook\n",
        encoding="utf-8",
    )
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)

    events = _run_text(client, session_id, "/hooks")
    text = _tokens(events)
    assert "boot" in text
    assert events[-1]["event"] == "done"

    from microcode.app.repl import apply_local_command
    from microcode.model.mock import MockModelAdapter
    from microcode.tools import create_default_tool_registry

    cli = apply_local_command(
        "/hooks",
        model=MockModelAdapter(),
        tools=create_default_tool_registry(),
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert "boot" in cli.output


def test_web_shutdown_fires_session_end(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    hooks_dir = tmp_path / ".microcode"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    marker = (tmp_path / "session-end.txt").as_posix()
    python = Path(sys.executable).as_posix()
    (hooks_dir / "hooks.yaml").write_text(
        "hooks:\n"
        "  - id: end-probe\n"
        "    event: session_end\n"
        "    action:\n"
        "      type: command\n"
        f"      command: '\"{python}\" -c \"from pathlib import Path; Path(r\\\"{marker}\\\").write_text(\\\"end\\\")\"'\n",
        encoding="utf-8",
    )
    client = _live_client(create_app(str(tmp_path), mock=True))
    _open_session(client)
    client.__exit__(None, None, None)
    assert (tmp_path / "session-end.txt").read_text(encoding="utf-8") == "end"


def test_web_session_start_prompt_enters_model_system(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    hooks_dir = tmp_path / ".microcode"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    (hooks_dir / "hooks.yaml").write_text(
        "hooks:\n  - id: boot\n    event: session_start\n    action:\n      type: prompt\n      message: hello from hook\n",
        encoding="utf-8",
    )
    captured: list[list] = []
    from microcode.model.mock import MockModelAdapter

    original = MockModelAdapter.next

    def capturing(self, messages, on_text_delta=None, on_thinking_delta=None):
        captured.append(list(messages))
        return original(self, messages, on_text_delta=on_text_delta, on_thinking_delta=on_thinking_delta)

    monkeypatch.setattr(MockModelAdapter, "next", capturing)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)
    _run_text(client, session_id, "list files")
    assert captured
    system = str(captured[0][0].get("content") or "")
    assert "<hook-notification>" in system
    assert "hello from hook" in system
    stored = json.loads(
        (tmp_path / ".microcode" / "sessions" / f"{session_id}.json").read_text(encoding="utf-8")
    )
    assert all("hello from hook" not in str(item.get("content") or "") for item in stored["messages"])


def test_unknown_slash_returns_400_with_command_name(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)

    rejected = client.post(f"/api/sessions/{session_id}/turns", json={"text": "/nosuchthing arg"})

    assert rejected.status_code == 400
    assert "/nosuchthing" in rejected.text
    assert "/help" in rejected.text


def test_shortcut_ls_runs_without_model(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    (tmp_path / "hello.txt").write_text("hi", encoding="utf-8")
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)

    events = _run_text(client, session_id, "/ls")

    names = [item["event"] for item in events]
    assert names.index("tool_start") < names.index("tool_result") < names.index("done")
    assert events[names.index("tool_start")]["data"]["name"] == "list_files"
    result = events[names.index("tool_result")]["data"]
    assert result["is_error"] is False
    assert "hello.txt" in result["output"]
    assert events[-1]["data"]["reload"] is False


def test_shortcut_cmd_runs_bash_chain(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from microcode.session.store import SessionStore

    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)
    store = SessionStore(tmp_path)
    session = store.load(session_id)
    session.permission_mode = "yes"
    store.save(session)

    events = _run_text(client, session_id, "/cmd echo hi && echo bye")

    names = [item["event"] for item in events]
    start = events[names.index("tool_start")]["data"]
    result = events[names.index("tool_result")]["data"]
    assert start["name"] == "Bash"
    assert result["is_error"] is False
    assert "hi" in result["output"]
    assert "bye" in result["output"]
    assert "run_command" not in result["output"]


def test_compact_keep_events_when_history_changes(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)
    path = tmp_path / ".microcode" / "sessions" / f"{session_id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["messages"] = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hi"},
        {
            "role": "assistant_tool_call",
            "toolUseId": "1",
            "toolName": "read_file",
            "input": {"path": "a.py"},
        },
        {
            "role": "tool_result",
            "toolUseId": "1",
            "toolName": "read_file",
            "content": "x" * 8000,
            "isError": False,
        },
        {"role": "assistant", "content": "done"},
    ]
    path.write_text(json.dumps(data), encoding="utf-8")

    events = _run_text(client, session_id, "/compact")
    done = events[-1]["data"]
    assert done["reload"] is True
    assert done["keep_events"] is True
    assert _tokens(events)


def test_web_compact_spills_oversized_tool_result(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)
    path = tmp_path / ".microcode" / "sessions" / f"{session_id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    blob = "HEAD" + ("z" * 50_010) + "TAIL"
    data["messages"] = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "read"},
        {
            "role": "assistant_tool_call",
            "toolUseId": "spill-web",
            "toolName": "read_file",
            "input": {"path": "big.txt"},
        },
        {
            "role": "tool_result",
            "toolUseId": "spill-web",
            "toolName": "read_file",
            "content": blob,
            "isError": False,
        },
        {"role": "assistant", "content": "done"},
        {"role": "user", "content": "next"},
    ]
    path.write_text(json.dumps(data), encoding="utf-8")

    events = _run_text(client, session_id, "/compact")
    assert events[-1]["event"] == "done"
    assert _tokens(events)
    stored = json.loads(path.read_text(encoding="utf-8"))
    stub = str(stored["messages"][3]["content"])
    assert stub.startswith("[compacted]")
    assert (tmp_path / ".microcode" / "tool-results" / "spill-web.txt").is_file()
    shown = client.get(f"/api/sessions/{session_id}")
    assert shown.status_code == 200
    body = shown.json()
    assert body["context_window"] == 200_000
    assert body["auto_compact_at"] == 167_000
    assert "context_tokens" in body
    assert "context_chars" in body


def test_mcp_lists_connected_servers_after_web_startup(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    fake = Path(__file__).resolve().parent / "fake_mcp_server.py"
    config = tmp_path / ".microcode"
    config.mkdir(parents=True)
    (config / "mcp.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    "fake": {
                        "command": sys.executable,
                        "args": ["-u", str(fake)],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)

    events = _run_text(client, session_id, "/mcp")
    text = _tokens(events)
    assert "fake" in text
    assert "connected" in text
    assert "not connected in web" not in text


def test_permissions_and_todos_commands_use_app_stores(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)

    permissions = _run_text(client, session_id, "/permissions")
    assert permissions[-1]["event"] == "done"
    assert "No permission store." not in _tokens(permissions)

    todos = _run_text(client, session_id, "/todos")
    assert todos[-1]["event"] == "done"
    assert "No todo list." not in _tokens(todos)

    jobs = _run_text(client, session_id, "/jobs")
    assert jobs[-1]["event"] == "done"
    assert "No job list." not in _tokens(jobs)


def test_plan_control_views_and_toggles_current_session(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)

    shown = client.get(f"/api/sessions/{session_id}")
    assert shown.status_code == 200
    assert shown.json()["plan_only"] is False

    opened = client.post(f"/api/sessions/{session_id}/plan", json={"action": "on"})
    assert opened.status_code == 200
    assert opened.json()["plan_only"] is True
    assert "plan-only: on" in opened.json()["message"]

    viewed = client.post(f"/api/sessions/{session_id}/plan", json={"action": "show"})
    assert viewed.status_code == 200
    assert viewed.json()["plan_only"] is True

    slash = _run_text(client, session_id, "/plan")
    assert "plan-only: on" in _tokens(slash)

    closed = client.post(f"/api/sessions/{session_id}/plan", json={"action": "off"})
    assert closed.status_code == 200
    assert closed.json()["plan_only"] is False
    assert client.get(f"/api/sessions/{session_id}").json()["plan_only"] is False


def test_write_approval_then_undo_and_redo(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)

    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/write notes.md::phase five"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    decided = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "yes"},
    )
    assert decided.status_code == 200
    _finish_turn(client, session_id, turn_id)
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "phase five"

    undone = _run_text(client, session_id, "/undo")
    assert not (tmp_path / "notes.md").exists()
    assert undone[-1]["event"] == "done"

    redone = _run_text(client, session_id, "/redo")
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "phase five"
    assert redone[-1]["event"] == "done"


def test_changes_list_counts_lines_and_hand_edit_updates_them(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/write notes.md::one\ntwo"},
    )
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    assert client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "yes"},
    ).status_code == 200
    _finish_turn(client, session_id, turn_id)

    listed = client.get(f"/api/sessions/{session_id}/changes")
    assert listed.status_code == 200
    body = listed.json()
    assert len(body["files"]) == 1
    changed = body["files"][0]
    assert changed["path"] == "notes.md"
    assert changed["added"] == 2
    assert changed["removed"] == 0
    assert changed["action"] == "added"
    assert "+one" in changed["diff"] and "+two" in changed["diff"]
    assert [item["path"] for item in body["groups"]["added"]] == ["notes.md"]
    assert body["groups"]["modified"] == []
    assert body["groups"]["deleted"] == []

    opened = client.get(f"/api/sessions/{session_id}/file", params={"path": "notes.md"})
    assert opened.status_code == 200
    assert opened.json()["content"] == "one\ntwo"

    saved = client.put(
        f"/api/sessions/{session_id}/file",
        json={"path": "notes.md", "content": "one"},
    )
    assert saved.status_code == 200
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "one"
    again = client.get(f"/api/sessions/{session_id}/changes")
    changed_again = again.json()["files"][0]
    assert changed_again["path"] == "notes.md"
    assert changed_again["added"] == 1
    assert changed_again["removed"] == 0
    assert changed_again["action"] == "added"
    assert "+one" in changed_again["diff"]

    escaped = client.put(
        f"/api/sessions/{session_id}/file",
        json={"path": "../escape.txt", "content": "no"},
    )
    assert escaped.status_code == 400
    assert not (tmp_path.parent / "escape.txt").exists()


def _last_user_message(client: TestClient, session_id: str) -> str:
    messages = client.get(f"/api/sessions/{session_id}").json().get("messages") or []
    users = [str(message.get("content") or "") for message in messages if message.get("role") == "user"]
    assert users
    return users[-1]


def test_web_defined_agent_returns_summary(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)
    events = _run_text(client, session_id, "discover-agent explore look")
    text = _tokens(events)
    messages = client.get(f"/api/sessions/{session_id}").json().get("messages") or []
    joined = "\n".join(str(item.get("content") or "") for item in messages)
    assert "Explore summary" in text or "Explore summary" in joined or "notes.txt" in joined


def test_web_worktree_agent_returns_cleanup_summary(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    _block_network(monkeypatch)
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "microcode@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "MicroCode"], cwd=tmp_path, check=True)
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(".microcode/\n", encoding="utf-8")
    subprocess.run(["git", "add", "notes.txt", ".gitignore"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)
    events = _run_text(client, session_id, "discover-agent-worktree explore look")
    text = _tokens(events)
    messages = client.get(f"/api/sessions/{session_id}").json().get("messages") or []
    joined = "\n".join(str(item.get("content") or "") for item in messages)
    assert "Worktree cleaned up." in text or "Worktree cleaned up." in joined
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "hello\n"


def test_toolsearch_discovery_persists_across_turns_in_same_process(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from microcode.types import AgentStep

    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)

    class Probe:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            self.calls += 1
            if self.calls == 1:
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "1", "toolName": "ToolSearch", "input": {"query": "select:Agent"}}],
                )
            if self.calls == 2:
                return AgentStep(type="assistant", content="ready")
            if self.calls == 3:
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "2", "toolName": "Agent", "input": {"description": "probe"}}],
                )
            return AgentStep(type="assistant", content="probed")

    model = Probe()
    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: model)
    first = _run_text(client, session_id, "discover Agent")
    assert "ready" in _tokens(first)
    assert "Agent" in app.state.discovered_tools

    second = _run_text(client, session_id, "call Agent again")
    results = [item["data"] for item in second if item["event"] == "tool_result"]
    assert results
    output = str(results[-1].get("output") or "")
    assert "Unknown tool: Agent" not in output
    assert "Agent error: prompt is required" in output


def test_mode_endpoint_updates_session_permission_mode(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from microcode.session.store import SessionStore

    _block_network(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)
    assert client.get(f"/api/sessions/{session_id}").json()["permission_mode"] == "ask"

    invalid = client.post(f"/api/sessions/{session_id}/mode", json={"mode": "plan"})
    assert invalid.status_code == 400

    changed = client.post(f"/api/sessions/{session_id}/mode", json={"mode": "yes"})
    assert changed.status_code == 200
    assert changed.json()["permission_mode"] == "yes"
    assert "auto-approve" in changed.json()["message"]
    assert SessionStore(tmp_path).load(session_id).permission_mode == "yes"

    restored = client.post(f"/api/sessions/{session_id}/mode", json={"mode": "ask"})
    assert restored.status_code == 200
    assert restored.json()["permission_mode"] == "ask"


def test_web_team_create_spawn_and_send_message(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    from microcode.teams.manager import get_team_manager, reset_team_managers
    from microcode.worktree.manager import reset_managers

    _block_network(monkeypatch)
    reset_team_managers()
    reset_managers()
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "microcode@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "MicroCode"], cwd=tmp_path, check=True)
    (tmp_path / "server.py").write_text("print('main')\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(".microcode/\n", encoding="utf-8")
    subprocess.run(["git", "add", "server.py", ".gitignore"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)
    _run_text(client, session_id, "discover-team crew alice")
    messages = client.get(f"/api/sessions/{session_id}").json().get("messages") or []
    joined = "\n".join(str(item.get("content") or "") for item in messages)
    assert "crew" in joined
    assert "alice" in joined
    get_team_manager(tmp_path).wait_until_idle("alice")
    _run_text(client, session_id, "send-team alice hello")
    messages = client.get(f"/api/sessions/{session_id}").json().get("messages") or []
    sent = "\n".join(str(item.get("content") or "") for item in messages)
    assert "delivered" in sent or "Team message sent" in sent or "alice" in sent
    tree = client.get("/api/tree").json()
    names = [item.get("name") or item.get("path") for item in (tree.get("entries") or tree.get("files") or [])]
    blob = json.dumps(tree)
    assert "server.py" in blob
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    client.close()
    reset_team_managers()
    reset_managers()


def test_web_startup_cleans_stale_worktree(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    import time

    from microcode.worktree.manager import WorktreeManager, reset_managers

    _block_network(monkeypatch)
    subprocess_init = __import__("subprocess")
    subprocess_init.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess_init.run(["git", "config", "user.email", "microcode@example.com"], cwd=tmp_path, check=True)
    subprocess_init.run(["git", "config", "user.name", "MicroCode"], cwd=tmp_path, check=True)
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(".microcode/\n", encoding="utf-8")
    subprocess_init.run(["git", "add", "notes.txt", ".gitignore"], cwd=tmp_path, check=True, capture_output=True)
    subprocess_init.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    stale = WorktreeManager(tmp_path).create("agent-22222222")
    reset_managers()
    stamp = time.time() - 25 * 3600
    os.utime(stale.path, (stamp, stamp))
    client = _live_client(create_app(str(tmp_path), mock=True))
    try:
        assert client.get("/api/health").status_code in {200, 404}
        assert not Path(stale.path).exists()
    finally:
        client.close()
        reset_managers()


def test_web_prompt_and_plan_task_store_constructed_user_text(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    command_dir = tmp_path / ".microcode" / "commands"
    command_dir.mkdir(parents=True)
    (command_dir / "scan.md").write_text("/ls\n", encoding="utf-8")
    (command_dir / "wrap.md").write_text("/review extra\n", encoding="utf-8")
    client = _live_client(create_app(str(tmp_path), mock=True))

    scan_id = _open_session(client)
    _run_text(client, scan_id, "/scan")
    assert _last_user_message(client, scan_id) == "/ls"

    wrap_id = _open_session(client)
    _run_text(client, wrap_id, "/wrap")
    assert _last_user_message(client, wrap_id) == "/review extra"

    plan_id = _open_session(client)
    _run_text(client, plan_id, "/plan /ls")
    assert _last_user_message(client, plan_id) == "/ls"
    assert client.get(f"/api/sessions/{plan_id}").json()["plan_only"] is True

    review_id = _open_session(client)
    _run_text(client, review_id, "/plan /review extra")
    assert _last_user_message(client, review_id) == "/review extra"
    assert client.get(f"/api/sessions/{review_id}").json()["plan_only"] is True


def test_web_inline_and_fork_skill_commands_match_cli_shape(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    inline_dir = tmp_path / ".microcode" / "skills" / "pytest"
    inline_dir.mkdir(parents=True)
    (inline_dir / "SKILL.md").write_text(
        "---\nname: pytest\nmode: inline\n---\n# Pytest\n\nRun tests with pytest -q.\n",
        encoding="utf-8",
    )
    fork_dir = tmp_path / ".microcode" / "skills" / "audit"
    fork_dir.mkdir(parents=True)
    (fork_dir / "SKILL.md").write_text(
        "---\nname: audit\nmode: fork\ncontext: none\n---\nReview the current change.\n",
        encoding="utf-8",
    )
    client = _live_client(create_app(str(tmp_path), mock=True))

    inline_id = _open_session(client)
    _run_text(client, inline_id, "/pytest focus on cli")
    inline_messages = client.get(f"/api/sessions/{inline_id}").json().get("messages") or []
    inline_roles = [message.get("role") for message in inline_messages if message.get("role") != "system"]
    assert inline_roles[:3] == ["user", "assistant_tool_call", "tool_result"]
    assert inline_messages[-1]["role"] == "assistant"
    user = next(message for message in inline_messages if message.get("role") == "user")
    assert user["content"] == "/pytest focus on cli"
    call = next(message for message in inline_messages if message.get("role") == "assistant_tool_call")
    result = next(message for message in inline_messages if message.get("role") == "tool_result")
    assert call["toolName"] == "load_skill"
    assert call["toolUseId"] == result["toolUseId"]
    assert "focus on cli" in str(result.get("content") or "")

    fork_id = _open_session(client)
    _run_text(client, fork_id, "/audit")
    fork_messages = client.get(f"/api/sessions/{fork_id}").json().get("messages") or []
    fork_turn = [message for message in fork_messages if message.get("role") != "system"]
    assert fork_turn[0]["role"] == "user"
    assert fork_turn[0]["content"] == "/audit"
    assert fork_turn[-1]["role"] == "assistant"
    assert not any(
        message.get("role") == "assistant_tool_call" and message.get("toolName") == "load_skill"
        for message in fork_turn
    )


def test_web_clear_switches_to_new_session(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _forbid_model(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = _open_session(client)
    events = _run_text(client, session_id, "/clear")
    done = events[-1]
    assert done["event"] == "done"
    next_id = done["data"]["session_id"]
    assert next_id != session_id
    old = client.get(f"/api/sessions/{session_id}")
    assert old.status_code == 200
    fresh = client.get(f"/api/sessions/{next_id}")
    assert fresh.status_code == 200
    assert not any(message.get("role") == "user" for message in fresh.json().get("messages") or [])
