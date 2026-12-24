from microcode.commands.builtins import build_default_registry, default_registry
from microcode.commands.completion import COMPLETION_LIMIT, complete, matching_commands
from microcode.commands.dispatch import (
    UNKNOWN_COMMAND,
    format_command_list,
    format_help,
    local_command_name,
    resolve_command,
    unknown_slash_command,
)
from microcode.commands.parser import parse_command
from microcode.commands.registry import Command, CommandRegistry, CommandType
from microcode.commands.review import build_review_prompt, expand_prompt_command

__all__ = [
    "COMPLETION_LIMIT",
    "UNKNOWN_COMMAND",
    "Command",
    "CommandRegistry",
    "CommandType",
    "build_default_registry",
    "complete",
    "default_registry",
    "format_command_list",
    "format_help",
    "local_command_name",
    "matching_commands",
    "parse_command",
    "resolve_command",
    "unknown_slash_command",
    "build_review_prompt",
    "expand_prompt_command",
]
