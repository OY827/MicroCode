import json
import socket
import sqlite3
import time
import urllib.request

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.app import repl
from microcode.server.app import create_app
from microcode.session.store import SessionStore


def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def _live_client(app) -> TestClient:
    client = TestClient(app)
    client.__enter__()
    return client


def test_saved_local_result_reloads_with_the_same_roles(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    calls: list[str] = []

    def refuse_turn(*_args, **_kwargs):
        calls.append("run_user_turn")
        raise AssertionError("run_user_turn")

    async def refuse_arun(*_args, **_kwargs):
        calls.append("arun_user_turn")
        raise AssertionError("arun_user_turn")

    monkeypatch.setattr(repl, "run_user_turn", refuse_turn)
    monkeypatch.setattr(repl, "arun_user_turn", refuse_arun)
    client = TestClient(create_app(str(tmp_path)))

    created = client.post("/api/sessions")
    assert created.status_code == 201
    session_id = created.json()["id"]
    assert created.json()["cwd"] == str(tmp_path.resolve())
    assert created.json()["messages"] == []

    store = SessionStore(tmp_path)
    session = store.load(session_id)
    session.messages.append({"role": "assistant", "content": "local status"})
    store.save(session)

    listed = client.get("/api/sessions")
    assert listed.status_code == 200
    assert listed.json()["sessions"][0]["id"] == session_id
    assert listed.json()["sessions"][0]["title"] == session_id
    assert listed.json()["sessions"][0]["message_count"] == 1

    loaded = client.get(f"/api/sessions/{session_id}")
    assert loaded.status_code == 200
    body = loaded.json()
    stored = SessionStore(tmp_path).load(session_id)
    assert body["message_count"] == len(stored.messages)
    assert body["roles"] == [message["role"] for message in stored.messages]
    assert body["messages"] == stored.messages
    assert calls == []


def test_delete_session_drops_it_from_the_list(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    client = TestClient(create_app(str(tmp_path)))
    first = client.post("/api/sessions").json()["id"]
    second = client.post("/api/sessions").json()["id"]

    deleted = client.delete(f"/api/sessions/{second}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] == second

    listed = [item["id"] for item in client.get("/api/sessions").json()["sessions"]]
    assert second not in listed
    assert first in listed
    missing = client.get(f"/api/sessions/{second}")
    assert missing.status_code == 404
    assert not SessionStore(tmp_path).exists(second)
    assert SessionStore(tmp_path).latest_id() == first


def test_delete_unknown_session_returns_404(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    client = TestClient(create_app(str(tmp_path)))
    missing = "missing-session"
    response = client.delete(f"/api/sessions/{missing}")
    assert response.status_code == 404
    assert response.json()["error"] == f"Session not found: {missing}"


def test_delete_refuses_while_a_turn_is_running(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = client.post("/api/sessions").json()["id"]
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/write notes.md::hello"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    turn = app.state.turns[turn_id]
    for _ in range(500):
        if turn.pending is not None or turn.finished.is_set():
            break
        time.sleep(0.01)

    rejected = client.delete(f"/api/sessions/{session_id}")
    assert rejected.status_code == 409
    assert session_id in rejected.json()["error"]
    assert client.get(f"/api/sessions/{session_id}").status_code == 200

    client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")


def test_web_first_turn_stores_plain_transcript_without_compact_marker(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = client.post("/api/sessions").json()["id"]
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "hello"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        body = "".join(response.iter_text())
    assert "event: done" in body

    store = SessionStore(tmp_path)
    loaded = store.load(session_id)
    assert loaded.messages[0].get("role") == "system"
    assert any(message.get("role") == "user" for message in loaded.messages)
    assert any(message.get("role") == "assistant" for message in loaded.messages)
    conn = sqlite3.connect(store.db_path)
    try:
        rows = conn.execute(
            "SELECT type, role FROM messages WHERE session_id = ? ORDER BY id", (session_id,)
        ).fetchall()
    finally:
        conn.close()
    types = [row[0] for row in rows]
    roles = [row[1] for row in rows]
    assert "compact" not in types
    assert roles.count("user") == 1
    assert roles.count("system") == 1
    assert roles[0] == "system"

    before = loaded.messages
    reloaded = client.get(f"/api/sessions/{session_id}")
    assert reloaded.status_code == 200
    assert store.load(session_id).messages == before


def test_delete_session_drops_its_graph_thread(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    from microcode.session.graph_store import load_thread_messages

    client = _live_client(create_app(str(tmp_path), mock=True))
    session_id = client.post("/api/sessions").json()["id"]
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "list the workspace"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        body = "".join(response.iter_text())
    assert "event: done" in body
    assert load_thread_messages(str(tmp_path), session_id) is not None

    deleted = client.delete(f"/api/sessions/{session_id}")
    assert deleted.status_code == 200
    assert load_thread_messages(str(tmp_path), session_id) is None


def test_session_list_uses_short_title_from_first_user_message(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    client = TestClient(create_app(str(tmp_path)))
    empty_id = client.post("/api/sessions").json()["id"]
    titled_id = client.post("/api/sessions").json()["id"]
    store = SessionStore(tmp_path)
    session = store.load(titled_id)
    session.messages.append({"role": "assistant", "content": "hello"})
    session.messages.append(
        {
            "role": "user",
            "content": "  Review the cartoon workbench layout and keep the right pane editable  ",
        }
    )
    store.save(session)

    listed = {item["id"]: item for item in client.get("/api/sessions").json()["sessions"]}
    assert listed[empty_id]["title"] == empty_id
    expected = "Review the cartoon workbench layout and keep the right pane editable"[:40]
    assert listed[titled_id]["title"] == expected
    assert len(listed[titled_id]["title"]) == 40


def test_session_title_ignores_injected_team_notifications(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    client = TestClient(create_app(str(tmp_path)))
    session_id = client.post("/api/sessions").json()["id"]
    store = SessionStore(tmp_path)
    session = store.load(session_id)
    session.messages.append(
        {
            "role": "user",
            "content": (
                "继续任务\n"
                "<team-notification>\nfrom: documenter\nkind: message\ntype: text\n"
                "summary: worktree 顶层文件列表\nmessage: done\n</team-notification>\n"
                "<task-notification>\nid: 1\nname: explore\nstatus: Done\nresult: ok\n</task-notification>"
            ),
        }
    )
    session.messages.append(
        {
            "role": "user",
            "content": "<team-notification>\nfrom: tester\nkind: idle\ntype: idle\nsummary: tester idle\nmessage: tester is idle\n</team-notification>",
        }
    )
    store.save(session)

    listed = {item["id"]: item for item in client.get("/api/sessions").json()["sessions"]}
    assert listed[session_id]["title"] == "继续任务"
    assert listed[session_id]["full_title"] == "继续任务"
    assert "<team-notification>" not in listed[session_id]["full_title"]


def test_unknown_session_returns_404(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    client = TestClient(create_app(str(tmp_path)))
    missing = "missing-session"
    response = client.get(f"/api/sessions/{missing}")
    assert response.status_code == 404
    assert missing in response.text
    assert response.json()["error"] == f"Session not found: {missing}"
