from __future__ import annotations

import json
import logging
import re
import secrets
import shutil
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from microcode.agent.compact import context_chars
from microcode.session.writer import (
    SessionWriter,
    database_path,
    ensure_schema,
    now_iso,
    open_connection,
    raw_json,
)
from microcode.types import ChatMessage

LOGGER = logging.getLogger(__name__)

REPLAY_ITEM_LIMIT = 40
REPLAY_CLIP = 400
REPLAY_TOOL_CLIP = 200
LATEST_NAME = "latest"
SESSION_ID_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}$")
SESSION_ID_PREFIX_RE = re.compile(r"^\d{8}-\d{6}$")
TITLE_STORED_LIMIT = 120
TITLE_DISPLAY_LIMIT = 50


def _now() -> str:
    return now_iso()


def _new_id() -> str:
    """Local-time prefix. Kept separate so tests can pin the clock."""

    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _new_session_id() -> str:
    return f"{_new_id()}-{secrets.token_hex(2)}"


def _local_time_from_id(session_id: str) -> datetime | None:
    if not SESSION_ID_RE.match(session_id):
        return None
    try:
        return datetime.strptime(session_id[:15], "%Y%m%d-%H%M%S")
    except ValueError:
        return None


def _first_user_title(messages: list[ChatMessage]) -> str:
    for message in messages:
        if message.get("role") != "user":
            continue
        text = str(message.get("content") or "").strip().replace("\n", " ")
        if text:
            return text[:TITLE_STORED_LIMIT]
    return ""


def parse_timestamp(value: str) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass
class Session:
    id: str
    cwd: str
    created_at: str
    updated_at: str
    messages: list[ChatMessage] = field(default_factory=list)
    checkpoint: list[dict] = field(default_factory=list)
    checkpoints: list[dict] = field(default_factory=list)
    undone: list[dict] = field(default_factory=list)
    model_name: str = ""
    usage: dict = field(default_factory=dict)
    permission_mode: str = "ask"
    permission_rules: list[str] = field(default_factory=list)
    plan_only: bool = False
    plan_decision: str = ""
    plan: dict = field(default_factory=dict)
    activated_skills: dict[str, str] = field(default_factory=dict)
    once_hooks: list[str] = field(default_factory=list)
    last_status: str = ""
    last_step: str = ""
    last_started_at: str = ""
    last_finished_at: str = ""
    last_duration_ms: int = 0
    last_reason: str = ""
    last_message_at: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "cwd": self.cwd,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "messages": list(self.messages),
            "checkpoint": list(self.checkpoint),
            "checkpoints": list(self.checkpoints),
            "undone": list(self.undone),
            "model_name": self.model_name,
            "usage": dict(self.usage),
            "permission_mode": self.permission_mode,
            "permission_rules": list(self.permission_rules),
            "plan_only": self.plan_only,
            "plan_decision": self.plan_decision,
            "plan": dict(self.plan),
            "activated_skills": dict(self.activated_skills),
            "once_hooks": list(self.once_hooks),
            "last_status": self.last_status,
            "last_step": self.last_step,
            "last_started_at": self.last_started_at,
            "last_finished_at": self.last_finished_at,
            "last_duration_ms": self.last_duration_ms,
            "last_reason": self.last_reason,
            "last_message_at": self.last_message_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Session:
        from microcode.session.permissions import normalize_permission_mode

        raw_checkpoint = data.get("checkpoint") or []
        raw_checkpoints = data.get("checkpoints") or []
        raw_undone = data.get("undone") or []
        raw_usage = data.get("usage") or {}
        raw_skills = data.get("activated_skills") or {}
        raw_once = data.get("once_hooks") or []
        activated_skills = {}
        if isinstance(raw_skills, dict):
            activated_skills = {
                str(name): str(content or "")
                for name, content in raw_skills.items()
                if str(name).strip()
            }
        return cls(
            id=str(data["id"]),
            cwd=str(data.get("cwd", "")),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
            messages=list(data.get("messages") or []),
            checkpoint=list(raw_checkpoint) if isinstance(raw_checkpoint, list) else [],
            checkpoints=list(raw_checkpoints) if isinstance(raw_checkpoints, list) else [],
            undone=list(raw_undone) if isinstance(raw_undone, list) else [],
            model_name=str(data.get("model_name") or ""),
            usage=dict(raw_usage) if isinstance(raw_usage, dict) else {},
            permission_mode=normalize_permission_mode(data.get("permission_mode")),
            permission_rules=[
                str(item) for item in (data.get("permission_rules") or []) if str(item).strip()
            ],
            plan_only=bool(data.get("plan_only")),
            plan_decision=str(data.get("plan_decision") or ""),
            plan=dict(data.get("plan") or {}) if isinstance(data.get("plan"), dict) else {},
            activated_skills=activated_skills,
            once_hooks=[str(item) for item in raw_once if str(item).strip()]
            if isinstance(raw_once, list)
            else [],
            last_status=str(data.get("last_status") or ""),
            last_step=str(data.get("last_step") or ""),
            last_started_at=str(data.get("last_started_at") or ""),
            last_finished_at=str(data.get("last_finished_at") or ""),
            last_duration_ms=int(data.get("last_duration_ms") or 0),
            last_reason=str(data.get("last_reason") or ""),
            last_message_at=str(data.get("last_message_at") or ""),
        )


@dataclass
class SessionSummary:
    id: str
    cwd: str
    created_at: str
    updated_at: str
    title: str
    model_name: str
    size_bytes: int
    message_count: int = 0

    @property
    def display_title(self) -> str:
        return display_title(self.title or self.id)

    @property
    def model_label(self) -> str:
        return self.model_name or "default"

    @property
    def size_label(self) -> str:
        return human_size(self.size_bytes)

    def matches(self, query: str) -> bool:
        needle = str(query or "").strip().lower()
        if not needle:
            return True
        return (
            needle in (self.title or "").lower()
            or needle in self.id.lower()
            or needle in (self.model_name or "").lower()
            or needle in self.model_label.lower()
        )


def display_title(title: str, limit: int = TITLE_DISPLAY_LIMIT) -> str:
    text = str(title or "").strip().replace("\n", " ")
    if len(text) <= limit:
        return text
    if limit <= 3:
        return text[:limit]
    return text[: limit - 3].rstrip() + "..."


def human_size(size: int) -> str:
    value = max(0, int(size or 0))
    if value < 1024:
        return f"{value} B"
    if value < 1024 * 1024:
        return f"{value / 1024:.1f} KB"
    if value < 1024 * 1024 * 1024:
        return f"{value / (1024 * 1024):.1f} MB"
    return f"{value / (1024 * 1024 * 1024):.1f} GB"


def relative_time(value: str, *, now: datetime | None = None) -> str:
    stamp = parse_timestamp(value)
    if stamp is None:
        return str(value or "")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    seconds = max(0, int((current - stamp).total_seconds()))
    if seconds < 60:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        unit = "minute" if minutes == 1 else "minutes"
        return f"{minutes} {unit} ago"
    hours = minutes // 60
    if hours < 24:
        unit = "hour" if hours == 1 else "hours"
        return f"{hours} {unit} ago"
    days = hours // 24
    unit = "day" if days == 1 else "days"
    return f"{days} {unit} ago"


def sanitize_trailing_tool_calls(messages: list[ChatMessage]) -> list[ChatMessage]:
    """Drop only the trailing orphan tool call/result that cannot be replayed."""

    result = list(messages)
    while result:
        last = result[-1]
        role = str(last.get("role") or "")
        if role == "assistant_tool_call":
            result.pop()
            continue
        if role == "assistant" and last.get("tool_calls"):
            result.pop()
            continue
        if role == "tool_result":
            tool_id = str(last.get("toolUseId") or "")
            matched = False
            for previous in reversed(result[:-1]):
                if previous.get("role") == "assistant_tool_call":
                    if not tool_id or str(previous.get("toolUseId") or "") == tool_id:
                        matched = True
                        break
                elif previous.get("role") == "assistant" and previous.get("tool_calls"):
                    calls = previous.get("tool_calls") or []
                    ids = [
                        str(call.get("id") or call.get("toolUseId") or "")
                        for call in calls
                        if isinstance(call, dict)
                    ]
                    if not tool_id or tool_id in ids:
                        matched = True
                        break
            if not matched:
                result.pop()
                continue
        break
    return result


def _decode_message_row(row: sqlite3.Row) -> ChatMessage | None:
    try:
        raw = row["raw"]
        data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if not str(data.get("role") or "").strip():
        return None
    return data


def _active_rows(conn: sqlite3.Connection, session_id: str) -> list[sqlite3.Row]:
    marker = conn.execute(
        "SELECT COALESCE(MAX(id), 0) FROM messages WHERE session_id = ? AND type = 'compact'",
        (session_id,),
    ).fetchone()[0]
    return conn.execute(
        "SELECT * FROM messages WHERE session_id = ? AND id > ? ORDER BY id",
        (session_id, int(marker or 0)),
    ).fetchall()


def _read_active_messages(
    conn: sqlite3.Connection, session_id: str
) -> tuple[list[ChatMessage], str]:
    messages: list[ChatMessage] = []
    last_ts = ""
    for row in _active_rows(conn, session_id):
        if str(row["type"] or "message") == "compact":
            continue
        decoded = _decode_message_row(row)
        if decoded is None:
            continue
        messages.append(decoded)
        if row["ts"]:
            last_ts = str(row["ts"])
    if not last_ts:
        row = conn.execute(
            "SELECT MAX(ts) AS ts FROM messages WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if row is not None and row["ts"]:
            last_ts = str(row["ts"])
    return messages, last_ts


def _session_meta(session: Session) -> str:
    data = session.to_dict()
    data.pop("messages", None)
    data.pop("id", None)
    data.pop("cwd", None)
    data.pop("created_at", None)
    data.pop("updated_at", None)
    data.pop("model_name", None)
    return json.dumps(data, ensure_ascii=False, default=str)


def _upsert_session(conn: sqlite3.Connection, session: Session) -> None:
    title = _first_user_title(session.messages)
    conn.execute(
        """
        INSERT INTO sessions
            (id, cwd, created_at, updated_at, title, model_name, size_bytes, meta)
        VALUES (?, ?, ?, ?, ?, ?, 0, ?)
        ON CONFLICT(id) DO UPDATE SET
            cwd = excluded.cwd,
            created_at = excluded.created_at,
            updated_at = excluded.updated_at,
            title = excluded.title,
            model_name = excluded.model_name,
            meta = excluded.meta
        """,
        (
            session.id,
            session.cwd,
            session.created_at,
            session.updated_at,
            title,
            session.model_name,
            _session_meta(session),
        ),
    )


class SessionStore:
    def __init__(self, workspace: str | Path) -> None:
        self.workspace = Path(workspace)
        self.root = self.workspace / ".microcode" / "sessions"
        self.db_path = database_path(self.workspace)

    def path_for(self, session_id: str) -> Path:
        """The single SQLite file that holds every session."""

        del session_id
        return self.db_path

    def session_dir(self, session_id: str) -> Path:
        if not usable_session_id(session_id):
            return self.root / "invalid"
        return self.root / session_id

    def tool_results_dir(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "tool-results"

    def writer(self, session_id: str, *, model_name: str = "") -> SessionWriter:
        return SessionWriter(self.db_path, session_id, model_name=model_name)

    def _id_exists(self, session_id: str) -> bool:
        try:
            conn = open_connection(self.db_path)
        except Exception:  # noqa: BLE001
            return False
        try:
            row = conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone()
            return row is not None
        except sqlite3.DatabaseError:
            return False
        finally:
            conn.close()

    def exists(self, session_id: str) -> bool:
        return self._id_exists(session_id)

    def create(self, cwd: str, messages: list[ChatMessage] | None = None) -> Session:
        stamp = _now()
        session_id = _new_session_id()
        # Extremely unlikely collision, but the spec requires a fresh suffix.
        attempts = 0
        while self._id_exists(session_id) or (self.session_dir(session_id).exists() and attempts < 100):
            session_id = _new_session_id()
            attempts += 1
        return Session(
            id=session_id,
            cwd=cwd,
            created_at=stamp,
            updated_at=stamp,
            messages=list(messages or []),
        )

    # ------------------------------------------------------------------ writes
    def save(self, session: Session) -> Path:
        session.updated_at = _now()
        try:
            conn = open_connection(self.db_path)
        except Exception as error:  # noqa: BLE001 - storage failure never kills the chat
            LOGGER.warning("could not open session database: %s", error)
            return self.db_path
        try:
            _upsert_session(conn, session)
            writer = SessionWriter(
                self.db_path,
                session.id,
                model_name=session.model_name,
                connection=conn,
            )
            active_rows = _active_rows(conn, session.id)
            all_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM messages WHERE session_id = ?", (session.id,)
                ).fetchone()[0]
            )
            active_messages, _ = _read_active_messages(conn, session.id)
            if not session.messages:
                return self.db_path
            # Web/CLI callers may keep a transient system prompt in memory while the
            # stored transcript is system-less. Strip it before comparing so a web
            # turn never rewrites history into a compact marker plus a system row.
            desired_messages = list(session.messages)
            if (
                desired_messages[0].get("role") == "system"
                and active_messages
                and active_messages[0].get("role") != "system"
            ):
                desired_messages = desired_messages[1:]
            if not desired_messages:
                return self.db_path
            def _update_system_row(message: ChatMessage) -> None:
                if not active_rows:
                    return
                first = active_rows[0]
                conn.execute(
                    "UPDATE messages SET content = ?, raw = ?, ts = ? WHERE id = ?",
                    (
                        str(message.get("content") or ""),
                        raw_json(message),
                        now_iso(),
                        int(first["id"]),
                    ),
                )
                writer._refresh_session_stats()

            if all_count == 0:
                writer.append_many(desired_messages)
            elif active_messages == desired_messages:
                pass
            elif (
                active_messages
                and active_messages[0].get("role") == "system"
                and desired_messages[0].get("role") == "system"
                and active_messages[1:] == desired_messages[1:]
            ):
                if active_messages[0] != desired_messages[0]:
                    _update_system_row(desired_messages[0])
            elif (
                active_messages
                and active_messages[0].get("role") == "system"
                and desired_messages[0].get("role") == "system"
                and len(active_messages) <= len(desired_messages)
                and active_messages[1:] == desired_messages[1 : len(active_messages)]
            ):
                if active_messages[0] != desired_messages[0]:
                    _update_system_row(desired_messages[0])
                for message in desired_messages[len(active_messages) :]:
                    writer.append(message)
            elif active_messages and desired_messages[: len(active_messages)] == active_messages:
                for message in desired_messages[len(active_messages) :]:
                    writer.append(message)
            else:
                writer.replace(desired_messages)
            return self.db_path
        except Exception as error:  # noqa: BLE001
            LOGGER.warning("session save failed for %s: %s", session.id, error)
            return self.db_path
        finally:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    def append_message(self, session_id: str, message: ChatMessage) -> bool:
        try:
            with self.writer(session_id) as writer:
                writer.append(message)
            return True
        except Exception as error:  # noqa: BLE001
            LOGGER.warning("session append failed for %s: %s", session_id, error)
            return False

    def append_messages(self, session_id: str, messages: list[ChatMessage]) -> bool:
        if not messages:
            return True
        try:
            with self.writer(session_id) as writer:
                writer.append_many(messages)
            return True
        except Exception as error:  # noqa: BLE001
            LOGGER.warning("session append failed for %s: %s", session_id, error)
            return False

    def replace_messages(self, session: Session, messages: list[ChatMessage]) -> bool:
        session.messages = list(messages)
        session.updated_at = _now()
        try:
            with self.writer(session.id, model_name=session.model_name) as writer:
                writer.replace(session.messages)
            conn = open_connection(self.db_path)
            try:
                _upsert_session(conn, session)
            finally:
                conn.close()
            return True
        except Exception as error:  # noqa: BLE001
            LOGGER.warning("session replace failed for %s: %s", session.id, error)
            return False

    def save_snapshot(self, session: Session, messages: list[ChatMessage]) -> Path:
        """Compact boundary: append a compact marker and the replacement snapshot."""

        self.replace_messages(session, messages)
        return self.db_path

    # ------------------------------------------------------------------- reads
    def _load_session(self, conn: sqlite3.Connection, session_id: str) -> Session:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            raise FileNotFoundError(f"Session not found: {session_id}")
        try:
            meta = json.loads(row["meta"] or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except (TypeError, ValueError, json.JSONDecodeError):
            meta = {}
        messages, last_ts = _read_active_messages(conn, session_id)
        messages = sanitize_trailing_tool_calls(messages)
        data: dict[str, Any] = dict(meta)
        data.update(
            {
                "id": str(row["id"]),
                "cwd": str(row["cwd"] or ""),
                "created_at": str(row["created_at"] or ""),
                "updated_at": str(row["updated_at"] or ""),
                "model_name": str(row["model_name"] or ""),
                "messages": messages,
            }
        )
        if not data.get("last_message_at"):
            data["last_message_at"] = last_ts
        session = Session.from_dict(data)
        session.messages = messages
        return session

    def load(self, session_id: str | None = None) -> Session:
        resolved = (session_id or "").strip() or self.latest_id()
        if not resolved:
            raise FileNotFoundError("No saved session found.")
        if not usable_session_id(resolved) or not SESSION_ID_RE.match(resolved):
            raise FileNotFoundError(f"Session not found: {resolved}")
        try:
            conn = open_connection(self.db_path)
        except Exception as error:  # noqa: BLE001
            raise ValueError(f"Session database is unreadable: {error}") from error
        try:
            return self._load_session(conn, resolved)
        except sqlite3.DatabaseError as error:
            raise ValueError(f"Session database is unreadable: {error}") from error
        finally:
            conn.close()

    def latest_id(self) -> str | None:
        try:
            conn = open_connection(self.db_path)
        except Exception:  # noqa: BLE001
            return None
        try:
            rows = conn.execute(
                "SELECT id FROM sessions ORDER BY updated_at DESC, id DESC"
            ).fetchall()
        except sqlite3.DatabaseError:
            return None
        finally:
            conn.close()
        for row in rows:
            session_id = str(row["id"] or "")
            if SESSION_ID_RE.match(session_id):
                return session_id
        return None

    def list_summaries(self, limit: int | None = None) -> list[SessionSummary]:
        try:
            conn = open_connection(self.db_path)
        except Exception:  # noqa: BLE001
            return []
        try:
            sql = """
                SELECT s.*,
                    (SELECT COUNT(*) FROM messages m
                     WHERE m.session_id = s.id AND m.type != 'compact'
                       AND m.id > COALESCE(
                           (SELECT MAX(cm.id) FROM messages cm
                            WHERE cm.session_id = s.id AND cm.type = 'compact'), 0)
                    ) AS active_messages
                FROM sessions s
                ORDER BY s.updated_at DESC, s.id DESC
            """
            rows = conn.execute(sql).fetchall()
        except sqlite3.DatabaseError:
            return []
        finally:
            conn.close()
        summaries: list[SessionSummary] = []
        for row in rows:
            session_id = str(row["id"] or "")
            if not SESSION_ID_RE.match(session_id):
                continue
            try:
                size_bytes = int(row["size_bytes"] or 0)
                message_count = int(row["active_messages"] or 0)
            except (TypeError, ValueError):
                continue
            summaries.append(
                SessionSummary(
                    id=session_id,
                    cwd=str(row["cwd"] or ""),
                    created_at=str(row["created_at"] or ""),
                    updated_at=str(row["updated_at"] or ""),
                    title=str(row["title"] or ""),
                    model_name=str(row["model_name"] or ""),
                    size_bytes=size_bytes,
                    message_count=message_count,
                )
            )
            if limit is not None and len(summaries) >= limit:
                break
        return summaries

    def list_sessions(self, limit: int = 10) -> list[Session]:
        sessions: list[Session] = []
        for summary in self.list_summaries():
            if len(sessions) >= limit:
                break
            try:
                sessions.append(self.load(summary.id))
            except (FileNotFoundError, ValueError, OSError, KeyError):
                continue
        return sessions

    def delete(self, session_id: str) -> bool:
        if not usable_session_id(session_id):
            return False
        deleted = False
        try:
            conn = open_connection(self.db_path)
        except Exception:  # noqa: BLE001
            return False
        try:
            cursor = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            deleted = cursor.rowcount > 0
        except sqlite3.DatabaseError as error:
            LOGGER.warning("session delete failed for %s: %s", session_id, error)
            return False
        finally:
            conn.close()
        if deleted:
            folder = self.session_dir(session_id)
            if folder.exists():
                try:
                    shutil.rmtree(folder)
                except OSError as error:
                    LOGGER.warning("could not remove session directory %s: %s", folder, error)
        return deleted

    # ---------------------------------------------------------------- cleanup
    def cleanup_expired(
        self,
        *,
        days: int = 30,
        now: float | datetime | None = None,
    ) -> list[str]:
        if isinstance(now, datetime):
            current = now.astimezone().replace(tzinfo=None) if now.tzinfo else now
        elif now is not None:
            current = datetime.fromtimestamp(now)
        else:
            current = datetime.now()
        cutoff = current - timedelta(days=days)
        try:
            conn = open_connection(self.db_path)
        except Exception as error:  # noqa: BLE001
            LOGGER.warning("session cleanup skipped: %s", error)
            return []
        try:
            rows = conn.execute(
                "SELECT id FROM sessions WHERE id GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]-*'"
            ).fetchall()
        except sqlite3.DatabaseError:
            rows = []
        finally:
            conn.close()
        removed: list[str] = []
        for row in rows:
            session_id = str(row["id"] or "")
            stamp = _local_time_from_id(session_id)
            if stamp is None or stamp >= cutoff:
                continue
            try:
                if self.delete(session_id):
                    removed.append(session_id)
            except Exception as error:  # noqa: BLE001
                LOGGER.warning("session cleanup failed for %s: %s", session_id, error)
                continue
        return removed

    def start_background_cleanup(
        self,
        *,
        days: int = 30,
        now: float | datetime | None = None,
    ) -> threading.Thread:
        thread = threading.Thread(
            target=self.cleanup_expired,
            kwargs={"days": days, "now": now},
            daemon=True,
            name="microcode-session-cleanup",
        )
        thread.start()
        return thread


def usable_session_id(session_id: str) -> bool:
    if not session_id or session_id.strip() != session_id:
        return False
    if ".." in session_id or "/" in session_id or "\\" in session_id or ":" in session_id:
        return False
    return True


def summarize_session(session: Session) -> str:
    user_turns = sum(1 for message in session.messages if message.get("role") == "user")
    last_user = next(
        (
            str(message.get("content", "")).strip()
            for message in reversed(session.messages)
            if message.get("role") == "user"
        ),
        "",
    )
    preview = last_user.replace("\n", " ")
    if len(preview) > 80:
        preview = preview[:80] + "..."
    lines = [
        f"id: {session.id}",
        f"cwd: {session.cwd}",
        f"updated: {session.updated_at}",
        f"messages: {len(session.messages)}",
        f"chars: {context_chars(session.messages)}",
        f"user_turns: {user_turns}",
        f"undoable: {len(session.checkpoint)}",
        f"checkpoints: {len(session.checkpoints)}",
    ]
    if preview:
        lines.append(f"last_user: {preview}")
    return "\n".join(lines)


def summarize_session_list(sessions: list[Session]) -> str:
    if not sessions:
        return "No saved sessions."
    lines = []
    for session in sessions:
        user_turns = sum(1 for message in session.messages if message.get("role") == "user")
        lines.append(
            f"{session.id}  turns={user_turns}  messages={len(session.messages)}  {session.updated_at}"
        )
    return "\n".join(lines)


def _clip(text: object, limit: int) -> str:
    value = str(text or "").strip() or "(empty)"
    if len(value) <= limit:
        return value
    return value[:limit] + "..."


def format_replay(
    *,
    messages: list[ChatMessage] | None = None,
    session: Session | None = None,
    limit: int = REPLAY_ITEM_LIMIT,
) -> str:
    """Plain transcript of this chat. Skips the long system prompt."""

    msgs = list(messages if messages is not None else (session.messages if session is not None else []))
    visible = [message for message in msgs if message.get("role") != "system"]
    if not visible:
        header = f"replay: {session.id}" if session is not None else "replay"
        return f"{header}\nNo conversation to replay yet.\n"

    lines: list[str] = []
    if session is not None:
        lines.extend(
            [
                f"replay: {session.id}",
                f"workspace: {session.cwd}",
                f"created: {session.created_at}",
                f"updated: {session.updated_at}",
            ]
        )
        if session.model_name:
            lines.append(f"model: {session.model_name}")
    else:
        lines.append("replay: (unsaved)")
    lines.append("")

    omitted = 0
    if len(visible) > limit:
        omitted = len(visible) - limit
        visible = visible[-limit:]
        lines.append(f"... {omitted} earlier item(s) omitted")
        lines.append("")

    for index, message in enumerate(visible, start=omitted + 1):
        role = message.get("role")
        if role == "user":
            lines.append(f"[{index}] you")
            lines.append(_clip(message.get("content"), REPLAY_CLIP))
        elif role == "assistant":
            lines.append(f"[{index}] assistant")
            lines.append(_clip(message.get("content"), REPLAY_CLIP))
        elif role == "assistant_tool_call":
            lines.append(f"[{index}] tool {message.get('toolName') or '(unknown)'}")
            lines.append(_clip(json.dumps(message.get("input") or {}, ensure_ascii=False), REPLAY_TOOL_CLIP))
        elif role == "tool_result":
            flag = "error" if message.get("isError") else "ok"
            lines.append(f"[{index}] result [{flag}]")
            lines.append(_clip(message.get("content"), REPLAY_TOOL_CLIP))
        else:
            lines.append(f"[{index}] {role}")
            lines.append(_clip(message.get("content"), REPLAY_CLIP))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
