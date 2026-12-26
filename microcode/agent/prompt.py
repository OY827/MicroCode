from __future__ import annotations

from microcode.agent.compact import COMPACT_HINT
from microcode.memory.store import ProjectMemory
from microcode.skills.loader import get_loader
from microcode.workspace.init import load_init_markdown
from microcode.workspace.skills import SkillSummary, format_skill_catalog


def build_system_prompt(
    base: str,
    cwd: str,
    *,
    query: str | None = None,
    memory: ProjectMemory | None = None,
    tools: object | None = None,
) -> str:
    """Compose the system message: base person + memory + /init notes + skill catalog."""

    store = memory if memory is not None else ProjectMemory(cwd)
    text = store.inject(base, query=query)
    init = load_init_markdown(cwd)
    if init:
        text = f"{text.rstrip()}\n\n# Workspace init\n{init}"
    catalog = format_skill_catalog(
        [
            SkillSummary(
                name=skill.name,
                description=skill.description,
                path=str(skill.source_path) if skill.source_path is not None else "",
            )
            for skill in get_loader(cwd).catalog()
        ]
    )
    if catalog:
        text = f"{text.rstrip()}\n\n{catalog}"
    undiscovered = []
    getter = getattr(tools, "undiscovered_mcp_names", None)
    if callable(getter):
        undiscovered = [str(name) for name in getter() if str(name).strip()]
    if undiscovered:
        listed = "\n".join(f"- {name}" for name in undiscovered)
        text = (
            f"{text.rstrip()}\n\nUndiscovered deferred tools. "
            f"Call ToolSearch before using them:\n{listed}"
        )
    return f"{text.rstrip()}\n\n{COMPACT_HINT}"
