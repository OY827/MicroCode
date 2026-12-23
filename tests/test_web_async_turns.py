import json
import socket
import threading
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.server import turns
from microcode.server.app import create_app
from microcode.types import AgentStep


STREAM_SCRIPT = """\
import time
print("stream-one", flush=True)
time.sleep(1)
print("stream-two", flush=True)
"""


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


def _wait_for_pending(app, turn_id: str) -> None:
    turn = app.state.turns[turn_id]
    for _ in range(500):
        if turn.pending is not None or turn.finished.is_set():
            return
        time.sleep(0.01)
    raise AssertionError(f"turn {turn_id} never asked for a decision")


def _wait_for_event(app, turn_id: str, name: str) -> None:
    turn = app.state.turns[turn_id]
    for _ in range(500):
        if any(event == name for event, _payload in turn.events):
            return
        time.sleep(0.01)
    raise AssertionError(f"turn {turn_id} never emitted {name}")


def test_cancel_during_web_turn_does_not_require_pending_decision(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)

    class SlowModel:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            time.sleep(0.4)
            return AgentStep(type="assistant", content="too late")

    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: SlowModel())
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "think slowly"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    time.sleep(0.05)
    cancelled = client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    events = _finish_turn(client, session_id, turn_id)
    names = [item["event"] for item in events]
    assert "cancelled" in names
    assert events[-1]["event"] == "done"
    assert events[-1]["data"].get("stop_reason") == "cancelled"


def test_approval_wait_wakes_on_decision(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/write notes.md::first draft"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    decided = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "yes"},
    )
    assert decided.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    assert events[-1]["event"] == "done"
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "first draft"


def test_approval_wait_wakes_on_cancel(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/write notes.md::first draft"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    cancelled = client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")
    assert cancelled.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    names = [item["event"] for item in events]
    assert "cancelled" in names
    assert events[-1]["data"].get("stop_reason") in {"cancelled", ""}
    assert not (tmp_path / "notes.md").exists()


def test_concurrent_request_during_turn_wait(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    entered = threading.Event()

    class SlowModel:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            entered.set()
            time.sleep(1.2)
            return AgentStep(type="assistant", content="done")

    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: SlowModel())
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "think slowly"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    assert entered.wait(5)
    began = time.monotonic()
    health = client.get("/api/health")
    tree = client.get("/api/tree")
    elapsed = time.monotonic() - began
    assert health.status_code == 200
    assert tree.status_code == 200
    assert elapsed < 1.0
    events = _finish_turn(client, session_id, turn_id)
    assert events[-1]["event"] == "done"


def test_web_command_emits_tool_output_before_final_result(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    (tmp_path / "stream_demo.py").write_text(STREAM_SCRIPT, encoding="utf-8")
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/cmd python stream_demo.py"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    decided = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "yes"},
    )
    assert decided.status_code == 200
    _wait_for_event(app, turn_id, "tool_output")
    turn = app.state.turns[turn_id]
    live = "".join(
        payload.get("text", "")
        for name, payload in list(turn.events)
        if name == "tool_output"
    )
    assert "stream-one" in live
    events = _finish_turn(client, session_id, turn_id)
    names = [item["event"] for item in events]
    assert "tool_output" in names
    assert names.index("tool_output") < names.index("tool_result")
    result = next(item for item in events if item["event"] == "tool_result")
    assert "exit_code: 0" in result["data"]["output"]
    assert "stream-two" in result["data"]["output"]


def test_web_still_loads_builtin_tools_only() -> None:
    root = Path(__file__).resolve().parents[1]
    server = (root / "microcode" / "server" / "app.py").read_text(encoding="utf-8")
    turn_src = (root / "microcode" / "server" / "turns.py").read_text(encoding="utf-8")
    assert "connect_mcp" not in server
    assert "connect_mcp" not in turn_src
    assert "create_default_tool_registry()" in turn_src
