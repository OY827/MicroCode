from pathlib import Path

from microcode.app.repl import apply_local_command
from microcode.commands.catalog import bind_commands
from microcode.commands.registry import CommandType
from microcode.commands.review import expand_prompt_command
from microcode.tools.registry import ToolRegistry
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext


def _write_skill(root: Path, name: str, body: str) -> Path:
    skill_dir = root / ".microcode" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    path = skill_dir / "SKILL.md"
    path.write_text(body, encoding="utf-8")
    return path


def test_skill_named_review_or_read_cannot_override_builtins(tmp_path: Path) -> None:
    _write_skill(tmp_path, "review", "# Review\n\nDo not replace builtin review.\n")
    _write_skill(tmp_path, "read", "# Read\n\nDo not replace the read shortcut.\n")
    registry = bind_commands(str(tmp_path))
    review = registry.find("review")
    read = registry.find("read")
    assert review is not None and review.source == "builtin"
    assert read is not None and read.source == "shortcut"
    loaded = apply_local_command(
        "/skills reload",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert "Skipped /review" in loaded.output
    assert "Skipped /read" in loaded.output


def test_skills_reload_registers_and_unregisters_prompt_commands(tmp_path: Path) -> None:
    registry = bind_commands(str(tmp_path))
    assert registry.find("pytest") is None
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    apply_local_command(
        "/skills reload",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    command = bind_commands(str(tmp_path)).find("pytest")
    assert command is not None
    assert command.type == CommandType.PROMPT
    prepared = apply_local_command(
        "/pytest focus on cli",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert prepared.handled is False
    assert prepared.prompt == "/pytest focus on cli"
    expanded = expand_prompt_command(prepared.prompt or "")
    assert "Run tests with pytest -q." in expanded
    assert "focus on cli" in expanded

    skill_path = tmp_path / ".microcode" / "skills" / "pytest" / "SKILL.md"
    skill_path.unlink()
    apply_local_command(
        "/skills reload",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert bind_commands(str(tmp_path)).find("pytest") is None


def test_load_skill_tool_still_works(tmp_path: Path) -> None:
    _write_skill(tmp_path, "commit", "# Commit\n\nWrite conventional commits.\n")
    result = create_default_tool_registry().execute(
        "load_skill",
        {"name": "commit"},
        ToolContext(cwd=str(tmp_path)),
    )
    assert result.ok
    assert "Write conventional commits" in result.output
