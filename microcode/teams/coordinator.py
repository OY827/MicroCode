from __future__ import annotations

import os

WRITE_TOOLS = (
    "write_file",
    "edit_file",
    "patch_file",
    "batch_copy",
    "batch_move",
    "batch_delete",
)


COORDINATOR_MARKER = "[COORDINATOR MODE]"
COORDINATOR_PROMPT = """[COORDINATOR MODE]
You are Lead in Coordinator Mode. Do not edit files yourself.
Research: gather facts with read-only tools and teammate reports.
Synthesis: write concrete instructions yourself, with paths and how to change them. Do not hand understanding off to teammates.
Implementation: spawn teammates to apply those instructions in their worktrees.
Verification: read results, merge with existing Bash when appropriate, and report leftover conflicts to the user.
[/COORDINATOR MODE]
"""


def coordinator_enabled() -> bool:
    value = (os.environ.get("MICROCODE_COORDINATOR_MODE") or "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def filter_lead_tools(names: list[str]) -> list[str]:
    blocked = set(WRITE_TOOLS)
    return [name for name in names if name not in blocked]


def coordinator_active(cwd: str) -> bool:
    if not cwd:
        return False
    from microcode.teams.manager import get_team_manager

    team = get_team_manager(cwd).active
    return bool(team is not None and team.coordinator_mode)


def inject_coordinator_prompt(cwd: str, messages: list[dict]) -> list[dict]:
    from microcode.agents.runtime import current_turn

    turn = current_turn()
    if turn.get("nested") or turn.get("teammate_id"):
        return messages
    if not coordinator_active(cwd):
        return messages
    if any(COORDINATOR_MARKER in str(item.get("content") or "") for item in messages):
        return messages
    updated = list(messages)
    updated.append({"role": "user", "content": COORDINATOR_PROMPT})
    return updated
