from pathlib import Path

from microcode.agent.prompt import build_system_prompt
from microcode.app.repl import apply_local_command, run_repl
from microcode.commands.catalog import bind_commands
from microcode.skills.loader import get_loader
from microcode.skills.parser import MAX_SKILL_CHARS
from microcode.workspace.skills import discover_skills, format_skill_catalog, load_skill, skill_load_warnings
from microcode.tools.registry import ToolContext
from microcode.tools import create_default_tool_registry
from microcode.types import AgentStep, ChatMessage


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0
        self.seen: list[list[ChatMessage]] = []

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        self.seen.append(list(messages))
        step = self._steps[self.calls]
        self.calls += 1
        return step


def _with_frontmatter(name: str, body: str) -> str:
    if body.lstrip().startswith("---"):
        return body
    return f"---\nname: {name}\n---\n{body}"


def _write_skill(root: Path, name: str, body: str) -> Path:
    skill_dir = root / ".microcode" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    path = skill_dir / "SKILL.md"
    path.write_text(_with_frontmatter(name, body), encoding="utf-8")
    return path


def test_discover_and_load_skill(tmp_path: Path) -> None:
    _write_skill(
        tmp_path,
        "pytest",
        "# Pytest\n\nRun tests with pytest -q.\n\nAlways use the project venv.\n",
    )
    skills = discover_skills(tmp_path)
    assert len(skills) == 1
    assert skills[0].name == "pytest"
    assert "pytest -q" in skills[0].description

    loaded = load_skill(str(tmp_path), "pytest")
    assert loaded is not None
    assert "Always use the project venv" in loaded.content


def test_unknown_and_unsafe_names(tmp_path: Path) -> None:
    assert load_skill(str(tmp_path), "missing") is None
    assert load_skill(str(tmp_path), "../sessions") is None
    assert load_skill(str(tmp_path), "foo/bar") is None


def test_load_skill_tool_returns_markdown(tmp_path: Path) -> None:
    _write_skill(tmp_path, "commit", "# Commit\n\nWrite conventional commits.\n")
    tools = create_default_tool_registry()
    result = tools.execute(
        "load_skill",
        {"name": "commit"},
        ToolContext(cwd=str(tmp_path)),
    )
    assert result.ok
    assert "SKILL: commit" in result.output
    assert "Write conventional commits" in result.output

    missing = tools.execute("load_skill", {"name": "nope"}, ToolContext(cwd=str(tmp_path)))
    assert not missing.ok
    assert "Unknown skill" in missing.output
    assert "commit" in missing.output


def test_skill_catalog_in_system_prompt(tmp_path: Path) -> None:
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    prompt = build_system_prompt("You are MicroCode.", str(tmp_path))
    catalog = format_skill_catalog(discover_skills(tmp_path))
    assert "## Local skills" in prompt
    assert "load_skill" in catalog
    assert "pytest" in prompt


def test_repl_skills_command(tmp_path: Path) -> None:
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    lines = iter(["/skills", "/exit"])
    run_repl(
        model=ScriptedModel([]),
        tools=create_default_tool_registry(),
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
        read_line=lambda: next(lines) + "\n",
    )


def test_skills_info_and_reload(tmp_path: Path) -> None:
    path = _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    tools = create_default_tool_registry()
    listed = apply_local_command(
        "/skills",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert "pytest" in listed.output

    missing = apply_local_command(
        "/skills info",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert missing.output == "Usage: /skills info <name>"

    info = apply_local_command(
        "/skills info pytest",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert "name: pytest" in info.output
    assert "pytest -q" in info.output
    assert str(path) in info.output

    _write_skill(tmp_path, "commit", "# Commit\n\nWrite conventional commits.\n")
    reloaded = apply_local_command(
        "/skills reload",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert "Reloaded 2 skill(s)." in reloaded.output
    assert "commit" in reloaded.output
    assert "pytest" in reloaded.output


def _write_user_skill(tmp_path: Path, name: str, body: str) -> Path:
    skill_dir = tmp_path / "user-home" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    path = skill_dir / "SKILL.md"
    path.write_text(_with_frontmatter(name, body), encoding="utf-8")
    return path


def test_project_skill_overrides_user_skill(tmp_path: Path) -> None:
    _write_user_skill(tmp_path, "pytest", "# User\n\nUser-level pytest skill.\n")
    _write_skill(tmp_path, "pytest", "# Project\n\nProject-level pytest skill.\n")
    loaded = load_skill(str(tmp_path), "pytest")
    assert loaded is not None
    assert "Project-level pytest skill." in loaded.content
    assert "User-level pytest skill." not in loaded.content


def test_user_skill_loads_from_microcode_home(tmp_path: Path) -> None:
    _write_user_skill(tmp_path, "commit", "# Commit\n\nWrite conventional commits.\n")
    skills = discover_skills(tmp_path)
    assert [skill.name for skill in skills] == ["commit"]
    loaded = load_skill(str(tmp_path), "commit")
    assert loaded is not None
    assert "Write conventional commits." in loaded.content


def test_three_skill_formats_load(tmp_path: Path) -> None:
    yaml_dir = tmp_path / ".microcode" / "skills" / "yaml-skill"
    yaml_dir.mkdir(parents=True)
    (yaml_dir / "skill.yaml").write_text("description: YAML skill\nmode: fork\nmodel: demo-model\n", encoding="utf-8")
    (yaml_dir / "prompt.md").write_text("Follow the YAML SOP.\n", encoding="utf-8")
    (yaml_dir / "references").mkdir()
    (yaml_dir / "references" / "extra.md").write_text("Do not append this reference.\n", encoding="utf-8")

    _write_skill(tmp_path, "dir-skill", "# Directory\n\nFollow the directory SOP.\n")

    single = tmp_path / ".microcode" / "skills" / "single.md"
    single.parent.mkdir(parents=True, exist_ok=True)
    single.write_text("---\ndescription: Single file\n---\nFollow the single-file SOP.\n", encoding="utf-8")

    names = {skill.name for skill in discover_skills(tmp_path)}
    assert names == {"yaml-skill", "dir-skill", "single"}

    yaml_loaded = get_loader(tmp_path).get("yaml-skill")
    assert yaml_loaded is not None
    assert yaml_loaded.is_directory is True
    assert yaml_loaded.mode == "fork"
    assert yaml_loaded.model == "demo-model"
    assert yaml_loaded.prompt_body == "Follow the YAML SOP.\n"
    assert "Do not append this reference." not in yaml_loaded.prompt_body

    single_loaded = get_loader(tmp_path).get("single")
    assert single_loaded is not None
    assert single_loaded.is_directory is False
    assert single_loaded.description == "Single file"


def test_missing_frontmatter_is_skipped(tmp_path: Path) -> None:
    skill_dir = tmp_path / ".microcode" / "skills" / "legacy"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# Legacy\n\nNo frontmatter here.\n", encoding="utf-8")
    loose = tmp_path / ".microcode" / "skills" / "loose.md"
    loose.write_text("# Loose\n\nAlso missing frontmatter.\n", encoding="utf-8")
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")

    names = {skill.name for skill in discover_skills(tmp_path)}
    assert names == {"pytest"}
    warnings = "\n".join(skill_load_warnings(tmp_path))
    assert "legacy" in warnings
    assert "loose.md" in warnings


def test_root_readme_is_not_a_skill(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        "---\nname: readme\n---\n# Project\n\nThis is the repository readme.\n",
        encoding="utf-8",
    )
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    names = {skill.name for skill in discover_skills(tmp_path)}
    assert "readme" not in names
    assert names == {"pytest"}
    repo_names = {skill.name for skill in discover_skills(Path(__file__).resolve().parents[1])}
    assert "readme" not in repo_names


def test_illegal_name_is_skipped_and_illegal_mode_falls_back(tmp_path: Path) -> None:
    bad_dir = tmp_path / ".microcode" / "skills" / "Bad_Name"
    bad_dir.mkdir(parents=True)
    (bad_dir / "SKILL.md").write_text(
        "---\nname: Bad_Name\n---\n# Bad\n\nIllegal name.\n",
        encoding="utf-8",
    )
    skill_dir = tmp_path / ".microcode" / "skills" / "review"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: review\nmode: sideways\ncontext: weird\nmodel: keep-me\n---\nReview the diff.\n",
        encoding="utf-8",
    )
    names = {skill.name for skill in discover_skills(tmp_path)}
    assert names == {"review"}
    loaded = get_loader(tmp_path).get("review")
    assert loaded is not None
    assert loaded.mode == "inline"
    assert loaded.context == "full"
    assert loaded.model == "keep-me"


def test_bad_skill_does_not_block_others_and_body_is_truncated(tmp_path: Path) -> None:
    broken = tmp_path / ".microcode" / "skills" / "broken"
    broken.mkdir(parents=True)
    (broken / "SKILL.md").write_text("---\nname: [\n---\nBroken yaml.\n", encoding="utf-8")
    long_body = "A" * (MAX_SKILL_CHARS + 25)
    skill_dir = tmp_path / ".microcode" / "skills" / "long"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: long\n---\n{long_body}",
        encoding="utf-8",
    )
    names = {skill.name for skill in discover_skills(tmp_path)}
    assert names == {"long"}
    loaded = load_skill(str(tmp_path), "long")
    assert loaded is not None
    assert loaded.content.endswith("... (skill truncated)")
    assert len(loaded.content) < MAX_SKILL_CHARS + 40


def test_hot_reload_and_cache_fallback(tmp_path: Path) -> None:
    path = _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    first = load_skill(str(tmp_path), "pytest")
    assert first is not None
    assert "pytest -q" in first.content

    path.write_text(
        "---\nname: pytest\n---\n# Pytest\n\nRun tests with pytest -q --maxfail=1.\n",
        encoding="utf-8",
    )
    updated = load_skill(str(tmp_path), "pytest")
    assert updated is not None
    assert "maxfail=1" in updated.content

    path.write_text("# broken\n", encoding="utf-8")
    cached = load_skill(str(tmp_path), "pytest")
    assert cached is not None
    assert "maxfail=1" in cached.content


def test_system_prompt_lists_project_and_user_skills(tmp_path: Path) -> None:
    _write_user_skill(tmp_path, "commit", "# Commit\n\nWrite conventional commits.\n")
    _write_user_skill(tmp_path, "pytest", "# User\n\nUser-level pytest skill.\n")
    _write_skill(tmp_path, "pytest", "# Project\n\nProject-level pytest skill.\n")
    prompt = build_system_prompt("You are MicroCode.", str(tmp_path))
    assert "load_skill" in prompt
    assert "commit" in prompt
    assert "Write conventional commits." in prompt
    assert "pytest" in prompt
    assert "Project-level pytest skill." in prompt
    assert "User-level pytest skill." not in prompt


def test_load_skill_returns_raw_body_and_lists_unknown(tmp_path: Path) -> None:
    skill_dir = tmp_path / ".microcode" / "skills" / "commit"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: commit\n---\nWrite conventional commits for $ARGUMENTS.\n",
        encoding="utf-8",
    )
    tools = create_default_tool_registry()
    asked: list[str] = []
    result = tools.execute(
        "load_skill",
        {"name": "commit"},
        ToolContext(
            cwd=str(tmp_path),
            on_approve=lambda summary: asked.append(summary) or False,
            permission_mode="ask",
        ),
    )
    assert result.ok
    assert asked == []
    assert "SKILL: commit" in result.output
    assert "$ARGUMENTS" in result.output
    assert "## User Request" not in result.output

    missing = tools.execute("load_skill", {"name": "missing"}, ToolContext(cwd=str(tmp_path)))
    assert not missing.ok
    assert "Unknown skill: missing" in missing.output
    assert "commit" in missing.output


def test_skills_lists_activated_after_load(tmp_path: Path) -> None:
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    tools = create_default_tool_registry()
    loaded = tools.execute(
        "load_skill",
        {"name": "pytest"},
        ToolContext(cwd=str(tmp_path)),
    )
    assert loaded.ok
    listed = apply_local_command(
        "/skills",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert "pytest" in listed.output
    assert "已激活" in listed.output


def test_skills_reload_updates_list_and_command_table(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    bind_commands(str(tmp_path))
    _write_skill(tmp_path, "commit", "# Commit\n\nWrite conventional commits.\n")
    reloaded = apply_local_command(
        "/skills reload",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert "commit" in reloaded.output
    listed = apply_local_command(
        "/skills",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert "commit" in listed.output
    command = bind_commands(str(tmp_path)).find("commit")
    assert command is not None
    assert command.source == "skill"
