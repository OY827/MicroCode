from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

PermissionMode = Literal["default", "acceptEdits", "bypassPermissions"]
AgentSource = Literal["project", "user", "builtin"]

DEFAULT_MAX_TURNS = 200
VALID_PERMISSION_MODES = {"default", "acceptEdits", "bypassPermissions", "dontAsk"}
WRITE_TOOLS = frozenset(
    {
        "write_file",
        "edit_file",
        "patch_file",
        "batch_copy",
        "batch_move",
        "batch_delete",
    }
)
TASK_TOOLS = frozenset({"TaskList", "TaskGet", "TaskCreate", "TaskUpdate"})
TEAM_LEAD_TOOLS = frozenset({"TeamCreate", "TeamDelete", "SendMessage"})
GLOBAL_DENIED_TOOLS = frozenset({"Agent", "ask_user", *TASK_TOOLS, *TEAM_LEAD_TOOLS})
BACKGROUND_ALLOWLIST = frozenset(
    {
        "list_files",
        "file_tree",
        "read_file",
        "grep_files",
        "find_symbols",
        "find_references",
        "write_file",
        "edit_file",
        "patch_file",
        "Bash",
        "git",
        "web_search",
        "web_fetch",
        "load_skill",
        "ToolSearch",
        "todo_write",
    }
)
READ_ONLY_TOOLS = frozenset(
    {
        "list_files",
        "file_tree",
        "read_file",
        "grep_files",
        "find_symbols",
        "find_references",
        "ToolSearch",
    }
)
CUSTOM_EXTRA_DENIED = frozenset()
TYPE_ALIASES = {"general-purpose": "general"}
PLAN_ONLY_AGENT_TYPES = frozenset({"explore", "plan"})


@dataclass(slots=True)
class AgentDef:
    agent_type: str
    when_to_use: str
    system_prompt: str
    tools: tuple[str, ...] | None = None
    disallowed_tools: tuple[str, ...] = ()
    model: str = "inherit"
    max_turns: int = DEFAULT_MAX_TURNS
    permission_mode: PermissionMode = "default"
    background: bool = False
    isolation: str = ""
    file_path: Path | None = None
    source: AgentSource = "builtin"
    warnings: list[str] = field(default_factory=list)


def normalize_agent_type(name: str) -> str:
    cleaned = (name or "").strip()
    return TYPE_ALIASES.get(cleaned, cleaned)
