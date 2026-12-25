from __future__ import annotations

from pathlib import Path
from typing import Any

_ACTIVE: dict[str, dict[str, str]] = {}
_BOUND_SESSION: Any = None
_BOUND_SESSION_ID: str | None = None


def activate_skill(cwd: str | Path, name: str, content: str = "") -> None:
    cleaned = name.strip()
    if not cleaned:
        return
    bucket = _ACTIVE.setdefault(_key(cwd), {})
    bucket[cleaned] = content
    _sync_bound_session(cwd)


def activated_skills(cwd: str | Path) -> dict[str, str]:
    return dict(_ACTIVE.get(_key(cwd), {}))


def reset_activation() -> None:
    global _BOUND_SESSION, _BOUND_SESSION_ID
    _ACTIVE.clear()
    _BOUND_SESSION = None
    _BOUND_SESSION_ID = None


def bind_session_activation(session: Any) -> None:
    """Attach activation to this session and restore it after resume or switch."""

    global _BOUND_SESSION, _BOUND_SESSION_ID
    if session is None:
        return
    cwd = getattr(session, "cwd", "") or ""
    session_id = str(getattr(session, "id", "") or "")
    stored = _session_skills(session)
    switching = _BOUND_SESSION_ID is not None and _BOUND_SESSION_ID != session_id
    if switching:
        _ACTIVE[_key(cwd)] = dict(stored)
    else:
        bucket = _ACTIVE.setdefault(_key(cwd), {})
        for name, content in stored.items():
            if name not in bucket:
                bucket[name] = content
    for name, content in activated_skills_from_messages(getattr(session, "messages", None)).items():
        bucket = _ACTIVE.setdefault(_key(cwd), {})
        if name not in bucket or not bucket[name]:
            bucket[name] = content
    _BOUND_SESSION = session
    _BOUND_SESSION_ID = session_id
    _sync_bound_session(cwd)


def activated_names(cwd: str | Path, messages: list[dict[str, Any]] | None = None) -> list[str]:
    names: list[str] = []
    for name in activated_skills(cwd):
        if name not in names:
            names.append(name)
    for name in activated_names_from_messages(messages):
        if name not in names:
            names.append(name)
    return names


def activated_names_from_messages(messages: list[dict[str, Any]] | None) -> list[str]:
    return list(activated_skills_from_messages(messages))


def activated_skills_from_messages(messages: list[dict[str, Any]] | None) -> dict[str, str]:
    found: dict[str, str] = {}
    pending = ""
    for message in messages or []:
        role = message.get("role")
        if role == "assistant_tool_call":
            tool_name = str(message.get("toolName") or "")
            payload = message.get("input") if isinstance(message.get("input"), dict) else {}
            pending = str(payload.get("name") or "") if tool_name == "load_skill" else ""
            continue
        if role != "tool_result":
            pending = ""
            continue
        tool_name = str(message.get("toolName") or "")
        content = str(message.get("content") or "")
        if tool_name == "load_skill" or pending:
            skill_name = pending or _skill_name_from_result(content)
            if skill_name and _looks_like_skill_result(content):
                found[skill_name] = content
        pending = ""
    return found


def _session_skills(session: Any) -> dict[str, str]:
    raw = getattr(session, "activated_skills", None)
    if not isinstance(raw, dict):
        return {}
    restored: dict[str, str] = {}
    for name, content in raw.items():
        cleaned = str(name).strip()
        if cleaned:
            restored[cleaned] = str(content or "")
    return restored


def _sync_bound_session(cwd: str | Path) -> None:
    session = _BOUND_SESSION
    if session is None:
        return
    session_cwd = getattr(session, "cwd", "") or ""
    if _key(session_cwd) != _key(cwd):
        return
    session.activated_skills = activated_skills(cwd)


def _key(cwd: str | Path) -> str:
    return str(Path(cwd).resolve())


def _skill_name_from_result(content: str) -> str:
    for line in content.splitlines():
        if line.startswith("SKILL:"):
            return line.split(":", 1)[1].strip()
    return ""


def _looks_like_skill_result(content: str) -> bool:
    return any(line.startswith("SKILL:") for line in content.splitlines())
