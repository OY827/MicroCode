from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

import microcode.server.app as server_app
from microcode.server.app import create_app

DIST = Path(server_app.__file__).resolve().parent.parent.parent / "web" / "dist"

pytestmark = pytest.mark.skipif(not DIST.is_dir(), reason="web/dist is not built (requires npm run build)")


def test_serves_built_index_from_same_port(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(create_app(str(tmp_path), mock=True))
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "<input" in response.text or 'id="root"' in response.text


def test_serves_built_asset_from_same_port(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(create_app(str(tmp_path), mock=True))
    assets = list((DIST / "assets").glob("index-*.css"))
    assert assets, "no built css asset found"
    response = client.get(f"/assets/{assets[0].name}")
    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]


def test_api_still_works_when_static_mounted(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    client = TestClient(create_app(str(tmp_path), mock=True))
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["service"] == "microcode-web"
