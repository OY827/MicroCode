from __future__ import annotations

from dataclasses import dataclass

from microcode.commands.builtins import default_registry
from microcode.commands.completion import matching_commands
from microcode.commands.registry import Command


@dataclass(frozen=True)
class SlashCommand:
    name: str
    hint: str
    usage: str
    aliases: tuple[str, ...] = ()


def _as_slash(command: Command) -> SlashCommand:
    return SlashCommand(
        name=command.slash_name,
        hint=command.description,
        usage=command.usage,
        aliases=tuple(f"/{alias}" for alias in command.aliases),
    )


def slash_commands() -> tuple[SlashCommand, ...]:
    return tuple(_as_slash(command) for command in default_registry().list_commands())


SLASH_COMMANDS: tuple[SlashCommand, ...] = slash_commands()


def matching_slash_commands(text: str) -> list[SlashCommand]:
    return [_as_slash(command) for command in matching_commands(default_registry(), text)]
