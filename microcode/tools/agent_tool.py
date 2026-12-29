from __future__ import annotations

from microcode.agents.executor import run_agent_tool
from microcode.agents.loader import get_loader
from microcode.tools.registry import ToolResult, make_tool


def _validate(input_data: dict) -> dict:
    prompt = input_data.get("prompt")
    description = input_data.get("description")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt is required")
    if not isinstance(description, str) or not description.strip():
        raise ValueError("description is required")
    isolation = input_data.get("isolation")
    if isolation not in (None, "", "worktree"):
        raise ValueError("isolation must be empty or worktree")
    plan_mode_required = input_data.get("plan_mode_required", False)
    if isinstance(plan_mode_required, str):
        plan_mode_required = plan_mode_required.strip().lower() in {"1", "true", "yes", "on"}
    return {
        "prompt": prompt.strip(),
        "description": description.strip(),
        "subagent_type": str(input_data.get("subagent_type") or "").strip(),
        "model": str(input_data.get("model") or "").strip(),
        "run_in_background": bool(input_data.get("run_in_background")),
        "name": str(input_data.get("name") or "").strip(),
        "isolation": str(isolation or "").strip(),
        "team_name": str(input_data.get("team_name") or "").strip(),
        "plan_mode_required": bool(plan_mode_required),
    }


def _run(input_data: dict, context) -> ToolResult:
    return run_agent_tool(input_data, context)


def _is_concurrency_safe(input_data: dict) -> bool:
    from microcode.agents.models import PLAN_ONLY_AGENT_TYPES, normalize_agent_type

    payload = input_data if isinstance(input_data, dict) else {}
    if payload.get("run_in_background"):
        return False
    agent_type = normalize_agent_type(str(payload.get("subagent_type") or ""))
    return agent_type in PLAN_ONLY_AGENT_TYPES


def refresh_agent_tool(registry, cwd: str | None) -> None:
    """Reload Agent schema so subagent_type enum follows the current workspace."""

    if registry is None or not cwd:
        return
    registry.cwd = str(cwd)
    tool = make_agent_tool(str(cwd))
    catalog = getattr(registry, "mcp_catalog", None)
    if catalog is not None:
        catalog.add_deferred(tool)
    tools = getattr(registry, "_tools", None)
    if isinstance(tools, dict) and "Agent" in tools:
        registry.add(tool)


def make_agent_tool(cwd: str | None = None):
    names = []
    if cwd:
        names = get_loader(cwd).names()
    schema = {
        "type": "object",
        "properties": {
            "prompt": {"type": "string"},
            "description": {"type": "string"},
            "subagent_type": {"type": "string"},
            "model": {"type": "string"},
            "run_in_background": {"type": "boolean"},
            "name": {"type": "string"},
            "isolation": {"type": "string"},
            "team_name": {"type": "string"},
            "plan_mode_required": {"type": "boolean"},
        },
        "required": ["prompt", "description"],
    }
    if names:
        schema["properties"]["subagent_type"]["enum"] = names
    return make_tool(
        name="Agent",
        description=(
            "Spawn a sub-agent. Provide prompt and description. "
            "Set subagent_type to a loaded definition, or leave it empty to Fork. "
            "After TeamCreate, a non-empty name spawns an in-process teammate. "
            "Discover this tool with ToolSearch before calling it."
        ),
        input_schema=schema,
        validator=_validate,
        run=_run,
        is_concurrency_safe=_is_concurrency_safe,
    )
