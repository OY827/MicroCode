from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable


class CommandType(str, Enum):
    LOCAL = "local"
    LOCAL_UI = "local_ui"
    PROMPT = "prompt"


Handler = Callable[..., object]


@dataclass(frozen=True)
class Command:
    name: str
    description: str
    type: CommandType
    handler: Handler | None = None
    aliases: tuple[str, ...] = ()
    usage: str = ""
    arg_prompt: str = ""
    hidden: bool = False
    shortcut: bool = False
    source: str = "builtin"
    template: str = ""

    @property
    def slash_name(self) -> str:
        return f"/{self.name}"


class CommandRegistry:
    def __init__(self) -> None:
        self._commands: dict[str, Command] = {}
        self._alias_map: dict[str, str] = {}

    def register(self, command: Command) -> None:
        name = command.name.lower()
        if name in self._commands or name in self._alias_map:
            raise ValueError(f"command name conflicts: {name}")
        aliases: list[str] = []
        for raw in command.aliases:
            alias = raw.lower().lstrip("/")
            if not alias:
                raise ValueError("alias is empty")
            if alias in self._alias_map or alias in self._commands:
                raise ValueError(f"alias conflicts: {alias}")
            aliases.append(alias)
        stored = Command(
            name=name,
            description=command.description,
            type=command.type,
            handler=command.handler,
            aliases=tuple(aliases),
            usage=command.usage or f"/{name}",
            arg_prompt=command.arg_prompt,
            hidden=command.hidden,
            shortcut=command.shortcut,
            source=command.source or ("shortcut" if command.shortcut else "builtin"),
            template=command.template,
        )
        self._commands[name] = stored
        for alias in aliases:
            self._alias_map[alias] = name

    def unregister(self, name: str) -> None:
        key = name.lower().lstrip("/")
        command = self._commands.pop(key, None)
        if command is None:
            return
        for alias in command.aliases:
            if self._alias_map.get(alias) == key:
                self._alias_map.pop(alias, None)

    def unregister_sources(self, sources: set[str]) -> None:
        for command in list(self._commands.values()):
            if command.source in sources:
                self.unregister(command.name)

    def find(self, name: str) -> Command | None:
        key = name.lower().lstrip("/")
        if key in self._commands:
            return self._commands[key]
        canonical = self._alias_map.get(key)
        if canonical is None:
            return None
        return self._commands.get(canonical)

    def list_commands(self, *, include_hidden: bool = False) -> list[Command]:
        commands = list(self._commands.values())
        if not include_hidden:
            commands = [command for command in commands if not command.hidden]
        commands.sort(key=lambda command: command.name)
        return commands
