from __future__ import annotations

from typing import Any

from microcode.agents.models import (
    BACKGROUND_ALLOWLIST,
    CUSTOM_EXTRA_DENIED,
    GLOBAL_DENIED_TOOLS,
    TASK_TOOLS,
    TEAM_LEAD_TOOLS,
    WRITE_TOOLS,
    AgentDef,
)

from microcode.tools.registry import ToolRegistry, ToolResult
from microcode.workspace.guard import is_safe_command

TEAMMATE_DENIED_TOOLS = frozenset({"Agent", "ask_user", "TeamCreate", "TeamDelete"})
TEAMMATE_EXTRA_TOOLS = frozenset({*TASK_TOOLS, "SendMessage"})


def filter_tool_names(
    names: list[str],
    *,
    definition: AgentDef | None,
    background: bool,
    explore: bool = False,
    plan: bool = False,
    verification: bool = False,
) -> list[str]:
    mcp = [name for name in names if name.startswith("mcp_") or name.startswith("mcp__")]
    local = [name for name in names if name not in mcp]
    kept = [name for name in local if name not in GLOBAL_DENIED_TOOLS]
    if definition is not None and definition.source in {"project", "user"}:
        kept = [name for name in kept if name not in CUSTOM_EXTRA_DENIED]
    if background:
        kept = [name for name in kept if name in BACKGROUND_ALLOWLIST]
    if definition is not None:
        denied = set(definition.disallowed_tools)
        kept = [name for name in kept if name not in denied]
        if definition.tools is not None:
            allowed = set(definition.tools)
            kept = [name for name in kept if name in allowed]
    if explore:
        kept = [name for name in kept if name not in WRITE_TOOLS]
        for extra in ("Bash", "git"):
            if extra in names and extra not in kept:
                kept.append(extra)
    if plan or verification:
        kept = [name for name in kept if name not in WRITE_TOOLS]
    ordered: list[str] = []
    seen: set[str] = set()
    for name in [*kept, *mcp]:
        if name in seen:
            continue
        seen.add(name)
        ordered.append(name)
    return ordered


def build_child_registry(
    parent: ToolRegistry | None,
    *,
    definition: AgentDef | None,
    background: bool,
    agent_type: str,
) -> ToolRegistry:
    from microcode.tools import builtin_tools

    by_name: dict[str, Any] = {}
    if parent is not None:
        by_name.update(parent._tools)
    else:
        temp = ToolRegistry(builtin_tools())
        by_name.update(temp._tools)
    names = filter_tool_names(
        list(by_name),
        definition=definition,
        background=background,
        explore=agent_type == "explore",
        plan=agent_type == "plan",
        verification=agent_type == "verification",
    )
    registry = ToolRegistry([])
    if parent is not None:
        registry.mcp_catalog = getattr(parent, "mcp_catalog", None)
    for name in names:
        tool = by_name.get(name)
        if tool is None:
            continue
        registry._tools[name] = tool
    registry.invalidate()
    return registry


def filter_teammate_tool_names(
    names: list[str],
    *,
    definition: AgentDef | None,
    agent_type: str,
) -> list[str]:
    kept = filter_tool_names(
        names,
        definition=definition,
        background=True,
        explore=agent_type == "explore",
        plan=agent_type == "plan",
        verification=agent_type == "verification",
    )
    extras = [name for name in names if name in TEAMMATE_EXTRA_TOOLS]
    ordered: list[str] = []
    seen: set[str] = set()
    for name in [*kept, *extras]:
        if name in TEAMMATE_DENIED_TOOLS or name in seen:
            continue
        seen.add(name)
        ordered.append(name)
    return ordered


def build_teammate_registry(
    parent: ToolRegistry | None,
    *,
    definition: AgentDef | None,
    agent_type: str,
    cwd: str = "",
) -> ToolRegistry:
    from microcode.tools import builtin_tools

    by_name: dict[str, Any] = {}
    if parent is not None:
        by_name.update(parent._tools)
    else:
        temp = ToolRegistry(builtin_tools())
        by_name.update(temp._tools)
    names = filter_teammate_tool_names(list(by_name), definition=definition, agent_type=agent_type)
    registry = ToolRegistry([])
    registry.team_role = "teammate"
    registry.cwd = str(cwd or getattr(parent, "cwd", "") or "")
    if parent is not None:
        registry.mcp_catalog = getattr(parent, "mcp_catalog", None)
    for name in names:
        tool = by_name.get(name)
        if tool is None:
            continue
        registry._tools[name] = tool
    registry.invalidate()
    return registry


def build_skill_hook_registry(tools: ToolRegistry, *, plan_only: bool = False) -> ToolRegistry:
    """Tools for Skill fork and Hook agent: parent tools minus nested Agent entry points."""

    from microcode.agents.models import READ_ONLY_TOOLS

    nested = frozenset({"Agent", "task", "explore", *TEAM_LEAD_TOOLS})
    allowed = set(READ_ONLY_TOOLS) | {"load_skill"} if plan_only else None
    visible = {getattr(tool, "name", "") for tool in tools.list()}
    registry = ToolRegistry([])
    registry.mcp_catalog = getattr(tools, "mcp_catalog", None)
    registry.cwd = getattr(tools, "cwd", "")
    hide_team_tasks = _team_tasks_active(registry.cwd)
    for name, wrapped in tools._tools.items():
        if name not in visible:
            continue
        if name in nested:
            continue
        if hide_team_tasks and name in TASK_TOOLS:
            continue
        if allowed is not None and name not in allowed:
            continue
        registry._tools[name] = wrapped
    return registry


def _team_tasks_active(cwd: str) -> bool:
    if not cwd:
        return False
    from microcode.teams.manager import get_team_manager

    return get_team_manager(cwd).has_active_team()


def explore_command_allowed(tool_name: str, args: dict[str, Any]) -> bool:
    if tool_name == "git":
        action = str(args.get("action") or "").strip()
        return action in {"status", "diff", "log"}
    if tool_name == "Bash":
        return is_safe_command(str(args.get("command") or ""))
    return True


class _ExploreCommandTool:
    def __init__(self, inner: Any, name: str) -> None:
        self._inner = inner
        self.name = name
        self.description = getattr(inner, "description", name)
        self.input_schema = getattr(inner, "input_schema", {"type": "object"})

    def run(self, input_data: Any, context: Any) -> ToolResult:
        args = input_data if isinstance(input_data, dict) else {}
        if not explore_command_allowed(self.name, args):
            return ToolResult(ok=False, output=f"Explore cannot run this {self.name} call.")
        return self._inner.run(input_data, context) if hasattr(self._inner, "run") else ToolResult(
            ok=False, output="Explore command tool is unavailable."
        )
