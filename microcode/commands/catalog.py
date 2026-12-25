from __future__ import annotations

import threading
from pathlib import Path

from microcode.commands.builtins import builtin_registry
from microcode.commands.loader import (
    load_file_commands,
    project_commands_dir,
    user_commands_dir,
)
from microcode.commands.registry import Command, CommandRegistry, CommandType
from microcode.workspace.skills import discover_skills, load_skill

_BOUND_CWD: str | None = None
_SKILLS_BOUND_FOR: str | None = None
_WARNINGS: list[str] = []
_LOCK = threading.RLock()


def command_load_warnings() -> list[str]:
    return list(_WARNINGS)


def file_command_warnings() -> list[str]:
    return list(_WARNINGS)


def with_file_command_warnings(text: str) -> str:
    warnings = file_command_warnings()
    if not warnings:
        return text
    return text.rstrip() + "\n\n" + "\n".join(warnings)


def bind_commands(cwd: str) -> CommandRegistry:
    global _BOUND_CWD, _SKILLS_BOUND_FOR
    with _LOCK:
        _BOUND_CWD = str(Path(cwd).resolve())
        registry = builtin_registry()
        _refresh_file_commands_unlocked(_BOUND_CWD, registry)
        _reload_skill_commands_unlocked(_BOUND_CWD, registry)
        _SKILLS_BOUND_FOR = _BOUND_CWD
        return registry


def ensure_commands(cwd: str) -> CommandRegistry:
    resolved = str(Path(cwd).resolve())
    with _LOCK:
        if _BOUND_CWD != resolved:
            return bind_commands(cwd)
        return refresh_bound_commands()


def refresh_bound_commands(registry: CommandRegistry | None = None) -> CommandRegistry:
    registry = registry or builtin_registry()
    with _LOCK:
        if _BOUND_CWD:
            _refresh_file_commands_unlocked(_BOUND_CWD, registry)
            _reload_skill_commands_unlocked(_BOUND_CWD, registry)
        return registry


def refresh_file_commands(cwd: str, registry: CommandRegistry | None = None) -> list[str]:
    registry = registry or builtin_registry()
    with _LOCK:
        warnings = _refresh_file_commands_unlocked(cwd, registry)
        _reload_skill_commands_unlocked(cwd, registry)
        return list(_WARNINGS) if _WARNINGS else warnings


def reload_skill_commands(cwd: str, registry: CommandRegistry | None = None) -> list[str]:
    registry = registry or builtin_registry()
    with _LOCK:
        return _reload_skill_commands_unlocked(cwd, registry)


def _refresh_file_commands_unlocked(cwd: str, registry: CommandRegistry) -> list[str]:
    global _WARNINGS
    registry.unregister_sources({"project_file", "user_file"})
    warnings: list[str] = []
    user_commands, user_warnings = load_file_commands(user_commands_dir(), source="user_file")
    project_commands, project_warnings = load_file_commands(
        project_commands_dir(cwd), source="project_file"
    )
    warnings.extend(user_warnings)
    warnings.extend(project_warnings)
    for command in user_commands:
        _register_dynamic(registry, command, warnings, replace_sources={"skill"})
    for command in project_commands:
        _register_dynamic(registry, command, warnings, replace_sources={"user_file", "skill"})
    _WARNINGS = warnings
    return list(warnings)


def _reload_skill_commands_unlocked(cwd: str, registry: CommandRegistry) -> list[str]:
    global _SKILLS_BOUND_FOR, _WARNINGS
    registry.unregister_sources({"skill"})
    warnings = [item for item in _WARNINGS if "skill" not in item.lower()]
    for summary in discover_skills(cwd):
        skill = load_skill(cwd, summary.name)
        if skill is None:
            continue
        command = Command(
            name=skill.name.lower(),
            description=skill.description,
            type=CommandType.PROMPT,
            usage=f"/{skill.name.lower()}",
            source="skill",
            template="",
        )
        _register_dynamic(registry, command, warnings)
    _SKILLS_BOUND_FOR = str(Path(cwd).resolve())
    _WARNINGS = warnings
    return list(warnings)


def _register_dynamic(
    registry: CommandRegistry,
    command: Command,
    warnings: list[str],
    *,
    replace_sources: set[str] | None = None,
) -> None:
    existing = registry.find(command.name)
    replaced: Command | None = None
    if existing is not None:
        if replace_sources and existing.source in replace_sources:
            replaced = existing
            registry.unregister(existing.name)
        else:
            warnings.append(
                f"Skipped /{command.name} from {command.source}: already used by /{existing.name}."
            )
            return
    try:
        registry.register(command)
    except ValueError:
        if replaced is not None:
            try:
                registry.register(replaced)
            except ValueError:
                pass
        warnings.append(
            f"Skipped /{command.name} from {command.source}: name or alias conflicts."
        )
