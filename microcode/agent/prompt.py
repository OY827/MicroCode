from __future__ import annotations

import os
import platform
from dataclasses import dataclass

from microcode.agent.compact import COMPACT_HINT
from microcode.skills.loader import get_loader
from microcode.workspace.init import load_init_markdown
from microcode.workspace.instructions import load_instructions
from microcode.workspace.skills import SkillSummary, format_skill_catalog

PRIORITY_BASE = 10
PRIORITY_ENVIRONMENT = 20
PRIORITY_PLAN_MODE = 70
PRIORITY_CUSTOM_INSTRUCTIONS = 80
PRIORITY_INIT = 90
PRIORITY_LONG_TERM_MEMORY = 100
PRIORITY_SKILLS = 110
PRIORITY_DEFERRED_MCP = 120
PRIORITY_COMPACT_HINT = 130


@dataclass(frozen=True)
class PromptModule:
    name: str
    content: str
    priority: int

    def render(self) -> str:
        return self.content.strip()


def assemble_prompt(modules: list[PromptModule]) -> str:
    ordered = sorted(
        (module for module in modules if module.content and module.content.strip()),
        key=lambda module: module.priority,
    )
    return "\n\n".join(module.render() for module in ordered).rstrip()


def _environment_text(cwd: str) -> str:
    """Stable per-session environment facts; never include date or time."""

    path = os.path.abspath(cwd)
    shell = "cmd.exe" if os.name == "nt" else "/bin/sh"
    return "\n".join(
        [
            "# Environment",
            f"- Working directory: {path}",
            f"- Operating system: {platform.system()}",
            f"- Default shell: {shell}",
        ]
    )


def build_prompt_modules(
    base: str,
    cwd: str,
    *,
    instructions: str | None = None,
    memory: object | None = None,
    init_text: str | None = None,
    tools: object | None = None,
    plan_only: bool = False,
) -> list[PromptModule]:
    """Build prompt modules in SPEC order. `instructions` / `memory` are text."""

    modules: list[PromptModule] = []
    if base and base.strip():
        modules.append(PromptModule("base", base, PRIORITY_BASE))
    modules.append(PromptModule("environment", _environment_text(cwd), PRIORITY_ENVIRONMENT))
    if plan_only:
        modules.append(
            PromptModule(
                "plan-mode",
                (
                    "# Plan mode\n"
                    "You are in read-only planning mode. Use only read-only tools to explore "
                    "the workspace and produce a plan. Do not write files, change configuration, "
                    "or run mutating commands; such calls are blocked and rejected."
                ),
                PRIORITY_PLAN_MODE,
            )
        )
    instruction_text = load_instructions(cwd) if instructions is None else instructions
    if instruction_text and instruction_text.strip():
        modules.append(
            PromptModule(
                "custom-instructions",
                f"# Project instructions\n{instruction_text.strip()}",
                PRIORITY_CUSTOM_INSTRUCTIONS,
            )
        )
    init = load_init_markdown(cwd) if init_text is None else init_text
    if init and init.strip():
        modules.append(
            PromptModule("init", f"# Workspace init\n{init.strip()}", PRIORITY_INIT)
        )
    memory_text = memory
    if memory_text is not None and not isinstance(memory_text, str):
        getter = getattr(memory_text, "index_text", None)
        memory_text = getter() if callable(getter) else str(memory_text)
    if memory_text and memory_text.strip():
        modules.append(
            PromptModule(
                "long-term-memory",
                f"# Long-term memory\n{memory_text.strip()}",
                PRIORITY_LONG_TERM_MEMORY,
            )
        )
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
    if catalog and catalog.strip():
        modules.append(PromptModule("skills", catalog, PRIORITY_SKILLS))
    undiscovered = []
    getter = getattr(tools, "undiscovered_mcp_names", None)
    if callable(getter):
        undiscovered = [str(name) for name in getter() if str(name).strip()]
    if undiscovered:
        listed = "\n".join(f"- {name}" for name in undiscovered)
        modules.append(
            PromptModule(
                "deferred-mcp",
                "Undiscovered deferred tools. "
                f"Call ToolSearch before using them:\n{listed}",
                PRIORITY_DEFERRED_MCP,
            )
        )
    if COMPACT_HINT:
        modules.append(PromptModule("compact-hint", COMPACT_HINT, PRIORITY_COMPACT_HINT))
    return modules


def build_system_prompt(
    base: str,
    cwd: str,
    *,
    instructions: str | None = None,
    memory: object | None = None,
    init_text: str | None = None,
    query: str | None = None,
    tools: object | None = None,
    plan_only: bool = False,
) -> str:
    """Compose the system message from ordered prompt modules."""

    del query  # Retrieval is intentionally gone; memory is an index string now.
    return assemble_prompt(
        build_prompt_modules(
            base,
            cwd,
            instructions=instructions,
            memory=memory,
            init_text=init_text,
            tools=tools,
            plan_only=plan_only,
        )
    )
