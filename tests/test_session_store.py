import json
import sqlite3
from pathlib import Path

import pytest

from microcode.session.store import (
    Session,
    SessionStore,
    display_title,
    human_size,
    relative_time,
    sanitize_trailing_tool_calls,
)
from microcode.session.switch import format_session_candidates


def test_session_meta_roundtrip_and_list_fields(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(
        str(tmp_path),
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "first user message"},
            {"role": "assistant", "content": "done"},
        ],
    )
    session.model_name = "mock-model"
    session.permission_mode = "yes"
    session.plan_only = True
    session.plan_decision = "approved"
    session.plan = {"summary": "s", "items": []}
    session.checkpoint = [{"path": "a.py", "content": "x"}]
    session.checkpoints = [{"id": "g1", "entries": []}]
    session.undone = [{"id": "u1"}]
    session.usage = {"tokens": 10}
    session.activated_skills = {"demo": "body"}
    session.once_hooks = ["boot"]
    session.last_status = "done"
    session.last_reason = "stop"
    store.save(session)

    loaded = store.load(session.id)
    assert loaded.model_name == "mock-model"
    assert loaded.permission_mode == "yes"
    assert loaded.plan_only is True
    assert loaded.plan_decision == "approved"
    assert loaded.plan == {"summary": "s", "items": []}
    assert loaded.checkpoint == [{"path": "a.py", "content": "x"}]
    assert loaded.checkpoints == [{"id": "g1", "entries": []}]
    assert loaded.undone == [{"id": "u1"}]
    assert loaded.usage == {"tokens": 10}
    assert loaded.activated_skills == {"demo": "body"}
    assert loaded.once_hooks == ["boot"]
    assert loaded.last_status == "done"
    assert loaded.last_reason == "stop"

    summaries = store.list_summaries()
    assert len(summaries) == 1
    summary = summaries[0]
    assert summary.id == session.id
    assert summary.title == "first user message"
    assert summary.model_name == "mock-model"
    assert summary.message_count == 3
    assert summary.size_bytes > 0


def test_save_strips_transient_system_prompt_without_compact_marker(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path))
    store.save(session)
    store.append_message(session.id, {"role": "user", "content": "hi"})
    store.append_message(session.id, {"role": "assistant", "content": "ok"})
    session.messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "ok"},
    ]
    store.save(session)

    loaded = store.load(session.id)
    assert loaded.messages == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "ok"},
    ]
    conn = sqlite3.connect(store.db_path)
    try:
        rows = conn.execute(
            "SELECT type, role FROM messages WHERE session_id = ? ORDER BY id", (session.id,)
        ).fetchall()
    finally:
        conn.close()
    types = [row[0] for row in rows]
    roles = [row[1] for row in rows]
    assert "compact" not in types
    assert roles.count("user") == 1
    assert "system" not in roles


def test_save_updates_system_and_appends_without_compact_marker(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(
        str(tmp_path),
        [
            {"role": "system", "content": "sys one"},
            {"role": "user", "content": "hi"},
        ],
    )
    store.save(session)
    session.messages = [
        {"role": "system", "content": "sys two"},
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "ok"},
    ]
    store.save(session)
    assert store.load(session.id).messages == session.messages

    session.messages.append({"role": "user", "content": "again"})
    session.messages[0] = {"role": "system", "content": "sys three"}
    store.save(session)
    assert store.load(session.id).messages == session.messages

    conn = sqlite3.connect(store.db_path)
    try:
        rows = conn.execute(
            "SELECT type, role FROM messages WHERE session_id = ? ORDER BY id", (session.id,)
        ).fetchall()
    finally:
        conn.close()
    assert "compact" not in [row[0] for row in rows]
    assert [row[1] for row in rows] == ["system", "user", "assistant", "user"]


def test_list_sorted_by_updated_at_and_filters_legacy_rows(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    first = store.create(str(tmp_path), [{"role": "user", "content": "one"}])
    store.save(first)
    second = store.create(str(tmp_path), [{"role": "user", "content": "two"}])
    store.save(second)

    conn = sqlite3.connect(store.db_path)
    try:
        conn.execute(
            "UPDATE sessions SET updated_at = ? WHERE id = ?",
            ("2026-01-01T00:00:03Z", first.id),
        )
        conn.execute(
            "UPDATE sessions SET updated_at = ? WHERE id = ?",
            ("2026-01-01T00:00:02Z", second.id),
        )
        conn.execute(
            "INSERT INTO sessions (id, cwd, created_at, updated_at, title, model_name, size_bytes, meta)"
            " VALUES (?, '', '', '', '', '', 0, '{}')",
            ("legacy-session",),
        )
        conn.execute(
            "INSERT INTO sessions (id, cwd, created_at, updated_at, title, model_name, size_bytes, meta)"
            " VALUES (?, '', '', '', '', '', 'not-a-number', '{}')",
            ("20260101-000000-bad0",),
        )
        conn.commit()
    finally:
        conn.close()

    ordered = [item.id for item in store.list_sessions()]
    assert ordered == [first.id, second.id]
    assert "legacy-session" not in ordered
    with pytest.raises(FileNotFoundError):
        store.load("legacy-session")


def test_load_skips_bad_raw_rows_and_truncates_orphan_tool_tail(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "user", "content": "hello"}])
    store.save(session)
    conn = sqlite3.connect(store.db_path)
    try:
        conn.execute(
            "INSERT INTO messages (session_id, type, role, content, ts, raw)"
            " VALUES (?, 'message', 'user', 'bad', '', 'not json')",
            (session.id,),
        )
        conn.execute(
            "INSERT INTO messages (session_id, type, role, content, ts, raw)"
            " VALUES (?, 'message', '', 'missing role', '', '{}')",
            (session.id,),
        )
        assistant = json.dumps({"role": "assistant", "content": "ok"})
        call = json.dumps(
            {
                "role": "assistant_tool_call",
                "toolUseId": "orphan",
                "toolName": "read_file",
                "input": {},
            }
        )
        conn.execute(
            "INSERT INTO messages (session_id, type, role, content, ts, raw)"
            " VALUES (?, 'message', 'assistant', 'ok', '', ?)",
            (session.id, assistant),
        )
        conn.execute(
            "INSERT INTO messages (session_id, type, role, content, ts, raw)"
            " VALUES (?, 'message', 'assistant_tool_call', '', '', ?)",
            (session.id, call),
        )
        conn.commit()
    finally:
        conn.close()

    loaded = store.load(session.id)
    assert loaded.messages == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "ok"},
    ]
    assert sanitize_trailing_tool_calls(
        [
            {"role": "user", "content": "q"},
            {"role": "tool_result", "toolUseId": "missing", "content": "x"},
        ]
    ) == [{"role": "user", "content": "q"}]
    assert sanitize_trailing_tool_calls(
        [
            {"role": "assistant_tool_call", "toolUseId": "1", "toolName": "read_file"},
            {"role": "tool_result", "toolUseId": "1", "toolName": "read_file", "content": "x"},
        ]
    ) == [
        {"role": "assistant_tool_call", "toolUseId": "1", "toolName": "read_file"},
        {"role": "tool_result", "toolUseId": "1", "toolName": "read_file", "content": "x"},
    ]


def test_load_reads_only_after_last_compact_marker(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "user", "content": "before"}])
    store.save(session)
    store.replace_messages(
        session,
        [
            {"role": "user", "content": "after compact"},
            {"role": "assistant", "content": "reply"},
        ],
    )
    loaded = store.load(session.id)
    assert [message["content"] for message in loaded.messages] == ["after compact", "reply"]
    summaries = store.list_summaries()
    assert summaries[0].message_count == 2


def test_delete_removes_rows_and_session_directory(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "user", "content": "hello"}])
    store.save(session)
    tool_dir = store.tool_results_dir(session.id)
    tool_dir.mkdir(parents=True)
    (tool_dir / "a.txt").write_text("spill", encoding="utf-8")
    assert store.delete(session.id) is True
    assert not store.exists(session.id)
    assert not tool_dir.parent.exists()
    conn = sqlite3.connect(store.db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM messages WHERE session_id = ?", (session.id,)).fetchone()[0] == 0
    finally:
        conn.close()
    assert store.delete(session.id) is False
    assert store.delete("../escape") is False


def test_legacy_json_only_workspace_loads_nothing(tmp_path: Path) -> None:
    legacy_dir = tmp_path / ".microcode" / "sessions"
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "20260101-000000-abcd.json").write_text(
        json.dumps({"id": "20260101-000000-abcd", "messages": [{"role": "user", "content": "old"}]}),
        encoding="utf-8",
    )
    store = SessionStore(tmp_path)
    assert store.list_sessions() == []
    assert store.latest_id() is None
    with pytest.raises(FileNotFoundError):
        store.load()


def test_summary_formatting_helpers() -> None:
    assert display_title("x" * 60) == "x" * 47 + "..."
    assert human_size(0) == "0 B"
    assert human_size(2048) == "2.0 KB"
    assert relative_time("not a date") == "not a date"
    session = Session(
        id="20260101-120000-abcd",
        cwd=".",
        created_at="2026-01-01T12:00:00Z",
        updated_at="2026-01-01T12:00:00Z",
        messages=[{"role": "user", "content": "hello"}],
    )
    listing = format_session_candidates([session])
    assert session.id in listing
