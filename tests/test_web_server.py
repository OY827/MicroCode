import json
import os
import socket
import urllib.request

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.server.app import create_app
from microcode.server.main import main, parse_args

SECRET = "sk-phase0-not-a-real-secret"


def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def test_health_reports_service_and_workspace(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    client = TestClient(create_app(str(tmp_path)))
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "microcode-web"
    assert body["pid"] == os.getpid()
    assert body["cwd"] == str(tmp_path.resolve())


def test_readiness_and_health_hide_the_api_key(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    monkeypatch.setenv("MICROCODE_API_KEY", SECRET)
    monkeypatch.setenv("MICROCODE_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("MICROCODE_MODEL", "phase0-model")
    client = TestClient(create_app(str(tmp_path)))
    health = client.get("/api/health")
    readiness = client.get("/api/readiness")
    assert health.status_code == 200
    assert readiness.status_code == 200
    combined = health.text + readiness.text
    assert SECRET not in combined
    payload = readiness.json()
    assert payload["model"] == "phase0-model"
    assert "api_key" not in json.dumps(payload)


def test_web_command_refuses_a_public_bind(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    seen: dict = {}

    def fake_run(app, **kwargs) -> None:
        seen["host"] = kwargs["host"]
        seen["port"] = kwargs["port"]
        seen["mock"] = app.state.mock
        seen["cwd"] = app.state.cwd

    monkeypatch.setattr(uvicorn, "run", fake_run)
    assert parse_args([]).host == "127.0.0.1"
    assert parse_args([]).port == 8765
    assert main(["--host", "0.0.0.0"]) == 2
    assert main(["--host", "localhost", "--port", "8765", "--cwd", str(tmp_path), "--mock"]) == 0
    assert seen == {
        "host": "127.0.0.1",
        "port": 8765,
        "mock": True,
        "cwd": str(tmp_path.resolve()),
    }
