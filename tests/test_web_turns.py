import asyncio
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


def _live_client(app) -> TestClient:
    client = TestClient(app)
    client.__enter__()
    return client


def _client(tmp_path) -> TestClient:
    client = _live_client(create_app(str(tmp_path), mock=True))
    client.timeout = httpx.Timeout(30.0)
    return client


def _open_session(client: TestClient) -> str:
    created = client.post("/api/sessions")
    assert created.status_code == 201
    return created.json()["id"]


def test_web_turn_events_distinguish_user_thinking_text_tools_final_and_error(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    from microcode.types import AgentStep

    class ThinkingThenTool:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            self.calls += 1
            if self.calls == 1:
                if on_thinking_delta is not None:
                    on_thinking_delta("plan the list")
                if on_text_delta is not None:
                    on_text_delta("listing")
                return AgentStep(
                    type="tool_calls",
                    content="listing",
                    calls=[{"id": "1", "toolName": "list_files", "input": {}}],
                    thinking=[{"type": "thinking", "thinking": "plan the list"}],
                )
            if on_text_delta is not None:
                on_text_delta("done")
            return AgentStep(type="assistant", content="done")

    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: ThinkingThenTool())
    client = _client(tmp_path)
    session_id = _open_session(client)
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "list the workspace"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        body = "".join(response.iter_text())
    events = _parse_sse(body)
    names = [item["event"] for item in events]
    assert "user_message" in names
    assert "thinking" in names
    assert "token" in names
    assert "tool_start" in names
    assert "tool_result" in names
    assert "final" in names
    assert "tool_output" not in names or names.index("tool_start") < names.index("tool_result")
    assert names[-1] == "done"
    assert events[-1]["data"].get("stop_reason") == "no_tool_calls"

    class Boom:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            raise RuntimeError("boom")

    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: Boom())
    failed = client.post(f"/api/sessions/{session_id}/turns", json={"text": "again"})
    assert failed.status_code == 202
    failed_id = failed.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{failed_id}/events") as response:
        failed_body = "".join(response.iter_text())
    failed_events = _parse_sse(failed_body)
    failed_names = [item["event"] for item in failed_events]
    assert "error" in failed_names
    assert failed_events[-1]["event"] == "done"
    assert failed_events[-1]["data"].get("stop_reason") == "error"


def test_session_status_lifecycle_idle_waiting_stopped_done_failed(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_network(monkeypatch)
    from microcode.types import AgentStep

    class Answer:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            return AgentStep(type="assistant", content="hello")

    class Boom:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            raise RuntimeError("boom")

    client = _client(tmp_path)
    session_id = _open_session(client)
    assert client.get(f"/api/sessions/{session_id}").json()["status"] == "Idle"

    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": "/write notes.md::hello"},
    )
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    for _ in range(500):
        current = client.get(f"/api/sessions/{session_id}").json()
        if current["status"] == "Waiting":
            break
        time.sleep(0.01)
    waiting = client.get(f"/api/sessions/{session_id}").json()
    assert waiting["status"] == "Waiting"
    assert waiting["latest_step"].startswith("Waiting")
    assert waiting["started_at"]
    assert waiting["active"] is True
    listed = {item["id"]: item for item in client.get("/api/sessions").json()["sessions"]}
    assert listed[session_id]["status"] == "Waiting"
    assert listed[session_id]["duration"]

    cancelled = client.post(f"/api/sessions/{session_id}/turns/{turn_id}/cancel")
    assert cancelled.status_code == 200
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        events = _parse_sse("".join(response.iter_text()))
    done = events[-1]["data"]
    assert events[-1]["event"] == "done"
    assert done["status"] == "Stopped"
    assert done["reason"] == "Stopped by user"
    assert not (tmp_path / "notes.md").exists()
    stopped = client.get(f"/api/sessions/{session_id}").json()
    assert stopped["status"] == "Stopped"
    assert stopped["reason"] == "Stopped by user"
    assert stopped["finished_at"]
    assert stopped["active"] is False

    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: Answer())
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "say hello"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        events = _parse_sse("".join(response.iter_text()))
    assert events[-1]["data"]["status"] == "Done"
    assert events[-1]["data"]["reason"] == "Completed"
    finished = client.get(f"/api/sessions/{session_id}").json()
    assert finished["status"] == "Done"
    assert finished["duration"]
    assert finished["finished_at"]

    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: Boom())
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "fail please"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        events = _parse_sse("".join(response.iter_text()))
    assert events[-1]["data"]["status"] == "Failed"
    assert events[-1]["data"]["reason"] == "Ended with an error"
    failed = client.get(f"/api/sessions/{session_id}").json()
    assert failed["status"] == "Failed"
    assert failed["reason"] == "Ended with an error"


def test_web_loop_detected_turn_ends_failed(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    from microcode.agent.loop_guard import LOOP_DETECTED_MESSAGE
    from microcode.types import AgentStep

    class UnknownLoop:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            self.calls += 1
            return AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": str(self.calls),
                        "toolName": "missing_tool",
                        "input": {"round": self.calls},
                    }
                ],
            )

    model = UnknownLoop()
    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: model)
    client = _client(tmp_path)
    session_id = _open_session(client)

    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "loop please"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        events = _parse_sse("".join(response.iter_text()))

    assert model.calls == 3
    names = [item["event"] for item in events]
    assert "final" in names
    final = next(item for item in events if item["event"] == "final")
    assert final["data"]["text"] == LOOP_DETECTED_MESSAGE
    done = events[-1]["data"]
    assert events[-1]["event"] == "done"
    assert done["status"] == "Failed"
    assert done["stop_reason"] == "loop_detected"
    assert "repeated" in done["reason"].lower() or "abnormal" in done["reason"].lower()
    stored = client.get(f"/api/sessions/{session_id}").json()
    assert stored["status"] == "Failed"
    assert stored["reason"] == done["reason"]


def test_mock_turn_emits_tool_then_done_and_saves_messages(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    captured: dict = {}
    real = turns.arun_user_turn

    async def record(**kwargs):
        result = await real(**kwargs)
        captured["messages"] = result
        return result

    monkeypatch.setattr(turns, "arun_user_turn", record)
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
    from microcode.session.store import SessionStore

    stored = SessionStore(tmp_path).load(session_id)
    assert stored.messages == captured["messages"]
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
    client = _live_client(app)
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
    real = turns.arun_user_turn

    async def blocked(**kwargs):
        entered.set()
        assert await asyncio.to_thread(release.wait, 5)
        return await real(**kwargs)

    monkeypatch.setattr(turns, "arun_user_turn", blocked)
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


def test_plan_only_web_turn_blocks_write_and_keeps_plan(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    from microcode.types import AgentStep

    class WriteThenPlan:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            self.calls += 1
            if self.calls == 1:
                return AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "write_file",
                            "input": {"path": "notes.txt", "content": "changed\n", "reason": "sync notes"},
                        }
                    ],
                )
            return AgentStep(type="assistant", content="I would update notes.txt.")

    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: WriteThenPlan())
    (tmp_path / "notes.txt").write_text("before\n", encoding="utf-8")
    client = _client(tmp_path)
    session_id = _open_session(client)
    opened = client.post(f"/api/sessions/{session_id}/plan", json={"action": "on"})
    assert opened.status_code == 200
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "update notes"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        body = "".join(response.iter_text())
    events = _parse_sse(body)
    results = [item["data"] for item in events if item["event"] == "tool_result"]
    assert results
    assert results[0]["is_error"] is True
    assert "Plan-only is on" in results[0]["output"]
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "before\n"
    saved = client.get(f"/api/sessions/{session_id}").json()
    assert saved["plan_only"] is True
    assert saved["plan"]["items"]
    approved = client.post(f"/api/sessions/{session_id}/plan", json={"action": "approve"})
    assert approved.status_code == 200
    assert approved.json()["plan_only"] is True
    assert approved.json()["plan_decision"] == "approved"
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "before\n"


def test_web_turn_passes_usage_event_through_sse(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    from microcode.types import AgentStep, TokenUsage

    class UsageAnswer:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            return AgentStep(
                type="assistant",
                content="hello",
                usage=TokenUsage(input_tokens=11, output_tokens=4),
            )

    monkeypatch.setattr(turns, "_model_for", lambda *_args, **_kwargs: UsageAnswer())
    client = _client(tmp_path)
    session_id = _open_session(client)
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "say hello"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        events = _parse_sse("".join(response.iter_text()))
    usage_events = [item for item in events if item["event"] == "usage"]
    assert len(usage_events) == 1
    data = usage_events[0]["data"]
    assert data["input_tokens"] == 11
    assert data["output_tokens"] == 4
    assert data["total_input_tokens"] == 11
    assert data["total_output_tokens"] == 4
    assert data["calls"] == 1
    assert data["estimated"] is False
    assert events[-1]["event"] == "done"
