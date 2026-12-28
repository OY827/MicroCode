import logging
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from microcode.agents.runtime import bind_turn, clear_turn
from microcode.context.manager import persist_tool_result
from microcode.session.conversation import Conversation
from microcode.session.store import SessionStore, SESSION_ID_RE
from microcode.session.writer import SessionWriter, database_path, open_connection
from microcode.types import ChatMessage


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def test_session_ids_match_format_and_are_unique(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    ids: set[str] = set()
    for _ in range(20):
        session = store.create(str(tmp_path), [{"role": "user", "content": "hi"}])
        store.save(session)
        assert SESSION_ID_RE.match(session.id)
        ids.add(session.id)
    assert len(ids) == 20
    assert store.tool_results_dir(next(iter(ids))) == (
        tmp_path / ".microcode" / "sessions" / next(iter(ids)) / "tool-results"
    )


def test_writer_schema_wal_and_full_sync(tmp_path: Path) -> None:
    db = database_path(tmp_path)
    conn = open_connection(tmp_path)
    try:
        assert str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal"
        assert int(conn.execute("PRAGMA synchronous").fetchone()[0]) == 2
        assert {"id", "cwd", "created_at", "updated_at", "title", "model_name", "size_bytes", "meta"} <= _columns(
            conn, "sessions"
        )
        assert {
            "id",
            "session_id",
            "type",
            "role",
            "content",
            "tool_calls",
            "tool_results",
            "ts",
            "model",
            "raw",
        } <= _columns(conn, "messages")
    finally:
        conn.close()
    assert db == tmp_path / ".microcode" / "sessions.sqlite"


def test_append_is_visible_from_another_connection_and_updates_stats(tmp_path: Path) -> None:
    writer = SessionWriter(tmp_path, "20260101-120000-abcd", model_name="mock")
    try:
        writer.append({"role": "user", "content": "hello"})
        writer.append_many(
            [
                {"role": "assistant_tool_call", "toolUseId": "1", "toolName": "read_file", "input": {}},
                {
                    "role": "tool_result",
                    "toolUseId": "1",
                    "toolName": "read_file",
                    "content": "contents",
                    "isError": False,
                },
            ]
        )
        conn = sqlite3.connect(tmp_path / ".microcode" / "sessions.sqlite")
        try:
            assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 3
            row = conn.execute(
                "SELECT updated_at, size_bytes, title, model_name FROM sessions WHERE id = ?",
                ("20260101-120000-abcd",),
            ).fetchone()
        finally:
            conn.close()
        assert row[0]
        assert row[1] > 0
        assert row[2] == "hello"
        assert row[3] == "mock"
    finally:
        writer.close()


def test_append_transaction_rolls_back_on_failure(tmp_path: Path, monkeypatch) -> None:
    writer = SessionWriter(tmp_path, "20260101-120000-abcd")
    try:
        writer.append({"role": "user", "content": "committed"})
        monkeypatch.setattr(
            writer, "_refresh_session_stats", lambda: (_ for _ in ()).throw(RuntimeError("boom"))
        )
        with pytest.raises(RuntimeError):
            writer.append({"role": "assistant", "content": "lost"})
        conn = sqlite3.connect(tmp_path / ".microcode" / "sessions.sqlite")
        try:
            rows = conn.execute("SELECT content FROM messages ORDER BY id").fetchall()
        finally:
            conn.close()
        assert [row[0] for row in rows] == ["committed"]
    finally:
        writer.close()


def test_replace_writes_compact_marker_before_messages_and_rolls_back(tmp_path: Path) -> None:
    writer = SessionWriter(tmp_path, "20260101-120000-abcd")
    try:
        writer.append_many(
            [
                {"role": "user", "content": "old one"},
                {"role": "assistant", "content": "old two"},
            ]
        )
        writer.replace(
            [
                {"role": "user", "content": "summary"},
                {"role": "assistant", "content": "ok"},
            ]
        )
        conn = sqlite3.connect(tmp_path / ".microcode" / "sessions.sqlite")
        try:
            rows = conn.execute("SELECT type, role, content FROM messages ORDER BY id").fetchall()
        finally:
            conn.close()
        assert rows[2] == ("compact", "compact", "compacted 2 message(s) into 2")
        assert rows[3] == ("message", "user", "summary")
        assert rows[4] == ("message", "assistant", "ok")

        before = len(rows)
        with pytest.raises(AttributeError):
            writer.replace([{"role": "user", "content": "should roll back"}, None])  # type: ignore[list-item]
        conn = sqlite3.connect(tmp_path / ".microcode" / "sessions.sqlite")
        try:
            after = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            markers = conn.execute("SELECT COUNT(*) FROM messages WHERE type='compact'").fetchone()[0]
        finally:
            conn.close()
        assert after == before
        assert markers == 1
    finally:
        writer.close()


def test_append_many_rolls_back_when_any_message_fails(tmp_path: Path) -> None:
    writer = SessionWriter(tmp_path, "20260101-120000-abcd")
    try:
        with pytest.raises(AttributeError):
            writer.append_many([{"role": "user", "content": "batch"}, None])  # type: ignore[list-item]
        conn = sqlite3.connect(tmp_path / ".microcode" / "sessions.sqlite")
        try:
            count = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        finally:
            conn.close()
        assert count == 0
    finally:
        writer.close()


def test_conversation_callbacks_and_plain_list_behavior() -> None:
    appended: list[ChatMessage] = []
    replaced: list[list[ChatMessage]] = []
    conversation = Conversation(
        [{"role": "system", "content": "sys"}],
        on_append=appended.append,
        on_replace=replaced.append,
    )
    user = conversation.append_user("hello")
    assistant = conversation.append_assistant("world")
    tool = conversation.append_tool_result("1", "read_file", "data")
    assert appended == [user, assistant, tool]
    assert len(conversation) == 4
    conversation.replace_messages([{"role": "user", "content": "new"}])
    assert replaced == [[{"role": "user", "content": "new"}]]
    assert conversation.snapshot() == [{"role": "user", "content": "new"}]

    plain = Conversation([{"role": "user", "content": "a"}])
    plain.append({"role": "assistant", "content": "b"})
    assert list(plain) == [
        {"role": "user", "content": "a"},
        {"role": "assistant", "content": "b"},
    ]
    plain.replace_messages([])
    assert len(plain) == 0


def test_conversation_swallows_callback_failures() -> None:
    def broken(message: ChatMessage) -> None:
        raise RuntimeError("storage down")

    def broken_replace(messages: list[ChatMessage]) -> None:
        raise RuntimeError("replace down")

    conversation = Conversation(on_append=broken, on_replace=broken_replace)
    conversation.append({"role": "user", "content": "still here"})
    conversation.replace_messages([{"role": "assistant", "content": "replaced"}])
    assert conversation.snapshot() == [{"role": "assistant", "content": "replaced"}]


def test_tool_result_spill_is_session_scoped(tmp_path: Path) -> None:
    session_id = "20260101-120000-abcd"
    bind_turn(session_id=session_id)
    try:
        relative = persist_tool_result("tool-1", "big output", str(tmp_path))
    finally:
        clear_turn()
    assert relative == f".microcode/sessions/{session_id}/tool-results/tool-1.txt"
    assert (tmp_path / relative).read_text(encoding="utf-8") == "big output"


def test_store_write_failure_does_not_raise_and_corrupt_db_degrades(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "user", "content": "hi"}])
    # Missing .microcode exists only after save; the database is created automatically.
    store.save(session)
    assert store.db_path.is_file()
    assert store.exists(session.id)

    broken = SessionStore(tmp_path / "broken")
    broken.db_path.parent.mkdir(parents=True)
    broken.db_path.write_text("not a sqlite database", encoding="utf-8")
    assert broken.list_summaries() == []
    bad_session = broken.create(str(tmp_path / "broken"))
    bad_session.messages = [{"role": "user", "content": "hi"}]
    broken.save(bad_session)  # must not raise
    with pytest.raises(ValueError):
        broken.load(bad_session.id)


def test_old_json_sessions_are_ignored_and_left_on_disk(tmp_path: Path) -> None:
    sessions_dir = tmp_path / ".microcode" / "sessions"
    sessions_dir.mkdir(parents=True)
    legacy = sessions_dir / "20250101-000000-dead.json"
    legacy.write_text('{"id": "20250101-000000-dead", "messages": []}', encoding="utf-8")
    store = SessionStore(tmp_path)
    current = store.create(str(tmp_path), [{"role": "user", "content": "current"}])
    store.save(current)
    assert [item.id for item in store.list_sessions()] == [current.id]
    assert legacy.is_file()
    assert not (sessions_dir / f"{current.id}.json").exists()


def test_commit_latency_is_recorded(tmp_path: Path) -> None:
    writer = SessionWriter(tmp_path, "20260101-120000-abcd")
    timings: list[float] = []
    try:
        for index in range(15):
            started = time.perf_counter()
            writer.append({"role": "user", "content": f"message {index}"})
            timings.append((time.perf_counter() - started) * 1000)
    finally:
        writer.close()
    median = sorted(timings)[len(timings) // 2]
    # Record the measured value on the test output; fail only on absurd regressions.
    print(f"median append commit: {median:.3f} ms")
    assert median < 500
