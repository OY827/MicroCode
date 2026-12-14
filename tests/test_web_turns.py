import json
import socket
import threading
import time
import urllib.request

import httpx
import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.server import turns
from microcode.server.app import create_app
from microcode.session.store import SessionStore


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


def _client(tmp_path) -> TestClient:
    client = TestClient(create_app(str(tmp_path), mock=True))
    client.timeout = httpx.Timeout(30.0)
    return client


def _open_session(client: TestClient) -> str:
    created = client.post("/api/sessions")
    assert created.status_code == 201
    return created.json()["id"]


def test_mock_turn_emits_tool_then_done_and_saves_messages(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    captured: dict = {}
    real = turns.run_user_turn

    def record(**kwargs):
        result = real(**kwargs)
        captured["messages"] = result
        return result

    monkeypatch.setattr(turns, "run_user_turn", record)
    client = _client(tmp_path)
    session_id = _open_session(client)

    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "list the workspace"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())

    events = _parse_sse(body)
    names = [item["event"] for item in events]
    assert "tool_start" in names
    assert names.index("tool_start") < names.index("done")
    assert events[names.index("tool_start")]["data"]["name"] == "list_files"
    stored = json.loads(
        (tmp_path / ".microcode" / "sessions" / f"{session_id}.json").read_text(encoding="utf-8")
    )
    assert stored["messages"] == captured["messages"]
    assert captured["messages"][-1]["role"] == "assistant"


def test_sweep_drops_only_old_finished_turns() -> None:
    stale = turns.Turn(id="stale", session_id="s")
    stale.finished_at = time.monotonic() - turns.FINISHED_TURN_TTL - 1
    stale.finished.set()
    fresh = turns.Turn(id="fresh", session_id="s")
    fresh.finished_at = time.monotonic()
    fresh.finished.set()
    running = turns.Turn(id="running", session_id="s")
    registry = {turn.id: turn for turn in (stale, fresh, running)}

    turns.sweep_finished_turns(registry)

    assert sorted(registry) == ["fresh", "running"]


def test_start_turn_sweeps_stale_turns(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    stale = turns.Turn(id="stale", session_id="old")
    stale.finished_at = time.monotonic() - turns.FINISHED_TURN_TTL - 1
    stale.finished.set()
    app.state.turns[stale.id] = stale
    client = TestClient(app)
    client.timeout = httpx.Timeout(30.0)
    session_id = _open_session(client)

    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "list the workspace"})

    assert started.status_code == 202
    assert stale.id not in app.state.turns
    turn_id = started.json()["turn_id"]
    assert turn_id in app.state.turns
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        body = "".join(response.iter_text())
    assert _parse_sse(body)[-1]["event"] == "done"


def test_second_turn_is_rejected_until_done(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    entered = threading.Event()
    release = threading.Event()
    real = turns.run_user_turn

    def blocked(**kwargs):
        entered.set()
        assert release.wait(5)
        return real(**kwargs)

    monkeypatch.setattr(turns, "run_user_turn", blocked)
    client = _client(tmp_path)
    session_id = _open_session(client)
    first = client.post(f"/api/sessions/{session_id}/turns", json={"text": "list the workspace"})
    assert first.status_code == 202
    assert entered.wait(5)
    second = client.post(f"/api/sessions/{session_id}/turns", json={"text": "again"})
    assert second.status_code == 409
    assert session_id in second.text
    release.set()
    turn_id = first.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        body = "".join(response.iter_text())
    assert _parse_sse(body)[-1]["event"] == "done"
    assert SessionStore(tmp_path).load(session_id).messages
