from pathlib import Path

import pytest

from microcode.app.repl import run_repl, run_user_turn
from microcode.memory.store import (
    INDEX_BYTE_LIMIT,
    INDEX_LINE_LIMIT,
    ProjectMemory,
    apply_system_message,
    parse_memory_command,
)
from microcode.session.store import SessionStore
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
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


def _echo_registry() -> ToolRegistry:
    return ToolRegistry(
        [
            ToolDefinition(
                name="echo",
                description="echo",
                input_schema={"type": "object"},
                validator=lambda value: value,
                run=lambda input_data, _context: ToolResult(ok=True, output="ok"),
            )
        ]
    )


@pytest.fixture(autouse=True)
def _isolate_memory_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "home"))


def test_read_missing_memory_is_empty(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path)
    assert memory.read_index("project") == ""
    assert memory.index_text() == ""
    assert memory.note_count() == 0
    assert "No memory notes yet" in memory.display()


def test_create_note_writes_frontmatter_and_index(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path)
    note = memory.create_note(
        "project",
        "project_knowledge",
        "Use pytest",
        "Prefer pytest for unit tests",
        "Run pytest before merging.",
    )
    assert note.filename == "project_knowledge_use_pytest.md"
    path = tmp_path / ".microcode" / "memory" / note.filename
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---")
    assert "type: project_knowledge" in text
    assert "Run pytest before merging." in text
    index = memory.read_index("project")
    assert "- [project_knowledge] Use pytest — Prefer pytest for unit tests" in index
    assert memory.note_count() == 1


def test_project_and_user_levels_are_separate_and_ordered(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path, home=tmp_path / "home")
    memory.create_note(
        "project", "project_knowledge", "Project convention", "Use ruff", "Use ruff."
    )
    memory.create_note(
        "user", "user_preference", "Dark theme", "Prefer dark theme", "Prefer dark theme."
    )
    assert (tmp_path / ".microcode" / "memory" / "MEMORY.md").is_file()
    assert (tmp_path / "home" / "memory" / "MEMORY.md").is_file()
    combined = memory.index_text()
    assert combined.index("Project convention") < combined.index("Dark theme")
    assert memory.note_count() == 2


def test_update_and_delete_note_sync_index(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path)
    note = memory.create_note(
        "project", "correction_feedback", "Use tabs", "Indent with tabs", "Tabs."
    )
    updated = memory.update_note(
        "project",
        filename=note.filename,
        description="Indent with spaces",
        content="Spaces.",
    )
    assert updated.created == note.created
    assert updated.updated
    index = memory.read_index("project")
    assert "Indent with spaces" in index
    assert "Indent with tabs" not in index
    assert "Spaces." in (tmp_path / ".microcode" / "memory" / note.filename).read_text(encoding="utf-8")
    assert memory.delete_note("project", filename=note.filename) is True
    assert memory.read_index("project") == ""
    assert not (tmp_path / ".microcode" / "memory" / note.filename).exists()


def test_every_memory_type_and_safe_filenames(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path)
    for note_type in (
        "user_preference",
        "correction_feedback",
        "project_knowledge",
        "reference_material",
    ):
        note = memory.create_note(
            "project", note_type, f"Title {note_type}", "desc", "body"
        )
        assert note.filename.startswith(f"{note_type}_")
    with pytest.raises(ValueError):
        memory.create_note("project", "unknown", "Title", "desc", "body")
    with pytest.raises(ValueError):
        memory.create_note(
            "project", "project_knowledge", "Title", "desc", "body", filename="../escape.md"
        )


def test_apply_operations_create_update_delete(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path)
    applied = memory.apply_operations(
        [
            {
                "action": "create",
                "level": "project",
                "type": "project_knowledge",
                "title": "Use pytest",
                "description": "Run unit tests",
                "content": "Use pytest.",
            },
            {
                "action": "update",
                "level": "project",
                "title": "Use pytest",
                "description": "Run pytest",
            },
            {"action": "delete", "level": "project", "title": "Use pytest"},
            {"action": "create", "level": "bad", "type": "project_knowledge", "title": "x"},
        ]
    )
    assert [item["action"] for item in applied] == ["create", "update", "delete"]
    assert memory.index_text() == ""


def test_index_limits_truncate_and_overflow(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path)
    path = memory.index_path("project")
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"- [project_knowledge] Note {index} — {'x' * 40}" for index in range(INDEX_LINE_LIMIT + 5)
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert memory.index_over_limit("project") is True
    assert memory.overflow_levels() == ["project"]
    assert memory.truncate_index("project") is True
    trimmed = path.read_text(encoding="utf-8").splitlines()
    assert len(trimmed) == INDEX_LINE_LIMIT
    assert memory.index_over_limit("project") is False

    path.write_text(
        "- [project_knowledge] Huge — " + ("x" * (INDEX_BYTE_LIMIT + 100)),
        encoding="utf-8",
    )
    assert memory.index_over_limit("project") is True
    combined = memory.index_text()
    assert combined.endswith("(index truncated)")


def test_apply_system_message_replaces_leading_system() -> None:
    messages = [
        {"role": "system", "content": "old"},
        {"role": "user", "content": "hi"},
    ]
    updated = apply_system_message(messages, "new")
    assert updated[0] == {"role": "system", "content": "new"}
    assert updated[1]["content"] == "hi"


def test_parse_memory_command_shows_notes_only() -> None:
    assert parse_memory_command("/memory") == ("show", "")
    assert parse_memory_command("/memory add Use pytest") == ("help", "")
    assert parse_memory_command("/memory search pytest") == ("help", "")


def test_user_turn_injects_memory_index_into_system(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path)
    memory.create_note(
        "project",
        "project_knowledge",
        "Use pytest",
        "Prefer pytest for unit tests",
        "Run pytest.",
    )
    model = ScriptedModel([AgentStep(type="assistant", content="ok")])
    run_user_turn(
        model=model,
        tools=_echo_registry(),
        messages=[{"role": "system", "content": "You are MicroCode."}],
        user_text="hello",
        cwd=str(tmp_path),
        system_prompt="You are MicroCode.",
        memory=memory,
    )
    system = str(model.seen[0][0]["content"])
    assert "Use pytest" in system
    assert "Prefer pytest for unit tests" in system


def test_repl_memory_command_displays_index(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = SessionStore(tmp_path)
    memory = ProjectMemory(tmp_path)
    memory.create_note(
        "project", "project_knowledge", "Use pytest", "Run unit tests", "Use pytest."
    )
    base = "You are MicroCode."
    session = store.create(str(tmp_path), [{"role": "system", "content": base}])
    store.save(session)
    lines = iter(["/memory", "/exit"])

    run_repl(
        model=ScriptedModel([]),
        tools=_echo_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        memory=memory,
        system_prompt=base,
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
    )

    captured = capsys.readouterr()
    assert "Use pytest" in captured.out + captured.err
