from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from microcode.agents.runtime import current_turn
from microcode.teams.mailbox import append_message, consume_unread
from microcode.teams.manager import get_team_manager
from microcode.teams.models import LEAD_ID, LEAD_NAME, TeamError, team_dir

STRUCTURED_TYPES = {"shutdown_request", "shutdown_response", "plan_approval_response"}
NOTIFY_LIMIT = 5000


def current_sender() -> tuple[str, str, bool]:
    turn = current_turn()
    teammate_id = str(turn.get("teammate_id") or "").strip()
    teammate_name = str(turn.get("teammate_name") or "").strip()
    if teammate_id:
        return teammate_id, teammate_name or teammate_id, False
    if turn.get("nested"):
        raise TeamError("nested agents cannot send team messages")
    return LEAD_ID, LEAD_NAME, True


def _message_type(message: Any, explicit: str) -> str:
    if explicit:
        return explicit
    if isinstance(message, dict):
        return str(message.get("type") or message.get("message_type") or "").strip()
    return ""


def send_message(
    workspace: str,
    *,
    to: str,
    message: Any,
    summary: str = "",
    message_type: str = "",
) -> dict[str, Any]:
    manager = get_team_manager(workspace)
    team = manager.active
    if team is None:
        raise TeamError("no active team")
    target = str(to or "").strip()
    if not target:
        raise TeamError("to is required")
    sender_id, sender_name, sender_is_lead = current_sender()
    kind = _message_type(message, str(message_type or "").strip())
    if kind and kind not in STRUCTURED_TYPES:
        raise TeamError(f"unsupported message type: {kind}")
    if not kind:
        if not str(summary or "").strip():
            raise TeamError("plain text messages require summary")
        if not isinstance(message, str) or not message.strip():
            raise TeamError("message is required")
    if kind == "plan_approval_response" and not sender_is_lead:
        raise TeamError("only Lead can send plan_approval_response")
    recipients = _resolve_recipients(manager, target, sender_id)
    if kind == "shutdown_response":
        if recipients != [LEAD_ID]:
            raise TeamError("shutdown_response can only be sent to Lead")
    payload = {
        "from_id": sender_id,
        "from_name": sender_name,
        "to": target,
        "message": message,
        "summary": str(summary or "").strip(),
        "type": kind or "text",
        "kind": "idle" if kind == "idle" else "message",
        "read": False,
        "created_at": time.time(),
    }
    path = team_dir(workspace, team.name)
    if kind == "plan_approval_response":
        _apply_plan_approval(manager, recipients, message)
    for recipient in recipients:
        if recipient != LEAD_ID:
            try:
                from microcode.teams.spawn import ensure_teammate_running

                ensure_teammate_running(workspace, recipient)
            except TeamError:
                raise
        append_message(path, recipient, dict(payload))
    return {"delivered": recipients, "from": sender_name, "type": payload["type"]}


def _apply_plan_approval(manager, recipients: list[str], message: Any) -> None:
    from microcode.teams.spawn import _approval_granted

    granted = _approval_granted(message)
    for recipient in recipients:
        if recipient == LEAD_ID:
            continue
        manager.update_member(recipient, plan_approved=granted)


def _resolve_recipients(manager, target: str, sender_id: str) -> list[str]:
    if target == "*":
        recipients = [
            member.agent_id
            for member in manager.registry.members()
            if member.agent_id != sender_id
        ]
        return recipients
    if target.lower() in {LEAD_ID, LEAD_NAME}:
        return [LEAD_ID]
    member = manager.registry.resolve(target)
    if member is None:
        raise TeamError(f"unknown recipient: {target}")
    return [member.agent_id]


def format_team_notification(item: dict[str, Any]) -> str:
    kind = str(item.get("kind") or item.get("type") or "message")
    sender = str(item.get("from_name") or item.get("from_id") or "unknown")
    body = item.get("message")
    text = (
        "<team-notification>\n"
        f"from: {sender}\n"
        f"kind: {kind}\n"
        f"type: {item.get('type') or 'text'}\n"
        f"summary: {item.get('summary') or ''}\n"
        f"message: {body}\n"
        "</team-notification>"
    )
    if len(text) > NOTIFY_LIMIT:
        return text[:NOTIFY_LIMIT]
    return text


def inject_team_notifications(cwd: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    turn = current_turn()
    if turn.get("nested") or turn.get("teammate_id"):
        return messages
    manager = get_team_manager(cwd)
    team = manager.active
    if team is None:
        return messages
    unread = consume_unread(team_dir(cwd, team.name), LEAD_ID)
    if not unread:
        return messages
    updated = list(messages)
    for item in unread:
        updated.append({"role": "user", "content": format_team_notification(item)})
    return updated
