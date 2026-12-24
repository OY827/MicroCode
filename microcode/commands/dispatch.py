from __future__ import annotations

from microcode.app.shortcuts import parse_tool_shortcut
from microcode.commands.builtins import default_registry
from microcode.commands.parser import parse_command
from microcode.commands.registry import Command, CommandRegistry, CommandType

UNKNOWN_COMMAND = "Unknown command. Type /help."


def format_command_list(registry: CommandRegistry | None = None) -> str:
    registry = registry or default_registry()
    lines = ["Local commands:"]
    for command in registry.list_commands():
        alias = ""
        if command.aliases:
            alias = " (" + ", ".join(f"/{item}" for item in command.aliases) + ")"
        lines.append(f"  /{command.name}{alias}  {command.description}")
    lines.append("Type /help <command> for details.")
    return "\n".join(lines)


def format_help(args: str = "", registry: CommandRegistry | None = None) -> str:
    registry = registry or default_registry()
    query = args.strip().lstrip("/").split(None, 1)[0].lower() if args.strip() else ""
    if not query:
        return (
            format_command_list(registry)
            + "\n\nTUI keys (full-screen session):\n"
            + "  Enter send   Esc clear line   ↑/↓ history   PgUp/PgDn scroll\n"
            + "  Tab complete slash command   Ctrl+C leave"
        )
    command = registry.find(query)
    if command is None:
        return f"Unknown command: {args.strip()}. Type /help."
    aliases = ", ".join(f"/{item}" for item in command.aliases) if command.aliases else "(none)"
    return "\n".join(
        [
            f"/{command.name}",
            f"aliases: {aliases}",
            f"description: {command.description}",
            f"usage: {command.usage}",
        ]
    )


def resolve_command(text: str, registry: CommandRegistry | None = None) -> Command | None:
    registry = registry or default_registry()
    name, _args, is_command = parse_command(text)
    if not is_command or not name:
        return None
    return registry.find(name)


def local_command_name(text: str, registry: CommandRegistry | None = None) -> str | None:
    """Canonical local command name, or None if the line should use shortcuts or the model."""

    name, _args, is_command = parse_command(text)
    if not is_command:
        return None
    if not name:
        return "list"
    command = resolve_command(text, registry)
    if command is None or command.shortcut or command.type == CommandType.PROMPT:
        return None
    return command.name


def unknown_slash_command(text: str, registry: CommandRegistry | None = None) -> str | None:
    """Slash name when the line is a command but matches neither registry nor shortcuts."""

    name, _args, is_command = parse_command(text)
    if not is_command:
        return None
    if not name:
        return None
    if resolve_command(text, registry) is not None:
        return None
    if parse_tool_shortcut(text) is not None:
        return None
    return f"/{name}"
