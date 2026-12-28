from __future__ import annotations

import json

from microcode.teams.manager import get_team_manager
from microcode.teams.messaging import send_message
from microcode.teams.models import TeamError
from microcode.tools.registry import ToolResult, make_tool


def _control_cwd(context) -> str:
    if hasattr(context, "control_root"):
        return context.control_root()
    return str(getattr(context, "control_cwd", "") or context.cwd)


def _create_validate(input_data: dict) -> dict:
    team_name = str(input_data.get("team_name") or "").strip()
    if not team_name:
        raise ValueError("team_name is required")
    return {
        "team_name": team_name,
        "description": str(input_data.get("description") or "").strip(),
        "agent_type": str(input_data.get("agent_type") or "").strip(),
    }


def _create_run(input_data: dict, context) -> ToolResult:
    from microcode.agents.runtime import current_turn

    try:
        team = get_team_manager(_control_cwd(context)).create(
            input_data["team_name"],
            description=input_data.get("description") or "",
            agent_type=input_data.get("agent_type") or "",
            session_id=str(current_turn().get("session_id") or ""),
        )
    except TeamError as exc:
        return ToolResult(ok=False, output=str(exc))
    payload = {
        "team_name": team.name,
        "lead_id": team.lead_id,
        "config_path": team.config_path,
        "backend_type": "in-process",
    }
    return ToolResult(ok=True, output=json.dumps(payload, ensure_ascii=False))


def _delete_validate(input_data: dict) -> dict:
    discard = input_data.get("discard", False)
    if isinstance(discard, str):
        discard = discard.strip().lower() in {"1", "true", "yes", "on"}
    return {
        "team_name": str(input_data.get("team_name") or "").strip(),
        "discard": bool(discard),
    }


def _delete_run(input_data: dict, context) -> ToolResult:
    try:
        team = get_team_manager(_control_cwd(context)).delete(
            input_data.get("team_name") or "",
            discard=bool(input_data.get("discard")),
        )
    except TeamError as exc:
        return ToolResult(ok=False, output=str(exc))
    payload = {"team_name": team.name, "deleted": True}
    return ToolResult(ok=True, output=json.dumps(payload, ensure_ascii=False))


def make_team_lifecycle_tools():
    return [
        make_tool(
            name="TeamCreate",
            description=(
                "Create an in-process agent team for this session. "
                "team_name is required. description and agent_type are optional."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "team_name": {"type": "string"},
                    "description": {"type": "string"},
                    "agent_type": {"type": "string"},
                },
                "required": ["team_name"],
            },
            validator=_create_validate,
            run=_create_run,
        ),
        make_tool(
            name="TeamDelete",
            description=(
                "Delete the active agent team, or a leftover team on disk by team_name. "
                "team_name is optional for the active team. "
                "discard defaults to false and refuses to drop unmerged teammate worktrees."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "team_name": {"type": "string"},
                    "discard": {"type": "boolean"},
                },
            },
            validator=_delete_validate,
            run=_delete_run,
        ),
        make_send_message_tool(),
    ]


def _send_validate(input_data: dict) -> dict:
    to = str(input_data.get("to") or "").strip()
    if not to:
        raise ValueError("to is required")
    if "message" not in input_data or input_data.get("message") in (None, ""):
        raise ValueError("message is required")
    return {
        "to": to,
        "message": input_data.get("message"),
        "summary": str(input_data.get("summary") or "").strip(),
        "message_type": str(input_data.get("message_type") or input_data.get("type") or "").strip(),
    }


def _send_run(input_data: dict, context) -> ToolResult:
    try:
        payload = send_message(
            _control_cwd(context),
            to=input_data["to"],
            message=input_data.get("message"),
            summary=input_data.get("summary") or "",
            message_type=input_data.get("message_type") or "",
        )
    except TeamError as exc:
        return ToolResult(ok=False, output=str(exc))
    return ToolResult(ok=True, output=json.dumps(payload, ensure_ascii=False))


def make_send_message_tool():
    return make_tool(
        name="SendMessage",
        description=(
            "Send a team message. to and message are required. "
            "Plain text messages also require summary. to may be a teammate name, agent id, lead, or *."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "to": {"type": "string"},
                "message": {},
                "summary": {"type": "string"},
                "message_type": {"type": "string"},
                "type": {"type": "string"},
            },
            "required": ["to", "message"],
        },
        validator=_send_validate,
        run=_send_run,
    )
