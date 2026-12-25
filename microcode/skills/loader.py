from __future__ import annotations

import os
from pathlib import Path

from microcode.skills.parser import (
    SkillDef,
    SkillParseError,
    parse_skill_markdown,
    parse_skill_yaml,
    valid_skill_name,
)

SKILLS_DIRNAME = "skills"


class SkillLoader:
    def __init__(self, cwd: str | Path) -> None:
        self.cwd = str(Path(cwd).resolve())
        self.project_dir = Path(self.cwd) / ".microcode" / SKILLS_DIRNAME
        self.user_dir = user_skills_dir()
        self._skills: dict[str, SkillDef] = {}
        self._cache: dict[str, SkillDef] = {}
        self._loaded = False
        self.warnings: list[str] = []

    def load_all(self) -> dict[str, SkillDef]:
        seen: dict[str, SkillDef] = {}
        warnings: list[str] = []
        for skill in self._scan_directory(self.user_dir, "user", warnings):
            if skill.name not in seen:
                seen[skill.name] = skill
        for skill in self._scan_directory(self.project_dir, "project", warnings):
            seen[skill.name] = skill
        self._skills = seen
        self._cache = dict(seen)
        self._loaded = True
        self.warnings = warnings
        return seen

    def get(self, name: str) -> SkillDef | None:
        cleaned = name.strip()
        if not is_safe_lookup_name(cleaned):
            return None
        if not self._loaded:
            self.load_all()
        skill = self._skills.get(cleaned)
        if skill is None:
            self.load_all()
            skill = self._skills.get(cleaned)
        if skill is None:
            return None
        if skill.source_path is None:
            return skill
        try:
            fresh = self._reparse(skill)
            self._skills[cleaned] = fresh
            self._cache[cleaned] = fresh
            return fresh
        except (SkillParseError, OSError, UnicodeDecodeError):
            return self._cache.get(cleaned, skill)

    def catalog(self) -> list[SkillDef]:
        self.load_all()
        return [self._skills[name] for name in sorted(self._skills, key=str.lower)]

    def _scan_directory(self, root: Path, source: str, warnings: list[str]) -> list[SkillDef]:
        if not root.is_dir():
            return []
        try:
            resolved_root = root.resolve()
        except OSError:
            return []
        found: list[SkillDef] = []
        try:
            entries = sorted(resolved_root.iterdir(), key=lambda item: item.name.lower())
        except OSError:
            return []
        for entry in entries:
            try:
                skill = self._parse_entry(entry, resolved_root)
            except SkillParseError as exc:
                warnings.append(f"Skipped {source} skill '{entry.name}': {exc}")
                continue
            if skill is not None:
                found.append(skill)
        return found

    def _parse_entry(self, entry: Path, root: Path) -> SkillDef | None:
        resolved = entry.resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise SkillParseError("Skill path escapes the skills directory") from exc
        if resolved.is_file() and resolved.suffix.lower() == ".md":
            return self._parse_markdown_file(
                resolved,
                default_name=resolved.stem,
                is_directory=False,
            )
        if not resolved.is_dir():
            return None
        yaml_path = resolved / "skill.yaml"
        prompt_path = resolved / "prompt.md"
        skill_md = resolved / "SKILL.md"
        if yaml_path.is_file():
            skill = parse_skill_yaml(yaml_path, prompt_path, default_name=resolved.name)
            _ensure_inside(skill.source_path, root)
            return skill
        if skill_md.is_file():
            return self._parse_markdown_file(
                skill_md,
                default_name=resolved.name,
                is_directory=True,
            )
        return None

    def _parse_markdown_file(
        self,
        path: Path,
        *,
        default_name: str,
        is_directory: bool,
    ) -> SkillDef:
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise SkillParseError(f"Cannot read {path.name}: {exc}") from exc
        return parse_skill_markdown(
            raw,
            default_name=default_name,
            source_path=path,
            is_directory=is_directory,
        )

    def _reparse(self, skill: SkillDef) -> SkillDef:
        source = skill.source_path
        if source is None:
            return skill
        if skill.is_directory and source.name == "prompt.md":
            yaml_path = source.parent / "skill.yaml"
            fresh = parse_skill_yaml(yaml_path, source, default_name=skill.name)
        else:
            fresh = self._parse_markdown_file(
                source,
                default_name=skill.name,
                is_directory=skill.is_directory,
            )
        return SkillDef(
            name=fresh.name,
            description=fresh.description,
            prompt_body=fresh.prompt_body,
            mode=fresh.mode,
            model=fresh.model,
            context=fresh.context,
            source_path=fresh.source_path,
            is_directory=skill.is_directory,
        )


_LOADERS: dict[str, SkillLoader] = {}


def user_skills_dir() -> Path:
    override = (os.environ.get("MICROCODE_HOME") or "").strip()
    root = Path(override) if override else Path.home() / ".microcode"
    return root / SKILLS_DIRNAME


def project_skills_dir(cwd: str | Path) -> Path:
    return Path(cwd) / ".microcode" / SKILLS_DIRNAME


def get_loader(cwd: str | Path) -> SkillLoader:
    key = str(Path(cwd).resolve())
    loader = _LOADERS.get(key)
    if loader is None or loader.user_dir != user_skills_dir():
        loader = SkillLoader(cwd)
        _LOADERS[key] = loader
    return loader


def reset_loaders() -> None:
    _LOADERS.clear()


def _ensure_inside(path: Path | None, root: Path) -> None:
    if path is None:
        raise SkillParseError("Skill is missing a source path")
    try:
        path.resolve().relative_to(root)
    except ValueError as exc:
        raise SkillParseError("Skill path escapes the skills directory") from exc


def is_safe_lookup_name(name: str) -> bool:
    cleaned = name.strip()
    if not cleaned or cleaned in {".", ".."}:
        return False
    if any(sep in cleaned for sep in ("/", "\\", ":")):
        return False
    return valid_skill_name(cleaned)
