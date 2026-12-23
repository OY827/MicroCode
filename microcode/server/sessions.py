"""Read and create sessions for the local web UI. Turns stay out of this module."""

from __future__ import annotations

from microcode.session.store import Session, SessionStore


def public_session(session: Session, *, include_messages: bool) -> dict:
    """Fields the browser needs to redraw a session. No checkpoint blobs."""

    messages = list(session.messages)
    body = {
        "id": session.id,
        "cwd": session.cwd,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
        "message_count": len(messages),
        "roles": [str(message.get("role", "")) for message in messages],
        "plan_only": bool(session.plan_only),
        "plan_decision": str(session.plan_decision or ""),
        "plan": dict(session.plan) if isinstance(session.plan, dict) else {},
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
