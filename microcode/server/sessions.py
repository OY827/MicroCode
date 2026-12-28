"""Read and create sessions for the local web UI. Turns stay out of this module."""

from __future__ import annotations

import re

from microcode.model.usage import UsageLedger, context_status_snapshot
from microcode.session.permissions import normalize_permission_mode
from microcode.session.store import Session, SessionStore
from microcode.turn_status import IDLE, format_duration

TITLE_LIMIT = 40
_NOTIFICATION_BLOCK = re.compile(
    r"<(?:team-notification|task-notification)>[\s\S]*?</(?:team-notification|task-notification)>"
)
_COORDINATOR_BLOCK = re.compile(r"\[COORDINATOR MODE\][\s\S]*?\[/COORDINATOR MODE\]")


def visible_user_text(content: object) -> str:
    """Drop injected team/task notifications so they never read as user text."""

    text = _NOTIFICATION_BLOCK.sub("", str(content or ""))
    text = _COORDINATOR_BLOCK.sub("", text)
    return text.strip()


def session_full_title(session: Session) -> str:
    """Complete first user message, or the session id when there is none."""

    for message in session.messages:
        if str(message.get("role", "")) != "user":
            continue
        text = visible_user_text(message.get("content", ""))
        if text:
            return text
    return session.id


def session_title(session: Session) -> str:
    """Short title from the first user message, or the session id."""

    return session_full_title(session)[:TITLE_LIMIT]


def public_session(
    session: Session,
    *,
    include_messages: bool,
    runtime: dict | None = None,
) -> dict:
    """Fields the browser needs to redraw a session. No checkpoint blobs."""

    messages = list(session.messages)
    snapshot = context_status_snapshot(messages, UsageLedger.from_dict(session.usage))
    live = runtime if isinstance(runtime, dict) else {}
    status = str(live.get("status") or getattr(session, "last_status", "") or IDLE)
    latest_step = str(live.get("latest_step") or getattr(session, "last_step", "") or "")
    started_at = str(live.get("started_at") or getattr(session, "last_started_at", "") or "")
    finished_at = str(live.get("finished_at") or getattr(session, "last_finished_at", "") or "")
    duration_ms = live.get("duration_ms")
    if duration_ms is None:
        duration_ms = getattr(session, "last_duration_ms", 0) or 0
    duration_ms = max(0, int(duration_ms or 0))
    reason = str(live.get("reason") or getattr(session, "last_reason", "") or "")
    body = {
        "id": session.id,
        "title": session_title(session),
        "full_title": session_full_title(session),
        "cwd": session.cwd,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
        "message_count": len(messages),
        "roles": [str(message.get("role", "")) for message in messages],
        "plan_only": bool(session.plan_only),
        "permission_mode": normalize_permission_mode(
            getattr(session, "permission_mode", "")
        ),
        "plan_decision": str(session.plan_decision or ""),
        "plan": dict(session.plan) if isinstance(session.plan, dict) else {},
        "context_chars": snapshot["chars"],
        "context_tokens": snapshot["tokens"],
        "context_window": snapshot["window"],
        "auto_compact_at": snapshot["auto_compact"],
        "status": status,
        "latest_step": latest_step,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_ms": duration_ms,
        "duration": format_duration(duration_ms),
        "reason": reason,
        "active": bool(live.get("active", status in {"Working", "Waiting"})),
    }
    if include_messages:
        body["messages"] = messages
    return body


def usable_session_id(session_id: str) -> bool:
    """Reject ids that could leave the sessions directory."""

    if not session_id or session_id.strip() != session_id:
        return False
    if ".." in session_id or "/" in session_id or "\\" in session_id:
        return False
    return True


def open_session(store: SessionStore, session_id: str) -> Session | None:
    if not usable_session_id(session_id):
        return None
    try:
        return store.load(session_id)
    except (FileNotFoundError, OSError, ValueError, KeyError):
        return None
