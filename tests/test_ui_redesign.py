import json
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from microcode.server.app import create_app

ROOT = Path(__file__).resolve().parents[1]
APP_JSX = ROOT / "web" / "src" / "App.jsx"
APP_CSS = ROOT / "web" / "src" / "App.css"
INDEX_CSS = ROOT / "web" / "src" / "index.css"
PACKAGE_JSON = ROOT / "web" / "package.json"


def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args, **_kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def test_web_layout_uses_new_pane_classes() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    css = APP_CSS.read_text(encoding="utf-8")
    assert 'className="nav-pane"' in layout
    assert 'className="chat-pane"' in layout
    assert 'className="result-pane"' in layout
    assert "tree-pane" not in layout
    assert "editor-pane" not in layout
    assert "tree-pane" not in css
    assert "editor-pane" not in css
    assert "nav-pane" in css
    assert "result-pane" in css


def test_session_list_renders_short_titles() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    assert "{s.title || s.id}" in layout
    assert "workspace-label" in layout


def test_file_editor_lives_in_result_pane_and_keeps_unsaved_confirm() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    result_at = layout.index('className="result-pane"')
    editor_at = layout.index("file-editor-head")
    chat_at = layout.index('className="chat-pane"')
    assert chat_at < result_at < editor_at
    assert "Discard unsaved changes" in layout
    assert "saveWorkspaceFile" in layout
    assert "Background" in layout
    assert "pending?.kind === 'ask'" in layout
    assert "Plan only:" in layout


def test_pane_resize_persistence_and_narrow_switch() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    css = APP_CSS.read_text(encoding="utf-8")
    index_css = INDEX_CSS.read_text(encoding="utf-8")
    assert "microcode.paneWidths" in layout
    assert "localStorage" in layout
    assert "DEFAULT_NAV_WIDTH = 280" in layout
    assert "DEFAULT_RESULT_WIDTH = 360" in layout
    assert "MIN_NAV_WIDTH = 200" in layout
    assert "MIN_RESULT_WIDTH = 240" in layout
    assert "MIN_CHAT_WIDTH = 320" in layout
    assert "NARROW_BREAKPOINT = 900" in layout
    assert "onDoubleClick={resetWidths}" in layout
    assert "mobile-switch" in layout
    assert "max-width: 900px" in css
    assert "1126px" not in index_css
    root_block = index_css.split("#root", 1)[1].split("}", 1)[0]
    assert "width: 100%" in root_block


def test_cartoon_shell_keeps_monospace_and_no_new_frontend_deps() -> None:
    css = APP_CSS.read_text(encoding="utf-8")
    package = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))
    assert "border-radius: 22px" in css
    assert "--bg: #fff6e8" in css
    assert "ui-monospace" in css
    assert set(package["dependencies"]) == {"react", "react-dom"}


def test_tool_cards_stream_and_unified_status_words_in_source() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    css = APP_CSS.read_text(encoding="utf-8")
    for token in (
        "tool-card",
        "tool-name",
        "tool-status",
        "tool-params",
        "tool-output",
        "tool-duration",
        "session-status",
        "session-duration",
        "session-hover-card",
        "full_title",
        "latest_step",
        "finished_at",
        "formatDuration",
        "Running",
        "Done",
        "Failed",
        "Stopped",
        "Waiting",
        "Idle",
        "Working",
    ):
        assert token in layout
    assert "Exploring" not in layout
    assert "'Editing'" not in layout
    assert ">cancelled<" not in layout
    assert ".tool-card" in css
    assert ".session-hover-card" in css
    assert ".end-line" in css


def test_diff_first_approval_and_grouped_changes_in_source() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    css = APP_CSS.read_text(encoding="utf-8")
    assert "APPROVAL_DELAY_MS = 200" in layout
    assert "setTimeout(() => setApprovalReady(true), APPROVAL_DELAY_MS)" in layout
    assert "disabled={!approvalReady}" in layout
    assert "approval-review" in layout
    assert "approval-diff" in layout
    assert "approval-reason" in layout
    assert "approval-edit-area" in layout
    assert "Review changes" in layout
    assert "Review command" in layout
    assert "Confirm write" in layout
    assert "t('Back')" in layout
    assert "className=\"proposed\"" not in layout
    edit_at = layout.index("t('Edit')")
    assert "pending.proposed !== undefined" in layout[max(0, edit_at - 220):edit_at]
    for token in (
        "CHANGE_GROUP_ORDER",
        "Added",
        "Modified",
        "Deleted",
        "diff-groups",
        "diff-group-title",
        "diff-detail",
        "toggleFileDiff",
        "expandedDiffs",
        "Show diff",
    ):
        assert token in layout
    assert ".approval-review" in css
    assert ".approval-diff" in css
    assert ".decision-panel button:disabled" in css
    assert ".diff-detail" in css
    assert ".action-badge" in css


def test_permission_mode_controls_and_always_scope_in_web_source() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    css = APP_CSS.read_text(encoding="utf-8")
    assert "Permission mode:" in layout
    assert "Auto-approve" in layout
    assert "Read-only" in layout
    assert "api.postMode" in layout
    assert "/mode`" in layout
    assert "approval-scope" in layout
    assert "this exact" in layout
    assert "permissions.local.yaml" in layout
    assert ".approval-scope" in css


def test_chinese_ui_keeps_proper_nouns_and_marks_them_untranslatable() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    css = APP_CSS.read_text(encoding="utf-8")
    for token in (
        "LANG_STORAGE_KEY",
        "preferredLang",
        "applyDocumentLang",
        "document.documentElement.lang",
        "translate=\"no\"",
        "ZH_TEXT",
        "toggleLang",
        "MicroCode",
        "Worktree",
        "permissions.local.yaml",
    ):
        assert token in layout, token
    assert "MicroCode" not in layout.split("const ZH_TEXT = {", 1)[1].split("}\n", 1)[0]
    assert "'MicroCode'" not in layout.split("const ZH_TEXT = {", 1)[1].split("function preferredLang", 1)[0]
    assert "microcode.lang" in html
    assert "lang === 'zh' ? 'zh-CN' : 'en'" in html
    assert "translate=\"no\"" in html
    assert ".lang-toggle" in css
    assert ".workspace-row" in css


def test_team_and_task_notifications_are_not_rendered_as_user_messages() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    css = APP_CSS.read_text(encoding="utf-8")
    for token in (
        "NOTIFICATION_SEGMENT",
        "splitUserSegments",
        "parseNotificationFields",
        "NotificationCard",
        "Team notification",
        "Task notification",
        "notice-card",
        "notice-sender",
        "notice-summary",
        "notice-body",
        "team-notification",
        "task-notification",
        "COORDINATOR MODE",
    ):
        assert token in layout, token
    body = layout[layout.index("function MessageBody") : layout.index("function teammateMessageText")]
    assert "splitUserSegments(msg.content)" in body
    assert "NotificationCard" in body
    assert "roleLabel(msg.role)" in body
    assert ".msg.notice .notice-card" in css
    assert ".notice-body" in css
    assert ".msg.system-note" in css


def test_main_repo_file_roundtrip_still_binds_workspace(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    (tmp_path / "notes.md").write_text("one\n", encoding="utf-8")
    client = TestClient(create_app(str(tmp_path)))

    tree = client.get("/api/tree")
    assert tree.status_code == 200
    assert any(item["name"] == "notes.md" for item in tree.json()["entries"])

    opened = client.get("/api/file", params={"path": "notes.md"})
    assert opened.status_code == 200
    assert opened.json()["content"] == "one\n"

    saved = client.put("/api/file", json={"path": "notes.md", "content": "two\n"})
    assert saved.status_code == 200
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == "two\n"

    escaped = client.put("/api/file", json={"path": "../escape.txt", "content": "no"})
    assert escaped.status_code == 400
    assert not (tmp_path.parent / "escape.txt").exists()


def _git(cwd: Path, *args: str) -> None:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def _init_repo(tmp_path: Path) -> None:
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "microcode@example.com")
    _git(tmp_path, "config", "user.name", "MicroCode")
    (tmp_path / "server.py").write_text("print('main')\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(".microcode/\n", encoding="utf-8")
    _git(tmp_path, "add", "server.py", ".gitignore")
    _git(tmp_path, "commit", "-m", "init")


def _open_session(client: TestClient) -> str:
    created = client.post("/api/sessions")
    assert created.status_code == 201
    return created.json()["id"]


def _run_text(client: TestClient, session_id: str, text: str) -> None:
    started = client.post(f"/api/sessions/{session_id}/turns", json={"text": text})
    assert started.status_code == 202
    with client.stream(
        "GET", f"/api/sessions/{session_id}/turns/{started.json()['turn_id']}/events"
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())
    assert "event: done" in body


def _reset_lineage() -> None:
    from microcode.agents.tasks import reset_task_managers
    from microcode.teams.manager import reset_team_managers
    from microcode.worktree.manager import reset_managers

    reset_team_managers()
    reset_managers()
    reset_task_managers()


def test_agent_lineage_and_read_only_views_in_source() -> None:
    layout = APP_JSX.read_text(encoding="utf-8")
    css = APP_CSS.read_text(encoding="utf-8")
    for token in (
        "agent-tree",
        "subagent-node",
        "teammate-node",
        "Current session agents",
        "Sub-agents",
        "sub-agent ·",
        "teammate ·",
        "Back to Lead",
        "Read-only transcript",
        "teammate-transcript",
        "teammate-worktree",
        "worktree-diff",
        "worktree-file-content",
        "readonly-badge",
        "Unmerged changes",
        "agent-result",
        "Sub-agent result",
        "Summary",
        "Result",
        "Read-only teammate view",
        "aria-readonly=\"true\"",
    ):
        assert token in layout, token
    assert "agents.subagents.length > 0" in layout
    assert "{agents.team && (" in layout
    assert "selection?.kind === 'teammate'" in layout
    selection_block = layout[layout.index("const selectSubagent") : layout.index("const decide")]
    assert "cancel" not in selection_block.lower()
    assert "openSession" not in selection_block
    assert "saveWorktree" not in layout
    assert "readOnly" in layout
    assert "disabled" in layout
    for token in (
        ".agent-tree",
        ".subagent-node",
        ".teammate-node",
        ".teammate-transcript",
        ".teammate-worktree",
        ".worktree-file-content",
        ".agent-result",
    ):
        assert token in css, token


def test_web_subagents_are_listed_for_their_session_only(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _reset_lineage()
    try:
        client = TestClient(create_app(str(tmp_path), mock=True))
        with client:
            session_id = _open_session(client)
            empty = client.get(f"/api/sessions/{session_id}/agents")
            assert empty.status_code == 200
            assert empty.json() == {"subagents": [], "team": None}

            _run_text(client, session_id, "discover-agent explore look")
            listed = client.get(f"/api/sessions/{session_id}/agents").json()
            assert listed["team"] is None
            assert len(listed["subagents"]) == 1
            agent = listed["subagents"][0]
            assert agent["agent_type"] == "explore"
            assert agent["status"] in {"Working", "Done", "Failed", "Stopped"}
            assert agent["summary"]
            detail = client.get(f"/api/sessions/{session_id}/agents/{agent['id']}")
            assert detail.status_code == 200
            assert detail.json()["id"] == agent["id"]
            assert detail.json()["result"]

            other_id = _open_session(client)
            other = client.get(f"/api/sessions/{other_id}/agents").json()
            assert other["subagents"] == []
            missing = client.get(f"/api/sessions/{session_id}/agents/missing")
            assert missing.status_code == 404
    finally:
        _reset_lineage()


def test_web_team_worktree_is_read_only_and_sandboxed(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_network(monkeypatch)
    _init_repo(tmp_path)
    _reset_lineage()
    try:
        client = TestClient(create_app(str(tmp_path), mock=True))
        with client:
            session_id = _open_session(client)
            _run_text(client, session_id, "discover-team crew alice")

            deadline = time.time() + 8
            team = None
            while time.time() < deadline:
                team = client.get(f"/api/sessions/{session_id}/agents").json()["team"]
                if team and team["members"] and team["members"][0]["status"] == "Idle":
                    break
                time.sleep(0.05)
            assert team is not None
            assert team["name"] == "crew"
            member = team["members"][0]
            assert member["name"] == "alice"
            agent_id = member["agent_id"]
            worktree_path = Path(member["worktree_path"])
            assert worktree_path.is_dir()
            assert member["worktree"]["branch"].startswith("worktree-")
            assert member["worktree"]["path"] == str(worktree_path.resolve())

            (worktree_path / "server.py").write_text("print('alice')\n", encoding="utf-8")
            refreshed = client.get(f"/api/sessions/{session_id}/agents").json()["team"]["members"][0]
            assert refreshed["worktree"]["dirty"] is True

            transcript = client.get(
                f"/api/sessions/{session_id}/teams/{agent_id}/transcript"
            )
            assert transcript.status_code == 200
            assert transcript.json()["name"] == "alice"
            assert isinstance(transcript.json()["messages"], list)
            assert transcript.json()["messages"]

            files = client.get(
                f"/api/sessions/{session_id}/teams/{agent_id}/worktree/files"
            )
            assert files.status_code == 200
            assert "server.py" in [entry["name"] for entry in files.json()["entries"]]

            opened = client.get(
                f"/api/sessions/{session_id}/teams/{agent_id}/worktree/file",
                params={"path": "server.py"},
            )
            assert opened.status_code == 200
            assert opened.json()["content"] == "print('alice')\n"
            assert opened.json()["read_only"] is True

            diff = client.get(
                f"/api/sessions/{session_id}/teams/{agent_id}/worktree/diff"
            )
            assert diff.status_code == 200
            assert "alice" in diff.json()["diff"]
            assert diff.json()["worktree"]["dirty"] is True
            assert any(item["path"] == "server.py" for item in diff.json()["changes"])

            for bad_path in ("../server.py", "/etc/passwd", "..\\server.py"):
                escaped_file = client.get(
                    f"/api/sessions/{session_id}/teams/{agent_id}/worktree/file",
                    params={"path": bad_path},
                )
                assert escaped_file.status_code == 400
                escaped_list = client.get(
                    f"/api/sessions/{session_id}/teams/{agent_id}/worktree/files",
                    params={"path": bad_path},
                )
                assert escaped_list.status_code == 400
            unknown = client.get(
                f"/api/sessions/{session_id}/teams/../../transcript"
            )
            assert unknown.status_code == 404
            unknown_member = client.get(
                f"/api/sessions/{session_id}/teams/not-alice/transcript"
            )
            assert unknown_member.status_code == 404

            tree = client.get("/api/tree")
            assert tree.status_code == 200
            names = [entry["name"] for entry in tree.json()["entries"]]
            assert "server.py" in names
            assert ".microcode" not in names

            relative = worktree_path.resolve().relative_to(tmp_path.resolve()).as_posix()
            for endpoint in ("/api/file", f"/api/sessions/{session_id}/file"):
                blocked = client.put(endpoint, json={"path": f"{relative}/server.py", "content": "hacked\n"})
                assert blocked.status_code == 400
                assert "worktree" in blocked.json()["error"].lower()
            assert (worktree_path / "server.py").read_text(encoding="utf-8") == "print('alice')\n"
            assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"

            main_saved = client.put(
                f"/api/sessions/{session_id}/file",
                json={"path": "server.py", "content": "print('main2')\n"},
            )
            assert main_saved.status_code == 200
            assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main2')\n"

            from microcode.teams.manager import reset_team_managers

            reset_team_managers()
            after_restart = client.get(f"/api/sessions/{session_id}/agents").json()
            assert after_restart["team"] is None
            assert (tmp_path / ".microcode" / "teams" / "crew").is_dir()
    finally:
        _reset_lineage()


def test_cli_mock_team_call_keeps_same_semantics(tmp_path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    from microcode.app.main import main
    from microcode.teams.manager import reset_team_managers
    from microcode.worktree.manager import reset_managers

    _block_network(monkeypatch)
    _init_repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    reset_team_managers()
    reset_managers()
    try:
        code = main(
            [
                "--cwd",
                str(tmp_path),
                "--once",
                "--mock",
                "--yes",
                "--no-tui",
                "discover-team crew alice",
            ]
        )
        captured = capsys.readouterr()
        assert code == 0, captured.err
        config = json.loads(
            (tmp_path / ".microcode" / "teams" / "crew" / "config.json").read_text(encoding="utf-8")
        )
        assert config["name"] == "crew"
        assert any(member["name"] == "alice" for member in config["members"])
        assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    finally:
        reset_team_managers()
        reset_managers()
