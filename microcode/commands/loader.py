from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

from microcode.commands.registry import Command, CommandType
from microcode.workspace.skills import extract_description

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9:_-]*$")
_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)


def user_commands_dir() -> Path:
    override = (os.environ.get("MICROCODE_HOME") or "").strip()
    root = Path(override) if override else Path.home() / ".microcode"
    return root / "commands"


def project_commands_dir(cwd: str | Path) -> Path:
    return Path(cwd) / ".microcode" / "commands"


def render_file_prompt(template: str, arguments: str) -> str:
    if "$ARGUMENTS" in template:
        return template.replace("$ARGUMENTS", arguments)
    if arguments.strip():
        return template.rstrip() + "\n\n## User Request\n" + arguments.strip()
    return template


def render_skill_prompt(content: str, arguments: str) -> str:
    from microcode.skills.parser import substitute_arguments

    return substitute_arguments(content, arguments)


def load_file_commands(root: Path, *, source: str) -> tuple[list[Command], list[str]]:
    commands: list[Command] = []
    warnings: list[str] = []
    if not root.is_dir():
        return commands, warnings
    try:
        resolved_root = root.resolve()
    except OSError:
        return commands, warnings
    for path in sorted(resolved_root.rglob("*.md")):
        loaded = _load_one_file(path, resolved_root, source=source)
        if loaded is None:
            warnings.append(f"Skipped broken command file: {path.name}")
            continue
        commands.append(loaded)
    return commands, warnings


def _load_one_file(path: Path, root: Path, *, source: str) -> Command | None:
    try:
        resolved = path.resolve()
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None
    if not resolved.is_file():
        return None
    try:
        text = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    relative = resolved.relative_to(root).with_suffix("")
    parts = [part.lower() for part in relative.parts]
    if not parts or any(part in {".", ".."} or not part for part in parts):
        return None
    name = ":".join(parts)
    if _NAME_RE.fullmatch(name) is None:
        return None
    description, aliases, argument_hint, body = _parse_markdown_command(text)
    if body is None:
        return None
    if not description:
        description = extract_description(body) or name
    usage = f"/{name}"
    if argument_hint:
        usage = f"/{name} {argument_hint}"
    return Command(
        name=name,
        description=description,
        type=CommandType.PROMPT,
        aliases=aliases,
        usage=usage,
        source=source,
        template=body,
    )


def _parse_markdown_command(text: str) -> tuple[str, tuple[str, ...], str, str | None]:
    stripped = text.replace("\r\n", "\n")
    match = _FRONTMATTER_RE.match(stripped)
    if match is None:
        body = stripped.strip()
        if not body:
            return "", (), "", None
        return "", (), "", body
    raw_meta, body = match.group(1), match.group(2).strip()
    try:
        meta = yaml.safe_load(raw_meta) or {}
    except yaml.YAMLError:
        return "", (), "", None
    if not isinstance(meta, dict):
        return "", (), "", None
    if not body:
        return "", (), "", None
    description = str(meta.get("description") or "").strip()
    argument_hint = str(meta.get("argument-hint") or "").strip()
    aliases: list[str] = []
    raw_aliases = meta.get("aliases") or []
    if isinstance(raw_aliases, str):
        raw_aliases = [raw_aliases]
    if isinstance(raw_aliases, list):
        for item in raw_aliases:
            alias = str(item).strip().lstrip("/").lower()
            if alias and _NAME_RE.fullmatch(alias):
                aliases.append(alias)
    return description, tuple(aliases), argument_hint, body
