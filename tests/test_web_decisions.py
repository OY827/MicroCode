import json
import socket
import time
import urllib.request

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.server import turns
from microcode.server.app import create_app
from microcode.types import AgentStep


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


def _wait_for_finished(app, turn_id: str) -> None:
    turn = app.state.turns[turn_id]
    assert turn.finished.wait(5)


def _wait_for_event(app, turn_id: str, name: str) -> None:
    turn = app.state.turns[turn_id]
    for _ in range(500):
        if any(event == name for event, _payload in turn.events):
            return
        time.sleep(0.01)
    raise AssertionError(f"turn {turn_id} never emitted {name}")


class _AskModel:
    def __init__(self) -> None:
        self.calls = 0

    def next(self, messages, on_text_delta=None) -> AgentStep:
        self.calls += 1
        if any(
            message.get("role") == "tool_result" and message.get("toolName") == "ask_user"
            for message in messages
        ):
            return AgentStep(type="assistant", content="noted")
        return AgentStep(
            type="tool_calls",
            calls=[{"id": "ask-1", "toolName": "ask_user", "input": {"question": "what now?"}}],
        )


def _use_ask_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(turns, "_model_for", lambda *_args: _AskModel())


def test_rejected_write_leaves_no_file(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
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
        json={"decision": "no"},
    )
    assert decided.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    names = [item["event"] for item in events]
    assert "approval_required" in names
    assert "done" in names
    result = events[names.index("tool_result")]["data"]
    assert result["is_error"] is True
    assert "rejected" in result["output"].lower()
    assert not (tmp_path / "notes.md").exists()


def test_edit_writes_browser_text_and_ask_feeds_the_model(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/write notes.md::model draft"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    decided = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "edit", "content": "browser text"},
    )
    assert decided.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    pending = next(item for item in events if item["event"] == "approval_required")
    assert pending["data"]["kind"] == "write"
    assert "model draft" in pending["data"]["proposed"]
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "browser text"

    _use_ask_model(monkeypatch)
    asked = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "please ask"},
    )
    assert asked.status_code == 202
    ask_turn = asked.json()["turn_id"]
    _wait_for_event(app, ask_turn, "ask_required")
    answered = client.post(
        f"/api/sessions/{session_id}/turns/{ask_turn}/decision",
        json={"decision": "answer", "answer": "the browser answer"},
    )
    assert answered.status_code == 200
    ask_events = _finish_turn(client, session_id, ask_turn)
    names = [item["event"] for item in ask_events]
    assert names.index("ask_required") < names.index("done")
    stored = json.loads(
        (tmp_path / ".microcode" / "sessions" / f"{session_id}.json").read_text(encoding="utf-8")
    )
    answers = [
        message["content"]
        for message in stored["messages"]
        if message.get("role") == "tool_result" and message.get("toolName") == "ask_user"
    ]
    assert answers[-1] == "the browser answer"


def test_command_approval_yes_runs_and_no_rejects(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)

    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/cmd python -c \"print('approve-ok')\""},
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
    result = next(item for item in events if item["event"] == "tool_result")
    assert result["data"]["is_error"] is False
    assert "approve-ok" in result["data"]["output"]

    # The mock model shorts any turn that follows an earlier tool_result,
    # so the reject half needs a fresh session.
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/cmd python -c \"print('approve-ok')\""},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    decided = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "no"},
    )
    assert decided.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    result = next(item for item in events if item["event"] == "tool_result")
    assert result["data"]["is_error"] is True
    assert "rejected" in result["data"]["output"].lower()


def test_cancel_rejects_pending_write_and_unlocks_session(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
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

    # While the approval waits, the session reports its active turn so a
    # reloaded browser can re-attach.
    reading = client.get(f"/api/sessions/{session_id}")
    assert reading.status_code == 200
    active = reading.json()["active_turn"]
    assert active["id"] == turn_id
    assert active["pending"]["name"] == "approval_required"

    cancelled = client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")
    assert cancelled.status_code == 200

    events = _finish_turn(client, session_id, turn_id)
    names = [item["event"] for item in events]
    assert "cancelled" in names
    assert names.index("cancelled") < names.index("done")
    result = events[names.index("tool_result")]["data"]
    assert result["is_error"] is True
    assert not (tmp_path / "notes.md").exists()

    # The lock is released: no active turn reported, a new turn starts.
    assert "active_turn" not in client.get(f"/api/sessions/{session_id}").json()
    followup = client.post(f"/api/sessions/{session_id}/turns", json={"text": "list the workspace"})
    assert followup.status_code == 202
    followup_events = _finish_turn(client, session_id, followup.json()["turn_id"])
    assert followup_events[-1]["event"] == "done"


def test_cancel_during_generation_is_not_only_missing_decision(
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
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "think slowly"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    time.sleep(0.05)
    cancelled = client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")
    assert cancelled.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    assert events[-1]["data"].get("stop_reason") == "cancelled"


def test_cancel_while_turn_running_is_accepted(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)

    class SlowModel:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            time.sleep(0.4)
            return AgentStep(type="assistant", content="too late")

    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: SlowModel())
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "think slowly"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    time.sleep(0.05)
    cancelled = client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")
    assert cancelled.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    names = [item["event"] for item in events]
    assert "cancelled" in names
    assert events[-1]["event"] == "done"
    assert events[-1]["data"].get("stop_reason") == "cancelled"


def test_cancel_without_pending_returns_409(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "list the workspace"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    events = _finish_turn(client, session_id, turn_id)
    assert events[-1]["event"] == "done"

    cancelled = client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")
    assert cancelled.status_code == 409


def test_cancel_ask_feeds_cancel_marker(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    _use_ask_model(monkeypatch)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "please ask"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_event(app, turn_id, "ask_required")

    cancelled = client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")
    assert cancelled.status_code == 200

    events = _finish_turn(client, session_id, turn_id)
    assert "cancelled" in [item["event"] for item in events]
    stored = json.loads(
        (tmp_path / ".microcode" / "sessions" / f"{session_id}.json").read_text(encoding="utf-8")
    )
    answers = [
        message["content"]
        for message in stored["messages"]
        if message.get("role") == "tool_result" and message.get("toolName") == "ask_user"
    ]
    assert answers
    assert answers[-1] in {"(user cancelled)", "Interrupted by user."}
    assert stored["messages"][-1]["content"] == "Interrupted by user."


def test_approve_escaping_path_returns_400_and_writes_nothing(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/write ../escape.txt::outside"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_finished(app, turn_id)
    rejected = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "yes"},
    )
    assert rejected.status_code == 400
    assert "../escape.txt" in rejected.text
    events = _finish_turn(client, session_id, turn_id)
    assert [item["event"] for item in events][-1] == "done"
    assert not (tmp_path.parent / "escape.txt").exists()
