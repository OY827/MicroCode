from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from microcode.skills.loader import get_loader, project_skills_dir
from microcode.skills.parser import MAX_SKILL_CHARS, extract_description

SKILLS_DIRNAME = "skills"


@dataclass(frozen=True, slots=True)
class SkillSummary:
    name: str
    description: str
    path: str


@dataclass(frozen=True, slots=True)
class LoadedSkill(SkillSummary):
    content: str


def skills_root(cwd: str | Path) -> Path:
    return project_skills_dir(cwd)


def skill_load_warnings(cwd: str | Path) -> list[str]:
    loader = get_loader(cwd)
    loader.load_all()
    return list(loader.warnings)


def discover_skills(cwd: str | Path) -> list[SkillSummary]:
    loader = get_loader(cwd)
    found: list[SkillSummary] = []
    for skill in loader.catalog():
        path = str(skill.source_path) if skill.source_path is not None else ""
        found.append(SkillSummary(name=skill.name, description=skill.description, path=path))
    return found


def load_skill(cwd: str | Path, name: str) -> LoadedSkill | None:
    skill = get_loader(cwd).get(name)
    if skill is None:
        return None
    path = str(skill.source_path) if skill.source_path is not None else ""
    return LoadedSkill(
        name=skill.name,
        description=skill.description,
        path=path,
        content=skill.prompt_body,
    )


def format_skill_catalog(skills: list[SkillSummary]) -> str:
    if not skills:
        return ""
    lines = [
        "## Local skills",
        "When a task matches a skill below, call load_skill with that name before following it.",
        "Available skills:",
    ]
    for skill in skills:
        lines.append(f"- {skill.name}: {skill.description}")
    return "\n".join(lines)


def format_skill_list(skills: list[SkillSummary]) -> str:
    if not skills:
        return (
            "No local skills yet.\n"
            "Add .microcode/skills/<name>/SKILL.md"
        )
    lines = [f"{skill.name}  {skill.description}" for skill in skills]
    return "\n".join(lines)


__all__ = [
    "MAX_SKILL_CHARS",
    "LoadedSkill",
    "SKILLS_DIRNAME",
    "SkillSummary",
    "discover_skills",
    "extract_description",
    "format_skill_catalog",
    "format_skill_list",
    "load_skill",
    "skill_load_warnings",
    "skills_root",
]
