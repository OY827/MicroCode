import json
import socket
import time
import urllib.request

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.server import turns
from microcode.server.app import create_app
from microcode.session.store import SessionStore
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

    pending_payload = active["pending"]
    assert pending_payload["kind"] == "write"
    assert pending_payload["path"] == "notes.md"
    assert pending_payload["action"] == "added"
    assert "+first draft" in pending_payload["diff"]
    assert pending_payload["reason"]

    cancelled = client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")
    assert cancelled.status_code == 200

    events = _finish_turn(client, session_id, turn_id)
    names = [item["event"] for item in events]
    assert "cancelled" in names
    assert names.index("cancelled") < names.index("done")
    result = events[names.index("tool_result")]["data"]
    assert result["is_error"] is True
    assert events[-1]["data"]["status"] == "Stopped"
    stopped = client.get(f"/api/sessions/{session_id}").json()
    assert stopped["status"] == "Stopped"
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

class _ToolModel:
    def __init__(self, tool_name: str, input_data: dict) -> None:
        self.tool_name = tool_name
        self.input_data = input_data
        self.calls = 0

    def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
        self.calls += 1
        if self.calls == 1:
            return AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "call-1",
                        "toolName": self.tool_name,
                        "input": self.input_data,
                    }
                ],
            )
        return AgentStep(type="assistant", content="done")


def _run_with_decision(client, app, session_id: str, text: str, decision: str = "yes", **extra) -> list[dict]:
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": text})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    payload = {"decision": decision}
    payload.update(extra)
    decided = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json=payload,
    )
    assert decided.status_code == 200
    return _finish_turn(client, session_id, turn_id)


def test_write_approval_event_carries_diff_action_and_reason(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    (tmp_path / "notes.md").write_text("old line\n", encoding="utf-8")
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel(
            "write_file",
            {"path": "notes.md", "content": "new line\n", "reason": "keep greeting accurate"},
        ),
    )
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)

    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "please refresh notes"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    pending = app.state.turns[turn_id].pending
    assert pending["kind"] == "write"
    assert pending["path"] == "notes.md"
    assert pending["action"] == "modified"
    assert pending["reason"] == "keep greeting accurate"
    assert "+new line" in pending["diff"] and "-old line" in pending["diff"]
    assert pending["added"] == 1 and pending["removed"] == 1
    assert pending["changes"][0]["path"] == "notes.md"
    assert pending["changes"][0]["action"] == "modified"
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "old line\n"

    decided = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "no"},
    )
    assert decided.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    approval = next(item["data"] for item in events if item["event"] == "approval_required")
    assert approval["path"] == "notes.md"
    assert approval["summary"].startswith("Write notes.md?")
    assert approval["diff"] == pending["diff"]
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "old line\n"


def test_write_reason_falls_back_to_user_request_excerpt(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel(
            "write_file",
            {"path": "fresh.md", "content": "hello\n"},
        ),
    )
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    request = "add a launch checklist so new users know the first steps"
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": request})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    pending = app.state.turns[turn_id].pending
    assert pending["reason"] == request
    assert pending["action"] == "added"
    assert "+hello" in pending["diff"]
    decision = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "no"},
    )
    assert decision.status_code == 200
    _finish_turn(client, session_id, turn_id)
    assert not (tmp_path / "fresh.md").exists()


def test_edit_request_does_not_write_until_confirmed_and_writes_edited_text(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel(
            "write_file",
            {"path": "notes.md", "content": "model draft\n", "reason": "fix the draft"},
        ),
    )
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "update notes"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    assert not (tmp_path / "notes.md").exists()

    decided = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "edit", "content": "edited in the right pane\n"},
    )
    assert decided.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    approval = next(item["data"] for item in events if item["event"] == "approval_required")
    assert approval["proposed"] == "model draft\n"
    assert approval["diff"]
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "edited in the right pane\n"


def test_batch_write_approval_lists_per_file_diff_and_no_keeps_files(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    (tmp_path / "source.txt").write_text("hello\n", encoding="utf-8")
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel(
            "batch_copy",
            {"source": "source.txt", "destination": "copied.txt"},
        ),
    )
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "copy source to copied"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    _wait_for_pending(app, turn_id)
    pending = app.state.turns[turn_id].pending
    assert pending["kind"] == "write"
    assert "proposed" not in pending
    assert pending["reason"] == "copy source to copied"
    change = pending["changes"][0]
    assert change["path"] == "copied.txt"
    assert change["action"] == "added"
    assert "+hello" in change["diff"]
    assert change["added"] == 1 and change["removed"] == 0

    decided = client.post(
        f"/api/sessions/{session_id}/turns/{turn_id}/decision",
        json={"decision": "no"},
    )
    assert decided.status_code == 200
    events = _finish_turn(client, session_id, turn_id)
    result = next(item["data"] for item in events if item["event"] == "tool_result")
    assert result["is_error"] is True
    assert not (tmp_path / "copied.txt").exists()


def test_yes_mode_whitelist_remembered_allow_and_hook_reject_skip_approval(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)

    # yes mode writes without asking
    session_id = _open_session(client)
    store = SessionStore(tmp_path)
    session = store.load(session_id)
    session.permission_mode = "yes"
    store.save(session)
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel("write_file", {"path": "yes-mode.md", "content": "ok\n"}),
    )
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "write in yes mode"})
    assert started.status_code == 202
    events = _finish_turn(client, session_id, started.json()["turn_id"])
    assert "approval_required" not in [item["event"] for item in events]
    assert (tmp_path / "yes-mode.md").read_text(encoding="utf-8") == "ok\n"

    # whitelisted command runs without asking
    other_session = _open_session(client)
    started = client.post(f"/api/sessions/{other_session}/turns", json={"text": "/cmd echo whitelisted"})
    assert started.status_code == 202
    events = _finish_turn(client, other_session, started.json()["turn_id"])
    assert "approval_required" not in [item["event"] for item in events]
    result = next(item["data"] for item in events if item["event"] == "tool_result")
    assert result["is_error"] is False and "whitelisted" in result["output"]

    # remembered allow skips the second prompt
    remember_session = _open_session(client)
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel("write_file", {"path": "remember.md", "content": "one\n"}),
    )
    first = _run_with_decision(client, app, remember_session, "write once", decision="always")
    assert "approval_required" in [item["event"] for item in first]
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel("write_file", {"path": "remember.md", "content": "two\n"}),
    )
    started = client.post(f"/api/sessions/{remember_session}/turns", json={"text": "write again"})
    assert started.status_code == 202
    second = _finish_turn(client, remember_session, started.json()["turn_id"])
    assert "approval_required" not in [item["event"] for item in second]
    assert (tmp_path / "remember.md").read_text(encoding="utf-8") == "two\n"

    # hook rejection fails before any approval prompt
    hooks_dir = tmp_path / ".microcode"
    hooks_dir.mkdir(exist_ok=True)
    (hooks_dir / "hooks.yaml").write_text(
        "hooks:\n"
        "  - id: no-vendor\n"
        "    event: pre_tool_use\n"
        "    if: 'tool == \"write_file\" && args.path ~= \"vendor/**\"'\n"
        "    reject: true\n"
        "    action:\n"
        "      type: prompt\n"
        "      message: vendor is frozen\n",
        encoding="utf-8",
    )
    hook_app = create_app(str(tmp_path), mock=True)
    hook_client = _live_client(hook_app)
    hook_session = _open_session(hook_client)
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel(
            "write_file",
            {"path": "vendor/new.py", "content": "print(1)\n"},
        ),
    )
    started = hook_client.post(f"/api/sessions/{hook_session}/turns", json={"text": "write vendor"})
    assert started.status_code == 202
    events = _finish_turn(hook_client, hook_session, started.json()["turn_id"])
    assert "approval_required" not in [item["event"] for item in events]
    result = next(item["data"] for item in events if item["event"] == "tool_result")
    assert result["is_error"] is True
    assert "Hook" in result["output"]
    assert not (tmp_path / "vendor" / "new.py").exists()


def test_read_mode_and_deny_rules_never_prompt_web_write(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)
    store = SessionStore(tmp_path)
    session = store.load(session_id)
    session.permission_mode = "read"
    store.save(session)
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel("write_file", {"path": "read-only.md", "content": "no\n"}),
    )
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "try writing in read mode"})
    assert started.status_code == 202
    events = _finish_turn(client, session_id, started.json()["turn_id"])
    assert "approval_required" not in [item["event"] for item in events]
    result = next(item["data"] for item in events if item["event"] == "tool_result")
    assert result["is_error"] is True
    assert "Read-only" in result["output"]
    assert not (tmp_path / "read-only.md").exists()

    (tmp_path / ".microcode").mkdir(exist_ok=True)
    (tmp_path / ".microcode" / "permissions.yaml").write_text(
        "rules:\n  - deny: write_file(denied.md)\n",
        encoding="utf-8",
    )
    deny_app = create_app(str(tmp_path), mock=True)
    deny_client = _live_client(deny_app)
    deny_session = _open_session(deny_client)
    monkeypatch.setattr(
        turns,
        "_model_for",
        lambda *_args, **_kwargs: _ToolModel("write_file", {"path": "denied.md", "content": "no\n"}),
    )
    started = deny_client.post(f"/api/sessions/{deny_session}/turns", json={"text": "write denied file"})
    assert started.status_code == 202
    events = _finish_turn(deny_client, deny_session, started.json()["turn_id"])
    assert "approval_required" not in [item["event"] for item in events]
    result = next(item["data"] for item in events if item["event"] == "tool_result")
    assert result["is_error"] is True
    assert "Permission denied" in result["output"]
    assert not (tmp_path / "denied.md").exists()


def test_session_changes_group_added_modified_deleted_with_diffs(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    from microcode.app.shortcuts import parse_tool_shortcut

    assert parse_tool_shortcut("/delete gone.txt") is not None
    (tmp_path / "keep.txt").write_text("one\ntwo\n", encoding="utf-8")
    (tmp_path / "gone.txt").write_text("bye\n", encoding="utf-8")
    app = create_app(str(tmp_path), mock=True)
    client = _live_client(app)
    session_id = _open_session(client)

    _run_with_decision(client, app, session_id, "/write added.md::fresh", decision="yes")
    _run_with_decision(client, app, session_id, "/write keep.txt::one\nchanged", decision="yes")
    _run_with_decision(client, app, session_id, "/delete gone.txt", decision="yes")

    data = client.get(f"/api/sessions/{session_id}/changes").json()
    assert [item["path"] for item in data["groups"]["added"]] == ["added.md"]
    assert [item["path"] for item in data["groups"]["modified"]] == ["keep.txt"]
    assert [item["path"] for item in data["groups"]["deleted"]] == ["gone.txt"]

    modified = data["groups"]["modified"][0]
    assert modified["action"] == "modified"
    assert modified["added"] == 1 and modified["removed"] == 1
    assert "-two" in modified["diff"] and "+changed" in modified["diff"]

    deleted = data["groups"]["deleted"][0]
    assert deleted["action"] == "deleted"
    assert deleted["added"] == 0 and deleted["removed"] == 1
    assert "-bye" in deleted["diff"]

    added = data["groups"]["added"][0]
    assert added["action"] == "added"
    assert added["added"] == 1 and added["removed"] == 0
    assert "+fresh" in added["diff"]
    assert len(data["files"]) == 3
