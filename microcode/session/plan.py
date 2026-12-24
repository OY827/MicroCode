from __future__ import annotations

import re

from microcode.types import ChatMessage, ToolCall

PLAN_ONLY_MESSAGE = "Plan-only is on. Close plan-only before changing the workspace."


PLAN_USAGE = "Usage: /plan  |  /plan on  |  /plan off  |  /plan approve  |  /plan reject"


def format_plan_state(enabled: bool) -> str:
    return f"plan-only: {'on' if enabled else 'off'}"


def format_plan_view(session) -> str:
    lines = [format_plan_state(bool(session.plan_only))]
    decision = str(session.plan_decision or "").strip()
    lines.append(f"decision: {decision or 'none'}")
    plan = session.plan if isinstance(session.plan, dict) else {}
    summary = str(plan.get("summary") or "").strip()
    items = plan.get("items") if isinstance(plan.get("items"), list) else []
    if summary:
        lines.append("planning:")
        lines.append(summary)
    if items:
        lines.append("plan:")
        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            action = str(item.get("action") or "plan")
            target = str(item.get("target") or "").strip()
            why = str(item.get("why") or "").strip()
            target_text = f" {target}" if target else ""
            why_text = f" — {why}" if why else ""
            lines.append(f"{index}. {action}{target_text}{why_text}")
    return "\n".join(lines)


def apply_plan_action(session, action: str) -> str:
    """Change or report plan-only. Approve and reject never run writes."""

    if action == "show":
        return format_plan_view(session)
    if action == "on":
        session.plan_only = True
        return format_plan_state(True)
    if action == "off":
        session.plan_only = False
        return format_plan_state(False)
    if action == "approve":
        session.plan_decision = "approved"
        return "plan approved. plan-only stays on. Close plan-only, then send a message to make changes."
    if action == "reject":
        session.plan_decision = "rejected"
        return "plan rejected. plan-only stays on."
    return PLAN_USAGE


def parse_plan_command(text: str) -> str:
    """Return show, on, off, approve, reject, or task."""

    rest = text.strip()[len("/plan") :].strip()
    lowered = rest.lower()
    if not rest:
        return "show"
    if lowered in {"on", "off", "approve", "reject"}:
        return lowered
    return "task"


def plan_task_text(text: str) -> str:
    return text.strip()[len("/plan") :].strip()


def plan_target(call: ToolCall) -> str:
    payload = call.get("input") if isinstance(call.get("input"), dict) else {}
    for key in ("path", "command", "query", "name", "message"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    if payload:
        return " ".join(f"{key}={value}" for key, value in list(payload.items())[:3])
    return ""


def plan_why(call: ToolCall) -> str:
    payload = call.get("input") if isinstance(call.get("input"), dict) else {}
    for key in ("reason", "why", "description", "prompt"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "The model planned this write while plan-only was on."


def blocked_plan_output(call: ToolCall) -> str:
    target = plan_target(call)
    suffix = f" {target}" if target else ""
    return f"{PLAN_ONLY_MESSAGE} Planned {call.get('toolName', 'tool')}{suffix}."


def build_plan(messages: list[ChatMessage]) -> dict:
    """Ordered plan from blocked writes, or from the final planning text."""

    summary = ""
    for message in reversed(messages):
        if message.get("role") == "assistant":
            summary = str(message.get("content") or "").strip()
            break
    items = _items_from_blocked_calls(messages)
    if not items:
        items = _items_from_text(summary)
    return {"summary": summary, "items": items}


def _items_from_blocked_calls(messages: list[ChatMessage]) -> list[dict]:
    pending: ToolCall | None = None
    items: list[dict] = []
    for message in messages:
        role = message.get("role")
        if role == "assistant_tool_call":
            pending = {
                "id": str(message.get("toolUseId") or ""),
                "toolName": str(message.get("toolName") or ""),
                "input": message.get("input") if isinstance(message.get("input"), dict) else {},
            }
            continue
        if role != "tool_result" or pending is None:
            continue
        content = str(message.get("content") or "")
        if PLAN_ONLY_MESSAGE in content:
            items.append(
                {
                    "action": str(pending.get("toolName") or "write"),
                    "target": plan_target(pending),
                    "why": plan_why(pending),
                }
            )
        pending = None
    return items


def _items_from_text(summary: str) -> list[dict]:
    items: list[dict] = []
    for line in summary.splitlines():
        match = re.match(r"^\s*\d+[.)]\s+(.+)$", line)
        if not match:
            continue
        body = match.group(1).strip()
        action, _, rest = body.partition(" ")
        target, separator, why = rest.partition(" — ")
        if not separator:
            target, separator, why = rest.partition(" - ")
        items.append(
            {
                "action": action or "plan",
                "target": target.strip(),
                "why": (why or body).strip(),
            }
        )
    if items:
        return items
    if summary:
        return [{"action": "plan", "target": "", "why": summary.splitlines()[0][:200]}]
    return [{"action": "plan", "target": "", "why": "No planning text was returned."}]
