from __future__ import annotations

from microcode.session.store import Session, SessionStore, summarize_session_list
from microcode.types import ChatMessage

SESSION_LIST_LIMIT = 10
SESSION_DELETE_USAGE = "Usage: /session delete <index|id>"


def is_safe_session_id(session_id: str) -> bool:
    cleaned = session_id.strip()
    if not cleaned or cleaned != session_id:
        return False
    if any(part in cleaned for part in ("..", "/", "\\", ":")):
        return False
    return True


def fresh_messages(
    messages: list[ChatMessage],
    system_prompt: str | None = None,
) -> list[ChatMessage]:
    for message in messages:
        if message.get("role") == "system":
            return [{"role": "system", "content": message.get("content", "")}]
    if system_prompt:
        return [{"role": "system", "content": system_prompt}]
    return []


def create_fresh_session(
    store: SessionStore,
    *,
    cwd: str,
    messages: list[ChatMessage],
    system_prompt: str | None = None,
    model_name: str = "",
    avoid_id: str = "",
) -> Session:
    session = store.create(cwd, fresh_messages(messages, system_prompt))
    if avoid_id and session.id == avoid_id:
        suffix = 2
        session.id = f"{avoid_id}-{suffix}"
        while store.path_for(session.id).is_file():
            suffix += 1
            session.id = f"{avoid_id}-{suffix}"
    session.model_name = model_name
    store.save(session)
    return session


def recent_sessions(store: SessionStore) -> list[Session]:
    return store.list_sessions(limit=SESSION_LIST_LIMIT)


def format_session_candidates(sessions: list[Session]) -> str:
    if not sessions:
        return "No saved sessions."
    lines = []
    for index, session in enumerate(sessions, start=1):
        user_turns = sum(1 for message in session.messages if message.get("role") == "user")
        lines.append(
            f"{index}. {session.id}  turns={user_turns}  messages={len(session.messages)}  {session.updated_at}"
        )
    return "\n".join(lines)


def resolve_session_ref(store: SessionStore, token: str) -> Session | None:
    cleaned = token.strip()
    if not cleaned:
        return None
    sessions = recent_sessions(store)
    if cleaned.isdigit():
        index = int(cleaned)
        if 1 <= index <= len(sessions):
            return sessions[index - 1]
        return None
    if not is_safe_session_id(cleaned):
        return None
    try:
        return store.load(cleaned)
    except (FileNotFoundError, ValueError, OSError):
        return None


def format_session_list(store: SessionStore) -> str:
    return summarize_session_list(store.list_sessions())
