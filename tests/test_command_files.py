import threading
import time
from pathlib import Path

from microcode.app.repl import apply_local_command
from microcode.commands.catalog import bind_commands, ensure_commands, refresh_file_commands
from microcode.commands.loader import render_file_prompt
from microcode.commands.registry import CommandType
from microcode.commands.review import expand_prompt_command
from microcode.tools.registry import ToolRegistry


def _write_command(root: Path, relative: str, body: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def test_project_file_command_overrides_user_and_names_namespace(
    tmp_path: Path, monkeypatch
) -> None:
    user_home = tmp_path / "user-home"
    monkeypatch.setenv("MICROCODE_HOME", str(user_home))
    _write_command(user_home / "commands", "hello.md", "User hello $ARGUMENTS\n")
    _write_command(tmp_path / ".microcode" / "commands", "hello.md", "Project hello $ARGUMENTS\n")
    _write_command(tmp_path / ".microcode" / "commands", "git/log.md", "Show git log for $ARGUMENTS\n")

    registry = bind_commands(str(tmp_path))
    hello = registry.find("hello")
    nested = registry.find("git:log")
    assert hello is not None
    assert hello.type == CommandType.PROMPT
    assert hello.source == "project_file"
    assert "Project hello" in hello.template
    assert nested is not None
    assert nested.name == "git:log"


def test_file_command_arguments_and_broken_files(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    commands = tmp_path / ".microcode" / "commands"
    _write_command(commands, "echo.md", "Repeat $ARGUMENTS please.\n")
    _write_command(commands, "note.md", "Write a short note.\n")
    _write_command(commands, "broken.md", "---\n[\n---\nNope\n")
    registry = bind_commands(str(tmp_path))

    echo = registry.find("echo")
    note = registry.find("note")
    assert echo is not None
    assert note is not None
    assert registry.find("broken") is None
    assert render_file_prompt(echo.template, "hi") == "Repeat hi please."
    rendered = render_file_prompt(note.template, "about tests")
    assert "## User Request" in rendered
    assert "about tests" in rendered

    prepared = apply_local_command(
        "/echo hi",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert prepared.handled is False
    assert prepared.prompt == "/echo hi"
    assert expand_prompt_command(prepared.prompt or "") == "Repeat hi please."


def test_file_command_cannot_override_builtin_review(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    _write_command(
        tmp_path / ".microcode" / "commands",
        "review.md",
        "This should not replace builtin review.\n",
    )
    registry = bind_commands(str(tmp_path))
    review = registry.find("review")
    assert review is not None
    assert review.source == "builtin"
    prepared = apply_local_command(
        "/review",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert prepared.handled is False
    assert prepared.prompt == "/review"
    assert "logic" in expand_prompt_command(prepared.prompt or "")
    listed = apply_local_command(
        "/help",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert listed.handled is True
    assert "Skipped /review from project_file" in listed.output
    detail = apply_local_command(
        "/help review",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert "Skipped /review from project_file" in detail.output


def test_failed_replace_restores_previous_file_command(tmp_path: Path, monkeypatch) -> None:
    user_home = tmp_path / "user-home"
    monkeypatch.setenv("MICROCODE_HOME", str(user_home))
    _write_command(user_home / "commands", "hello.md", "User hello $ARGUMENTS\n")
    registry = bind_commands(str(tmp_path))
    hello = registry.find("hello")
    assert hello is not None
    assert hello.source == "user_file"

    _write_command(
        tmp_path / ".microcode" / "commands",
        "hello.md",
        "---\naliases: [help]\n---\nProject hello $ARGUMENTS\n",
    )
    registry = bind_commands(str(tmp_path))
    restored = registry.find("hello")
    assert restored is not None
    assert restored.source == "user_file"
    assert "User hello" in restored.template
    listed = apply_local_command(
        "/help",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert "Skipped /hello from project_file" in listed.output


def test_deleted_file_command_restores_skill_without_reload(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    skill_dir = tmp_path / ".microcode" / "skills" / "hello"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: hello\n---\nSay hello from the skill.\n",
        encoding="utf-8",
    )
    command_path = _write_command(
        tmp_path / ".microcode" / "commands",
        "hello.md",
        "Project hello $ARGUMENTS\n",
    )
    registry = bind_commands(str(tmp_path))
    hello = registry.find("hello")
    assert hello is not None
    assert hello.source == "project_file"

    command_path.unlink()
    listed = apply_local_command(
        "/help",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    restored = ensure_commands(str(tmp_path)).find("hello")
    assert restored is not None
    assert restored.source == "skill"
    assert "/hello" in listed.output


def test_refresh_waits_instead_of_dropping_file_commands(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    _write_command(tmp_path / ".microcode" / "commands", "hello.md", "Project hello $ARGUMENTS\n")
    bind_commands(str(tmp_path))

    started = threading.Event()
    release = threading.Event()
    original = refresh_file_commands.__globals__["load_file_commands"]

    def slow_load(root, *, source: str):
        started.set()
        release.wait(timeout=2)
        return original(root, source=source)

    monkeypatch.setattr("microcode.commands.catalog.load_file_commands", slow_load)

    worker = threading.Thread(target=lambda: refresh_file_commands(str(tmp_path)))
    worker.start()
    assert started.wait(timeout=2)

    seen: list[str | None] = []

    def reader() -> None:
        command = ensure_commands(str(tmp_path)).find("hello")
        seen.append(None if command is None else command.source)

    reader_thread = threading.Thread(target=reader)
    reader_thread.start()
    time.sleep(0.05)
    assert reader_thread.is_alive()
    release.set()
    worker.join(timeout=2)
    reader_thread.join(timeout=2)
    assert seen == ["project_file"]
