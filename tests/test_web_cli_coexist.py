"""Phase 6: the web UI is additive; CLI flags and session files still work."""

from __future__ import annotations

import json
import socket
import urllib.request

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.app.main import main
from microcode.server.app import create_app
from microcode.session.store import SessionStore


def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def _finish_turn(client: TestClient, session_id: str, turn_id: str) -> None:
    with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())
    assert "event: done" in body


def test_web_session_resumes_in_cli_once(tmp_path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """Acceptance: web mock turn, then `microcode --resume <id> --once` sees that user row."""

    _block_network(monkeypatch)
    monkeypatch.chdir(tmp_path)
    client = TestClient(create_app(str(tmp_path), mock=True))
    client.__enter__()
    created = client.post("/api/sessions")
    assert created.status_code == 201
    session_id = created.json()["id"]

    web_text = "list the workspace from the browser"
    started = client.post(
        f"/api/sessions/{session_id}/turns",
        json={"text": web_text},
    )
    assert started.status_code == 202
    _finish_turn(client, session_id, started.json()["turn_id"])

    stored = SessionStore(tmp_path).load(session_id)
    assert any(
        message.get("role") == "user" and message.get("content") == web_text
        for message in stored.messages
    )

    # Web process is gone; only .microcode/ remains. CLI resumes the same id.
    cli_text = "cli follow-up after the web turn"
    code = main(
        [
            "--cwd",
            str(tmp_path),
            "--resume",
            session_id,
            "--once",
            "--mock",
            "--yes",
            "--no-tui",
            cli_text,
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert f"session: resumed {session_id}" in captured.err

    resumed = SessionStore(tmp_path).load(session_id)
    user_rows = [
        str(message.get("content") or "")
        for message in resumed.messages
        if message.get("role") == "user"
    ]
    assert web_text in user_rows
    assert cli_text in user_rows


def test_cli_once_mock_still_works_without_web(tmp_path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    _block_network(monkeypatch)
    monkeypatch.chdir(tmp_path)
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
    captured = capsys.readouterr()
    assert code == 0
    assert "config: using mock model" in captured.err
    assert "session:" in captured.err
    sessions = SessionStore(tmp_path).list_sessions()
    assert sessions
    assert any(
        message.get("role") == "user" and "list the workspace" in str(message.get("content") or "")
        for message in sessions[0].messages
    )


def test_cli_readiness_exit_code_unchanged(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    _block_network(monkeypatch)
    monkeypatch.setattr("microcode.app.main.load_dotenv", lambda: None)
    monkeypatch.delenv("MICROCODE_API_KEY", raising=False)
    monkeypatch.delenv("MICROCODE_FALLBACK_API_KEY", raising=False)
    code = main(["--readiness"])
    captured = capsys.readouterr()
    assert code in {0, 1, 2}
    assert "API key" in captured.out or "api" in captured.out.lower() or "model" in captured.out.lower()


def test_pytest_does_not_require_built_frontend(tmp_path) -> None:
    """web/dist is optional; static tests skip when it is missing."""

    # This file itself imports FastAPI via importorskip, and never looks at dist.
    assert not (tmp_path / "web" / "dist").exists()
    # The skip marker on test_web_static is the contract for Node-free CI.
    import tests.test_web_static as static_tests

    assert static_tests.DIST.name == "dist"
    marker = getattr(static_tests, "pytestmark", None)
    assert marker is not None
