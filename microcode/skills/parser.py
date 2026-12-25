from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

MAX_SKILL_CHARS = 32_000
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)
VALID_MODES = {"inline", "fork"}
VALID_CONTEXTS = {"full", "recent", "none"}


class SkillParseError(ValueError):
    """Raised when a skill file cannot be parsed into a SkillDef."""


@dataclass(frozen=True, slots=True)
class SkillDef:
    name: str
    description: str
    prompt_body: str = ""
    mode: Literal["inline", "fork"] = "inline"
    model: str | None = None
    context: Literal["full", "recent", "none"] = "full"
    source_path: Path | None = None
    is_directory: bool = False


def extract_description(markdown: str) -> str:
    normalized = markdown.replace("\r\n", "\n")
    paragraphs = [block.strip() for block in normalized.split("\n\n") if block.strip()]
    for block in paragraphs:
        if block.startswith("#"):
            continue
        for line in [part.strip() for part in block.split("\n")]:
            if line and not line.startswith("#"):
                return line.replace("`", "")
    return "No description provided."


def valid_skill_name(name: str) -> bool:
    return bool(NAME_RE.fullmatch(name.strip()))


def parse_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
    stripped = raw.replace("\r\n", "\n").lstrip()
    match = FRONTMATTER_RE.match(stripped)
    if match is None:
        raise SkillParseError("Missing YAML frontmatter")
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise SkillParseError(f"Invalid YAML frontmatter: {exc}") from exc
    if not isinstance(meta, dict):
        raise SkillParseError("YAML frontmatter must be a mapping")
    body = match.group(2).lstrip("\n")
    if not body.strip():
        raise SkillParseError("Skill body is empty")
    return meta, body


def parse_skill_markdown(
    raw: str,
    *,
    default_name: str,
    source_path: Path,
    is_directory: bool,
) -> SkillDef:
    meta, body = parse_frontmatter(raw)
    name = str(meta.get("name") or default_name).strip()
    return _build_skill(
        name=name,
        description=str(meta.get("description") or "").strip(),
        body=body,
        meta=meta,
        source_path=source_path,
        is_directory=is_directory,
    )


def parse_skill_yaml(
    yaml_path: Path,
    prompt_path: Path,
    *,
    default_name: str,
) -> SkillDef:
    try:
        raw_meta = yaml_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SkillParseError(f"Cannot read {yaml_path.name}: {exc}") from exc
    try:
        meta = yaml.safe_load(raw_meta) or {}
    except yaml.YAMLError as exc:
        raise SkillParseError(f"Invalid {yaml_path.name}: {exc}") from exc
    if not isinstance(meta, dict):
        raise SkillParseError(f"{yaml_path.name} must be a mapping")
    if not prompt_path.is_file():
        raise SkillParseError("Directory skill is missing prompt.md")
    try:
        body = prompt_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SkillParseError(f"Cannot read prompt.md: {exc}") from exc
    if not body.strip():
        raise SkillParseError("prompt.md is empty")
    name = str(meta.get("name") or default_name).strip()
    return _build_skill(
        name=name,
        description=str(meta.get("description") or "").strip(),
        body=body,
        meta=meta,
        source_path=prompt_path,
        is_directory=True,
    )


def substitute_arguments(prompt_body: str, arguments: str) -> str:
    if "$ARGUMENTS" in prompt_body:
        return prompt_body.replace("$ARGUMENTS", arguments)
    extra = arguments.strip()
    if extra:
        return prompt_body.rstrip() + "\n\n## User Request\n" + extra
    return prompt_body


def _build_skill(
    *,
    name: str,
    description: str,
    body: str,
    meta: dict[str, Any],
    source_path: Path,
    is_directory: bool,
) -> SkillDef:
    if not valid_skill_name(name):
        raise SkillParseError(
            f"Skill name must use lowercase letters, digits, and hyphens: {name}"
        )
    mode_raw = str(meta.get("mode") or "inline").strip().lower() or "inline"
    mode: Literal["inline", "fork"] = mode_raw if mode_raw in VALID_MODES else "inline"
    context_raw = str(meta.get("context") or "full").strip().lower() or "full"
    context: Literal["full", "recent", "none"] = (
        context_raw if context_raw in VALID_CONTEXTS else "full"
    )
    model_raw = meta.get("model")
    model = str(model_raw).strip() if model_raw not in (None, "") else None
    text = body.replace("\r\n", "\n")
    if len(text) > MAX_SKILL_CHARS:
        text = text[:MAX_SKILL_CHARS].rstrip() + "\n... (skill truncated)"
    resolved_description = description or extract_description(text)
    return SkillDef(
        name=name,
        description=resolved_description,
        prompt_body=text,
        mode=mode,  # type: ignore[arg-type]
        model=model,
        context=context,  # type: ignore[arg-type]
        source_path=source_path,
        is_directory=is_directory,
    )
