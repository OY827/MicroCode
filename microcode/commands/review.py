from __future__ import annotations

from microcode.commands.dispatch import resolve_command
from microcode.commands.loader import render_file_prompt, render_skill_prompt
from microcode.commands.parser import parse_command
from microcode.commands.registry import CommandType

REVIEW_PROMPT = """Review the current git diff and nearby code.
Check for:
- logic errors
- security issues
- performance problems
- code style
Report findings with file locations when possible."""


def build_review_prompt(extra: str = "") -> str:
    prompt = REVIEW_PROMPT
    focus = extra.strip()
    if focus:
        prompt += f"\n\nAdditional focus: {focus}"
    return prompt


def expand_prompt_command(text: str) -> str:
    """Turn a PROMPT slash command into the user message sent to the model."""

    command = resolve_command(text)
    if command is None or command.type != CommandType.PROMPT:
        return text
    _name, args, _is_command = parse_command(text)
    if command.name == "review":
        return build_review_prompt(args)
    if command.source == "skill":
        return render_skill_prompt(command.template, args)
    if command.template:
        return render_file_prompt(command.template, args)
    return text
