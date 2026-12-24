from __future__ import annotations

from microcode.commands.registry import Command, CommandRegistry

COMPLETION_LIMIT = 8


def complete(registry: CommandRegistry, prefix: str) -> list[tuple[str, str]]:
    """Return (display_text, command_value) pairs, at most 8, sorted by name."""

    needle = prefix.strip().lstrip("/").lower()
    seen: set[str] = set()
    matches: list[tuple[str, str]] = []
    for command in registry.list_commands():
        if command.name in seen:
            continue
        if command.name.startswith(needle) or any(alias.startswith(needle) for alias in command.aliases):
            seen.add(command.name)
            display = f"/{command.name:<16} — {command.description[:28]}"
            matches.append((display, f"/{command.name}"))
    matches.sort(key=lambda item: item[1])
    return matches[:COMPLETION_LIMIT]


def matching_commands(registry: CommandRegistry, text: str) -> list[Command]:
    stripped = text.strip()
    if not stripped.startswith("/") or " " in stripped:
        return []
    names = [value.lstrip("/") for _display, value in complete(registry, stripped)]
    found: list[Command] = []
    for name in names:
        command = registry.find(name)
        if command is not None:
            found.append(command)
    return found
