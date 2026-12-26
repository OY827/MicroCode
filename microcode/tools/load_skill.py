from __future__ import annotations

from microcode.skills.activation import activate_skill
from microcode.workspace.skills import discover_skills, load_skill as read_skill
from microcode.tools.registry import ToolResult, make_tool


def _validate(input_data: dict) -> dict:
    name = input_data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name is required")
    return {"name": name.strip()}


def _skill_root(context) -> str:
    if hasattr(context, "control_root"):
        return str(context.control_root() or "")
    return str(getattr(context, "control_cwd", "") or getattr(context, "cwd", "") or "")


def _run(input_data: dict, context) -> ToolResult:
    root = _skill_root(context)
    skill = read_skill(root, input_data["name"])
    if skill is None:
        return ToolResult(ok=False, output=_unknown_skill_message(root, input_data["name"]))
    output = "\n".join(
        [
            f"SKILL: {skill.name}",
            f"PATH: {skill.path}",
            "",
            skill.content,
        ]
    )
    activate_skill(root, skill.name, output)
    return ToolResult(ok=True, output=output)


def _unknown_skill_message(cwd: str, name: str) -> str:
    available = [skill.name for skill in discover_skills(cwd)]
    lines = [f"Unknown skill: {name}"]
    if available:
        lines.append("Available skills:")
        lines.extend(f"- {item}" for item in available)
    else:
        lines.append("No local skills available.")
    return "\n".join(lines)


load_skill_tool = make_tool(
    name="load_skill",
    description=(
        "Load a local skill by name from project or user skill directories. "
        "Use when a listed skill matches the current task."
    ),
    input_schema={
        "type": "object",
        "properties": {"name": {"type": "string"}},
        "required": ["name"],
    },
    validator=_validate,
    run=_run,
)
