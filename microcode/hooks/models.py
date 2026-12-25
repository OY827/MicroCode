from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from microcode.hooks.conditions import ConditionGroup


@dataclass
class Action:
    type: str
    command: str = ""
    message: str = ""
    url: str = ""
    method: str = "POST"
    body: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    prompt: str = ""
    timeout: int = 30


@dataclass
class Hook:
    id: str
    event: str
    action: Action
    source: str = ""
    path: str = ""
    condition: ConditionGroup | None = None
    reject: bool = False
    once: bool = False
    async_exec: bool = False
    executed: bool = False

    def should_run(self, executed_ids: set[str]) -> bool:
        if self.once and (self.executed or self.id in executed_ids):
            return False
        return True

    def mark_executed(self, executed_ids: set[str]) -> None:
        self.executed = True
        if self.once:
            executed_ids.add(self.id)


@dataclass
class HookContext:
    event_name: str = ""
    tool_name: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)
    file_path: str = ""
    message: str = ""
    error: str = ""
    command_name: str = ""
    cwd: str = ""

    def get_field(self, name: str) -> str:
        if name == "tool":
            return self.tool_name
        if name == "event":
            return self.event_name
        if name == "command":
            return self.command_name
        if name.startswith("args."):
            key = name[5:]
            value = self.tool_args.get(key, "")
            return "" if value is None or value == "" else str(value)
        return ""

    def expand(self, template: str, *, quote: bool = False) -> str:
        result = template
        replacements = {
            "$EVENT": self.event_name,
            "$TOOL_NAME": self.tool_name,
            "$FILE_PATH": self.file_path,
            "$MESSAGE": self.message,
            "$ERROR": self.error,
            "$COMMAND": self.command_name,
        }
        for token, value in replacements.items():
            result = result.replace(token, _maybe_quote(value, quote))
        for key, value in self.tool_args.items():
            result = result.replace(f"$TOOL_ARGS.{key}", _maybe_quote("" if value is None else str(value), quote))
        return result


@dataclass
class ActionResult:
    output: str = ""
    success: bool = True


@dataclass
class HookNotification:
    hook_id: str
    event: str
    ok: bool
    rejected: bool = False
    output: str = ""
    duration_ms: int = 0


class ToolRejectedError(Exception):
    def __init__(self, tool: str, reason: str, hook_id: str) -> None:
        self.tool = tool
        self.reason = reason
        self.hook_id = hook_id
        super().__init__(format_reject(hook_id, tool, reason))


def format_reject(hook_id: str, tool: str, reason: str) -> str:
    text = (reason or "").strip()
    if text:
        return f"Hook '{hook_id}' rejected {tool}: {text}"
    return f"Hook '{hook_id}' rejected {tool}"


def _maybe_quote(value: str, quote: bool) -> str:
    if not quote:
        return value
    import os
    import shlex

    if os.name == "nt":
        return '"' + str(value).replace('"', '\\"') + '"'
    return shlex.quote(str(value))
