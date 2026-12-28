from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from microcode.worktree.slug import MAX_SLUG_LENGTH, validate_slug

LEAD_ID = "lead"
LEAD_NAME = "lead"


class TeamError(Exception):
    """Raised when a team lifecycle or lookup operation cannot complete."""


def validate_team_name(name: str) -> str | None:
    """Return an error string when a team or teammate name is unsafe."""

    text = str(name or "").strip()
    error = validate_slug(text)
    if error:
        return error
    if "/" in text or "\\" in text:
        return "name must not contain path separators"
    if len(text) > MAX_SLUG_LENGTH:
        return "name too long"
    return None


def teams_root(workspace: str | Path) -> Path:
    return Path(workspace).resolve() / ".microcode" / "teams"


def team_dir(workspace: str | Path, team_name: str) -> Path:
    root = teams_root(workspace)
    path = (root / team_name).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError as exc:
        raise TeamError("team path escapes .microcode/teams") from exc
    return path


@dataclass
class TeammateInfo:
    name: str
    agent_id: str
    agent_type: str = "general"
    model: str = "inherit"
    worktree_path: str = ""
    worktree_name: str = ""
    backend_type: str = "in-process"
    is_active: bool | None = None
    plan_mode_required: bool = False
    plan_approved: bool = False


@dataclass
class AgentTeam:
    name: str
    lead_id: str = LEAD_ID
    description: str = ""
    agent_type: str = ""
    config_path: str = ""
    members: list[TeammateInfo] = field(default_factory=list)
    coordinator_mode: bool = False
    session_id: str = ""

    def to_config(self) -> dict:
        return {
            "name": self.name,
            "lead_id": self.lead_id,
            "description": self.description,
            "agent_type": self.agent_type,
            "backend_type": "in-process",
            "coordinator_mode": self.coordinator_mode,
            "session_id": self.session_id,
            "members": [
                {
                    "name": member.name,
                    "agent_id": member.agent_id,
                    "agent_type": member.agent_type,
                    "model": member.model,
                    "worktree_path": member.worktree_path,
                    "worktree_name": member.worktree_name,
                    "backend_type": member.backend_type,
                    "is_active": member.is_active,
                    "plan_mode_required": member.plan_mode_required,
                    "plan_approved": member.plan_approved,
                }
                for member in self.members
            ],
        }
