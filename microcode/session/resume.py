from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from microcode.agent.compact import compact_messages
from microcode.model.config import auto_compact_threshold
from microcode.model.usage import estimate_context_tokens
from microcode.session.store import Session, SessionStore, parse_timestamp
from microcode.types import ChatMessage

PAUSE_HOURS = 6
PAUSE_SECONDS = PAUSE_HOURS * 3600


@dataclass
class ResumeResult:
    session: Session
    messages: list[ChatMessage]
    compacted: bool = False
    pause_notice: str = ""
    resumed_notice: str = ""


def _duration_label(seconds: float) -> str:
    hours = max(1, int(seconds // 3600))
    return f"超过 {hours} 小时" if hours > PAUSE_HOURS else f"超过 {PAUSE_HOURS} 小时"


def format_pause_notice(duration: str = "超过 6 小时") -> str:
    return (
        f"[系统提示] 本会话已暂停 {duration}。"
        "部分上下文可能已过时，如需最新信息请重新读取相关文件。"
    )


def maybe_precompact(
    session: Session,
    *,
    store: SessionStore,
    cwd: str,
    model: Any = None,
    tools: Any = None,
    usage: Any = None,
) -> bool:
    messages = list(session.messages)
    if not messages:
        return False
    try:
        tokens = estimate_context_tokens(messages)
    except Exception:  # noqa: BLE001
        tokens = 0
    if tokens <= auto_compact_threshold():
        session.messages = messages
        return False
    try:
        compacted, report = compact_messages(
            messages,
            force=True,
            cwd=cwd,
            model=model,
            tools=tools,
            usage=usage,
        )
    except Exception:  # noqa: BLE001 - restore must survive compression failure
        session.messages = messages
        return False
    changed = compacted != messages or getattr(report, "compacted", 0) > 0
    if not changed:
        session.messages = messages
        return False
    session.messages = list(compacted)
    store.replace_messages(session, session.messages)
    return True


def maybe_add_pause_notice(
    session: Session,
    *,
    store: SessionStore,
    now: float | datetime | None = None,
) -> str:
    stamp = parse_timestamp(session.last_message_at)
    if stamp is None:
        return ""
    if isinstance(now, datetime):
        current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    elif now is not None:
        current = datetime.fromtimestamp(now, tz=timezone.utc)
    else:
        current = datetime.now(timezone.utc)
    elapsed = (current - stamp).total_seconds()
    if elapsed <= PAUSE_SECONDS:
        return ""
    notice = format_pause_notice(_duration_label(elapsed))
    message: ChatMessage = {"role": "user", "content": notice}
    session.messages.append(message)
    store.append_message(session.id, message)
    session.last_message_at = current.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    store.save(session)
    return notice


def resume_session(
    store: SessionStore,
    session_or_id: Session | str,
    *,
    cwd: str,
    model: Any = None,
    tools: Any = None,
    usage: Any = None,
    now: float | datetime | None = None,
) -> ResumeResult:
    if isinstance(session_or_id, str):
        session = store.load(session_or_id)
    else:
        session = session_or_id
    compacted = maybe_precompact(
        session,
        store=store,
        cwd=cwd,
        model=model,
        tools=tools,
        usage=usage,
    )
    # SQLite is the transcript source of truth on resume. Drop any stale
    # LangGraph thread so its checkpoint cannot override the restored rows.
    from microcode.session.graph_store import delete_graph_thread

    delete_graph_thread(cwd, session.id)
    pause = maybe_add_pause_notice(session, store=store, now=now)
    notice = f"已恢复会话 {session.id}，共 {len(session.messages)} 条消息"
    return ResumeResult(
        session=session,
        messages=list(session.messages),
        compacted=compacted,
        pause_notice=pause,
        resumed_notice=notice,
    )
