import socket
import urllib.request

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.server.app import create_app


def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def test_tree_lists_one_level_and_skips_tool_dirs(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print(1)\n", encoding="utf-8")
    (tmp_path / "readme.txt").write_text("hi\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "pkg.js").write_text("x", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".microcode").mkdir()
    client = TestClient(create_app(str(tmp_path)))

    listed = client.get("/api/tree")
    assert listed.status_code == 200
    names = [item["name"] for item in listed.json()["entries"]]
    assert names == ["src", "readme.txt"]
    assert listed.json()["entries"][0]["type"] == "dir"
    assert listed.json()["entries"][0]["path"] == "src"

    nested = client.get("/api/tree", params={"path": "src"})
    assert nested.status_code == 200
    assert nested.json()["entries"] == [{"name": "app.py", "path": "src/app.py", "type": "file"}]

    escaped = client.get("/api/tree", params={"path": "../outside"})
    assert escaped.status_code == 400
    assert "escapes workspace" in escaped.json()["error"]

    not_a_dir = client.get("/api/tree", params={"path": "readme.txt"})
    assert not_a_dir.status_code == 400


def test_workspace_file_roundtrip_does_not_need_a_session(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    client = TestClient(create_app(str(tmp_path)))
    (tmp_path / "notes.md").write_text("one\n", encoding="utf-8")

    opened = client.get("/api/file", params={"path": "notes.md"})
    assert opened.status_code == 200
    assert opened.json()["content"] == "one\n"

    saved = client.put("/api/file", json={"path": "notes.md", "content": "one\ntwo\n"})
    assert saved.status_code == 200
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "one\ntwo\n"

    escaped = client.put("/api/file", json={"path": "../escape.txt", "content": "no"})
    assert escaped.status_code == 400
    assert not (tmp_path.parent / "escape.txt").exists()

    (tmp_path / ".env").write_text("SECRET=1\n", encoding="utf-8")
    blocked = client.put("/api/file", json={"path": ".env", "content": "SECRET=2\n"})
    assert blocked.status_code == 400
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "SECRET=1\n"

    missing = client.get("/api/file", params={"path": "missing.txt"})
    assert missing.status_code == 404
