from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from microcode.agents.models import (
    DEFAULT_MAX_TURNS,
    VALID_PERMISSION_MODES,
    AgentDef,
    AgentSource,
)

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)
INCLUDE_RE = re.compile(r"@include\s+(\S+)")


class AgentParseError(ValueError):
    """Raised when an agent definition cannot be parsed."""


def parse_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
    stripped = raw.replace("\r\n", "\n").lstrip()
    match = FRONTMATTER_RE.match(stripped)
    if match is None:
        raise AgentParseError("Missing YAML frontmatter")
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise AgentParseError(f"Invalid YAML frontmatter: {exc}") from exc
    if not isinstance(meta, dict):
        raise AgentParseError("YAML frontmatter must be a mapping")
    return meta, match.group(2).lstrip("\n")


def parse_agent_markdown(
    raw: str,
    *,
    source_path: Path,
    source: AgentSource,
    root: Path,
) -> AgentDef:
    meta, body = parse_frontmatter(raw)
    name = str(meta.get("name") or "").strip()
    description = str(meta.get("description") or "").strip()
    if not name or not description:
        raise AgentParseError("Agent definition requires name and description")
    permission = _permission_mode(meta.get("permissionMode", meta.get("permission_mode")))
    max_turns = _max_turns(meta.get("maxTurns", meta.get("max_turns")))
    isolation = _isolation(meta.get("isolation"))
    model = _model(meta.get("model"))
    tools = _name_list(meta.get("tools"))
    disallowed = _name_list(meta.get("disallowedTools", meta.get("disallowed_tools"))) or ()
    background = bool(meta.get("background", False))
    prompt = expand_includes(body, root=root, source_path=source_path)
    if not prompt.strip():
        raise AgentParseError("Agent body is empty")
    return AgentDef(
        agent_type=name,
        when_to_use=description,
        system_prompt=prompt,
        tools=tools,
        disallowed_tools=tuple(disallowed),
        model=model,
        max_turns=max_turns,
        permission_mode=permission,
        background=background,
        isolation=isolation,
        file_path=source_path,
        source=source,
    )


def expand_includes(body: str, *, root: Path, source_path: Path) -> str:
    resolved_root = root.resolve()

    def replace(match: re.Match[str]) -> str:
        target = (source_path.parent / match.group(1)).resolve()
        try:
            target.relative_to(resolved_root)
        except ValueError as exc:
            raise AgentParseError("Agent @include path escapes the definition root") from exc
        if not target.is_file():
            raise AgentParseError(f"Agent @include target is missing: {match.group(1)}")
        return target.read_text(encoding="utf-8")

    return INCLUDE_RE.sub(replace, body)


def _permission_mode(raw: Any) -> str:
    if raw is None or str(raw).strip() == "":
        return "default"
    value = str(raw).strip()
    if value not in VALID_PERMISSION_MODES:
        raise AgentParseError(f"Invalid permissionMode: {value}")
    if value == "dontAsk":
        return "bypassPermissions"
    return value


def _max_turns(raw: Any) -> int:
    if raw is None or raw == "":
        return DEFAULT_MAX_TURNS
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        raise AgentParseError("maxTurns must be a positive integer")
    return raw


def _isolation(raw: Any) -> str:
    if raw is None:
        return ""
    value = str(raw).strip()
    if value in {"", "worktree"}:
        return value
    raise AgentParseError("isolation must be empty or worktree")


def _model(raw: Any) -> str:
    if raw is None or str(raw).strip() == "":
        return "inherit"
    value = str(raw).strip()
    if value.lower() == "inherit":
        return "inherit"
    return value


def _name_list(raw: Any) -> tuple[str, ...] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",") if part.strip()]
        return tuple(items)
    if isinstance(raw, list):
        items = [str(item).strip() for item in raw if str(item).strip()]
        return tuple(items)
    raise AgentParseError("tools and disallowedTools must be a list or comma-separated string")
