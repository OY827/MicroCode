from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from microcode.types import ChatMessage

LOGGER = logging.getLogger(__name__)
BUSY_TIMEOUT_MS = 5_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    cwd TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    model_name TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    meta TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    type TEXT NOT NULL DEFAULT 'message',
    role TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    tool_calls TEXT,
    tool_results TEXT,
    ts TEXT NOT NULL DEFAULT '',
    model TEXT,
    raw TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
CREATE INDEX IF NOT EXISTS idx_sessions_updated ON sessions(updated_at);
"""


def database_path(workspace: str | Path) -> Path:
    return Path(workspace) / ".microcode" / "sessions.sqlite"


def _coerce_db_path(target: str | Path) -> Path:
    path = Path(target)
    if path.suffix == ".sqlite":
        return path
    return database_path(path)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def raw_json(message: ChatMessage) -> str:
    return json.dumps(message, ensure_ascii=False, separators=(",", ":"), default=str)


def _json_or_none(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        return None


def _extract_content(message: ChatMessage) -> str:
    content = message.get("content")
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    try:
        return json.dumps(content, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(content)


def _extract_tool_calls(message: ChatMessage) -> str | None:
    calls = message.get("tool_calls")
    if calls is not None:
        return _json_or_none(calls)
    if message.get("role") == "assistant_tool_call":
        payload = {
            "id": message.get("toolUseId", ""),
            "toolName": message.get("toolName", ""),
            "input": message.get("input", {}),
        }
        return _json_or_none(payload)
    return None


def _extract_tool_results(message: ChatMessage) -> str | None:
    results = message.get("tool_results")
    if results is not None:
        return _json_or_none(results)
    if message.get("role") == "tool_result":
        payload = {
            "toolUseId": message.get("toolUseId", ""),
            "toolName": message.get("toolName", ""),
            "content": message.get("content", ""),
            "isError": bool(message.get("isError")),
        }
        return _json_or_none(payload)
    return None


def open_connection(db_path: str | Path) -> sqlite3.Connection:
    path = _coerce_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(path),
        timeout=BUSY_TIMEOUT_MS / 1000,
        isolation_level=None,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
    except sqlite3.DatabaseError:
        LOGGER.warning("could not apply SQLite PRAGMAs to %s", path)
    ensure_schema(conn)
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


class SessionWriter:
    """Serialize message appends and compact replacements for one SQLite session."""

    def __init__(
        self,
        target: str | Path,
        session_id: str,
        *,
        model_name: str = "",
        connection: sqlite3.Connection | None = None,
    ) -> None:
        self.db_path = _coerce_db_path(target)
        self.session_id = session_id
        self.model_name = model_name
        self._lock = threading.RLock()
        self._owns_connection = connection is None
        self._conn = connection if connection is not None else open_connection(self.db_path)
        self._ensure_session_row()

    def _ensure_session_row(self) -> None:
        stamp = now_iso()
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO sessions
                        (id, cwd, created_at, updated_at, title, model_name, size_bytes, meta)
                    VALUES (?, '', ?, ?, '', ?, 0, '{}')
                    """,
                    (self.session_id, stamp, stamp, self.model_name),
                )
                self._conn.execute("COMMIT")
            except sqlite3.DatabaseError:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.DatabaseError:
                    pass
                LOGGER.warning("could not initialize session row %s", self.session_id)

    def _active_count(self) -> int:
        marker = self._conn.execute(
            "SELECT COALESCE(MAX(id), 0) FROM messages WHERE session_id = ? AND type = 'compact'",
            (self.session_id,),
        ).fetchone()[0]
        row = self._conn.execute(
            "SELECT COUNT(*) FROM messages WHERE session_id = ? AND id > ? AND type != 'compact'",
            (self.session_id, marker),
        ).fetchone()
        return int(row[0] or 0) if row else 0

    def _refresh_session_stats(self) -> None:
        stamp = now_iso()
        row = self._conn.execute(
            "SELECT COALESCE(SUM(length(CAST(raw AS BLOB))), 0) FROM messages WHERE session_id = ?",
            (self.session_id,),
        ).fetchone()
        size_bytes = int(row[0] or 0) if row else 0
        title_row = self._conn.execute(
            "SELECT content FROM messages WHERE session_id = ? AND type != 'compact' "
            "AND role = 'user' ORDER BY id LIMIT 1",
            (self.session_id,),
        ).fetchone()
        title = ""
        if title_row is not None:
            title = str(title_row[0] or "").strip().replace("\n", " ")[:120]
        self._conn.execute(
            "UPDATE sessions SET updated_at = ?, size_bytes = ?, "
            "title = CASE WHEN title = '' THEN ? ELSE title END, "
            "model_name = CASE WHEN model_name = '' THEN ? ELSE model_name END "
            "WHERE id = ?",
            (stamp, size_bytes, title, self.model_name, self.session_id),
        )

    def _insert_row(
        self,
        conn: sqlite3.Connection,
        message: ChatMessage,
        *,
        row_type: str = "message",
        ts: str | None = None,
        model: str | None = None,
    ) -> None:
        raw = raw_json(message)
        role = str(message.get("role") or ("compact" if row_type == "compact" else ""))
        content = _extract_content(message)
        tool_calls = _extract_tool_calls(message)
        tool_results = _extract_tool_results(message)
        message_model = model or message.get("model") or self.model_name or None
        conn.execute(
            """
            INSERT INTO messages
                (session_id, type, role, content, tool_calls, tool_results, ts, model, raw)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                self.session_id,
                row_type,
                role,
                content,
                tool_calls,
                tool_results,
                ts or now_iso(),
                message_model,
                raw,
            ),
        )

    def append(self, message: ChatMessage) -> None:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                self._insert_row(self._conn, message)
                self._refresh_session_stats()
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def append_many(self, messages: list[ChatMessage]) -> None:
        if not messages:
            return
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                for message in messages:
                    self._insert_row(self._conn, message)
                self._refresh_session_stats()
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def replace(self, messages: list[ChatMessage]) -> None:
        """Append a compact marker then the replacement messages in one transaction."""

        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                before_count = self._active_count()
                marker: ChatMessage = {
                    "role": "compact",
                    "type": "compact",
                    "ts": time.time(),
                    "before_count": before_count,
                    "after_count": len(messages),
                    "content": f"compacted {before_count} message(s) into {len(messages)}",
                }
                self._insert_row(self._conn, marker, row_type="compact")
                for message in messages:
                    self._insert_row(self._conn, message)
                self._refresh_session_stats()
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def close(self) -> None:
        with self._lock:
            if self._owns_connection and self._conn is not None:
                try:
                    self._conn.close()
                except sqlite3.DatabaseError:
                    pass
                self._conn = None  # type: ignore[assignment]

    def __enter__(self) -> SessionWriter:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
