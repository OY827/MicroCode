from pathlib import Path

from microcode.app.repl import apply_local_command, run_user_turn
from microcode.commands.catalog import bind_commands
from microcode.skills.activation import bind_session_activation, reset_activation
from microcode.commands.registry import CommandType
from microcode.commands.review import expand_prompt_command
from microcode.context.manager import SUMMARY_HEADINGS, compact_context
from microcode.session.plan import PLAN_ONLY_MESSAGE
from microcode.session.store import SessionStore
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext, ToolRegistry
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


class SummaryModel:
    def next(self, messages, on_text_delta=None) -> AgentStep:
        return AgentStep(type="assistant", content=_summary_text())

    def next_without_tools(self, messages, on_text_delta=None) -> AgentStep:
        return AgentStep(type="assistant", content=_summary_text())


def _summary_text() -> str:
    body = "\n".join(f"{heading}\nkept" for heading in SUMMARY_HEADINGS)
    return f"<summary>\n{body}\n</summary>"


def _write_skill(root: Path, name: str, body: str) -> Path:
    skill_dir = root / ".microcode" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    path = skill_dir / "SKILL.md"
    text = body if body.lstrip().startswith("---") else f"---\nname: {name}\n---\n{body}"
    path.write_text(text, encoding="utf-8")
    return path


def _session(tmp_path: Path, *, plan_only: bool = False):
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    session.plan_only = plan_only
    session.permission_mode = "yes"
    store.save(session)
    return store, session


def _roles_after_system(messages: list[ChatMessage]) -> list[ChatMessage]:
    return [message for message in messages if message.get("role") != "system"]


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
    listed = apply_local_command(
        "/help",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert "Skipped /review from skill" in listed.output
    assert "Skipped /read from skill" in listed.output


def test_inline_skill_writes_user_call_and_tool_result(tmp_path: Path) -> None:
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    bind_commands(str(tmp_path))
    store, session = _session(tmp_path)
    model = ScriptedModel([AgentStep(type="assistant", content="followed pytest skill")])
    messages = run_user_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="/pytest focus on cli",
        cwd=str(tmp_path),
        session=session,
        store=store,
        system_prompt="You are MicroCode.",
    )
    turn = _roles_after_system(messages)
    assert turn[0]["role"] == "user"
    assert turn[0]["content"] == "/pytest focus on cli"
    assert turn[1]["role"] == "assistant_tool_call"
    assert turn[1]["toolName"] == "load_skill"
    assert turn[1]["input"] == {"name": "pytest"}
    assert str(turn[1]["toolUseId"]).startswith("skill-inline-pytest-")
    assert turn[2]["role"] == "tool_result"
    assert turn[2]["toolUseId"] == turn[1]["toolUseId"]
    assert "Run tests with pytest -q." in str(turn[2]["content"])
    assert "## User Request" in str(turn[2]["content"])
    assert "focus on cli" in str(turn[2]["content"])
    assert turn[0]["content"] != turn[2]["content"]
    seen = model.seen[0]
    assert any(item.get("role") == "tool_result" for item in seen)
    listed = apply_local_command(
        "/skills",
        model=ScriptedModel([]),
        tools=create_default_tool_registry(),
        messages=messages,
        cwd=str(tmp_path),
    )
    assert "已激活" in listed.output
    assert "pytest" in listed.output


def test_inline_skill_replaces_arguments_placeholder(tmp_path: Path) -> None:
    _write_skill(tmp_path, "commit", "Write a commit for $ARGUMENTS.\n")
    store, session = _session(tmp_path)
    messages = run_user_turn(
        model=ScriptedModel([AgentStep(type="assistant", content="ok")]),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="/commit login fix",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    result = next(item for item in messages if item.get("role") == "tool_result")
    assert "Write a commit for login fix." in str(result["content"])
    assert "$ARGUMENTS" not in str(result["content"])
    assert "## User Request" not in str(result["content"])


def test_inline_skill_rereads_disk_without_reload(tmp_path: Path) -> None:
    path = _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    bind_commands(str(tmp_path))
    path.write_text(
        "---\nname: pytest\n---\n# Pytest\n\nRun tests with pytest -q --maxfail=1.\n",
        encoding="utf-8",
    )
    store, session = _session(tmp_path)
    messages = run_user_turn(
        model=ScriptedModel([AgentStep(type="assistant", content="ok")]),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="/pytest",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    result = next(item for item in messages if item.get("role") == "tool_result")
    assert "maxfail=1" in str(result["content"])
    command = bind_commands(str(tmp_path)).find("pytest")
    assert command is not None
    assert command.type == CommandType.PROMPT
    assert expand_prompt_command("/pytest") == "/pytest"


def test_skills_reload_registers_and_unregisters_commands(tmp_path: Path) -> None:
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
    prepared = apply_local_command(
        "/pytest focus on cli",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert prepared.handled is False
    assert prepared.prompt == "/pytest focus on cli"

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


def test_help_rescans_new_skill_commands(tmp_path: Path) -> None:
    bind_commands(str(tmp_path))
    _write_skill(tmp_path, "commit", "# Commit\n\nWrite conventional commits.\n")
    listed = apply_local_command(
        "/help",
        model=object(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert "/commit" in listed.output


def test_load_skill_tool_still_returns_raw_body(tmp_path: Path) -> None:
    _write_skill(tmp_path, "commit", "Write conventional commits for $ARGUMENTS.\n")
    result = create_default_tool_registry().execute(
        "load_skill",
        {"name": "commit"},
        ToolContext(cwd=str(tmp_path)),
    )
    assert result.ok
    assert "$ARGUMENTS" in result.output
    assert "## User Request" not in result.output


def test_plan_only_inline_injects_sop_and_still_blocks_writes(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("before\n", encoding="utf-8")
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    store, session = _session(tmp_path, plan_only=True)
    outputs: list[str] = []
    messages = run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "write_file",
                            "input": {
                                "path": "notes.txt",
                                "content": "changed\n",
                                "reason": "follow the skill",
                            },
                        }
                    ],
                ),
                AgentStep(type="assistant", content="blocked"),
            ]
        ),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="/pytest",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: outputs.append(str(output)),
    )
    result = next(item for item in messages if item.get("role") == "tool_result" and item.get("toolName") == "load_skill")
    assert "Run tests with pytest -q." in str(result["content"])
    assert target.read_text(encoding="utf-8") == "before\n"
    assert any(PLAN_ONLY_MESSAGE in item for item in outputs)


def test_inline_skill_appears_in_compact_recovery(tmp_path: Path) -> None:
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    store, session = _session(tmp_path)
    history: list[ChatMessage] = [{"role": "system", "content": "sys"}]
    for index in range(8):
        history.append({"role": "user", "content": f"old task {index} please keep port 8080"})
        history.append({"role": "assistant", "content": ("detail " * 3000) + f"-{index}"})
    messages = run_user_turn(
        model=ScriptedModel([AgentStep(type="assistant", content="followed pytest skill")]),
        tools=create_default_tool_registry(),
        messages=history,
        user_text="/pytest focus on cli",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    event = compact_context(
        messages,
        model=SummaryModel(),
        tools=create_default_tool_registry(),
        cwd=str(tmp_path),
        transcript_path=".microcode/turns.jsonl",
        force=True,
        manual=True,
    )
    rebuilt = str(event.messages[1]["content"])
    assert "已激活的技能" in rebuilt
    assert "pytest" in rebuilt
    assert "focus on cli" in rebuilt


def _write_fork_skill(root: Path, name: str, body: str, *, context: str = "none") -> Path:
    skill_dir = root / ".microcode" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    path = skill_dir / "SKILL.md"
    path.write_text(
        f"---\nname: {name}\nmode: fork\ncontext: {context}\n---\n{body}",
        encoding="utf-8",
    )
    return path


def test_fork_none_hides_main_history_and_returns_assistant(tmp_path: Path) -> None:
    _write_fork_skill(tmp_path, "audit", "Review the current change.\n", context="none")
    store, session = _session(tmp_path)
    history = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "secret-main-history"},
        {"role": "assistant", "content": "noted secret-main-history"},
    ]
    model = ScriptedModel([AgentStep(type="assistant", content="fork review done")])
    messages = run_user_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=history,
        user_text="/audit",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    child = model.seen[0]
    joined = "\n".join(str(item.get("content") or "") for item in child)
    assert "secret-main-history" not in joined
    assert "Review the current change." in joined
    assert model.calls == 1
    turn = _roles_after_system(messages)
    assert turn[-2]["role"] == "user"
    assert turn[-2]["content"] == "/audit"
    assert turn[-1]["role"] == "assistant"
    assert turn[-1]["content"] == "fork review done"
    assert not any(item.get("role") == "tool_result" for item in turn[-2:])
    assert not (tmp_path / ".microcode" / "worktrees").exists()
    assert not (tmp_path / ".microcode" / "teams").exists()


def test_fork_recent_and_full_context(tmp_path: Path) -> None:
    history = [{"role": "system", "content": "sys"}]
    for index in range(6):
        history.append({"role": "user", "content": f"user-msg-{index}"})
        history.append({"role": "assistant", "content": f"assistant-msg-{index}"})
    long_text = "Z" * 260
    history.append({"role": "user", "content": long_text})

    _write_fork_skill(tmp_path, "recent", "Use recent context.\n", context="recent")
    store, session = _session(tmp_path)
    recent_model = ScriptedModel([AgentStep(type="assistant", content="recent done")])
    run_user_turn(
        model=recent_model,
        tools=create_default_tool_registry(),
        messages=history,
        user_text="/recent",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    recent_joined = "\n".join(str(item.get("content") or "") for item in recent_model.seen[0])
    assert "user-msg-0" not in recent_joined
    assert "assistant-msg-4" in recent_joined
    assert "user-msg-5" in recent_joined
    assert long_text in recent_joined

    _write_fork_skill(tmp_path, "full", "Use full context.\n", context="full")
    full_model = ScriptedModel([AgentStep(type="assistant", content="full done")])
    run_user_turn(
        model=full_model,
        tools=create_default_tool_registry(),
        messages=history,
        user_text="/full",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    full_joined = "\n".join(str(item.get("content") or "") for item in full_model.seen[0])
    assert "Main conversation summary:" in full_joined
    assert "Z" * 200 in full_joined
    assert long_text not in full_joined


def test_fork_cannot_call_task_or_explore(tmp_path: Path) -> None:
    _write_fork_skill(tmp_path, "audit", "Stay isolated.\n")
    store, session = _session(tmp_path)
    outputs: list[str] = []
    messages = run_user_turn(
        model=ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[{"id": "1", "toolName": "task", "input": {"prompt": "nested"}}],
                ),
                AgentStep(
                    type="tool_calls",
                    calls=[{"id": "2", "toolName": "explore", "input": {"prompt": "nested"}}],
                ),
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "3",
                            "toolName": "Agent",
                            "input": {"description": "nested", "prompt": "nested"},
                        }
                    ],
                ),
                AgentStep(type="assistant", content="no nested agents"),
            ]
        ),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="/audit",
        cwd=str(tmp_path),
        session=session,
        store=store,
        on_tool_result=lambda _name, output, _error: outputs.append(str(output)),
    )
    assert messages[-1]["content"] == "no nested agents"
    assert not any(item.get("toolName") in {"task", "explore"} for item in messages)
    assert any("Unknown tool" in item or "task" in item.lower() or "explore" in item.lower() for item in outputs)
    assert any("Unknown tool" in item or "Agent" in item for item in outputs)


def test_inline_skill_pairs_on_graph_and_loop(tmp_path: Path, monkeypatch) -> None:
    _write_skill(tmp_path, "pytest", "# Pytest\n\nRun tests with pytest -q.\n")
    for engine in ("graph", "loop"):
        monkeypatch.setenv("MICROCODE_AGENT_ENGINE", engine)
        store, session = _session(tmp_path)
        messages = run_user_turn(
            model=ScriptedModel([AgentStep(type="assistant", content=f"{engine} done")]),
            tools=create_default_tool_registry(),
            messages=session.messages,
            user_text="/pytest",
            cwd=str(tmp_path),
            session=session,
            store=store,
        )
        call = next(item for item in messages if item.get("role") == "assistant_tool_call")
        result = next(item for item in messages if item.get("role") == "tool_result")
        assert call["toolUseId"] == result["toolUseId"]
        assert "Run tests with pytest -q." in str(result["content"])


def test_fork_skill_returns_assistant_on_graph_and_loop(tmp_path: Path, monkeypatch) -> None:
    _write_fork_skill(tmp_path, "audit", "Review the current change.\n", context="none")
    for engine in ("graph", "loop"):
        monkeypatch.setenv("MICROCODE_AGENT_ENGINE", engine)
        store, session = _session(tmp_path)
        messages = run_user_turn(
            model=ScriptedModel([AgentStep(type="assistant", content=f"{engine} fork done")]),
            tools=create_default_tool_registry(),
            messages=session.messages,
            user_text="/audit",
            cwd=str(tmp_path),
            session=session,
            store=store,
        )
        turn = _roles_after_system(messages)
        assert turn[-2]["role"] == "user"
        assert turn[-2]["content"] == "/audit"
        assert turn[-1]["role"] == "assistant"
        assert turn[-1]["content"] == f"{engine} fork done"
        assert not any(item.get("role") == "tool_result" for item in turn)


def test_fork_skill_appears_in_compact_recovery(tmp_path: Path) -> None:
    _write_fork_skill(tmp_path, "audit", "Review the current change for $ARGUMENTS.\n")
    store, session = _session(tmp_path)
    history: list[ChatMessage] = [{"role": "system", "content": "sys"}]
    for index in range(8):
        history.append({"role": "user", "content": f"old task {index} please keep port 8080"})
        history.append({"role": "assistant", "content": ("detail " * 3000) + f"-{index}"})
    messages = run_user_turn(
        model=ScriptedModel([AgentStep(type="assistant", content="fork review done")]),
        tools=create_default_tool_registry(),
        messages=history,
        user_text="/audit auth",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    event = compact_context(
        messages,
        model=SummaryModel(),
        tools=create_default_tool_registry(),
        cwd=str(tmp_path),
        transcript_path=".microcode/turns.jsonl",
        force=True,
        manual=True,
    )
    rebuilt = str(event.messages[1]["content"])
    assert "已激活的技能" in rebuilt
    assert "audit" in rebuilt
    assert "auth" in rebuilt


def test_fork_activation_survives_session_reload(tmp_path: Path) -> None:
    _write_fork_skill(tmp_path, "audit", "Review the current change for $ARGUMENTS.\n")
    store, session = _session(tmp_path)
    history: list[ChatMessage] = [{"role": "system", "content": "sys"}]
    for index in range(8):
        history.append({"role": "user", "content": f"old task {index} please keep port 8080"})
        history.append({"role": "assistant", "content": ("detail " * 3000) + f"-{index}"})
    run_user_turn(
        model=ScriptedModel([AgentStep(type="assistant", content="fork review done")]),
        tools=create_default_tool_registry(),
        messages=history,
        user_text="/audit auth",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    saved = store.load(session.id)
    assert "audit" in saved.activated_skills
    assert "auth" in saved.activated_skills["audit"]

    reset_activation()
    loaded = store.load(session.id)
    listed = apply_local_command(
        "/skills",
        model=ScriptedModel([]),
        tools=create_default_tool_registry(),
        messages=list(loaded.messages),
        cwd=str(tmp_path),
        session=loaded,
        store=store,
    )
    assert "已激活" in listed.output
    assert "audit" in listed.output

    reset_activation()
    loaded = store.load(session.id)
    bind_session_activation(loaded)
    event = compact_context(
        list(loaded.messages),
        model=SummaryModel(),
        tools=create_default_tool_registry(),
        cwd=str(tmp_path),
        transcript_path=".microcode/turns.jsonl",
        force=True,
        manual=True,
    )
    rebuilt = str(event.messages[1]["content"])
    assert "已激活的技能" in rebuilt
    assert "audit" in rebuilt
    assert "auth" in rebuilt


def test_session_new_clears_activated_skills(tmp_path: Path) -> None:
    _write_fork_skill(tmp_path, "audit", "Review the current change.\n")
    store, session = _session(tmp_path)
    run_user_turn(
        model=ScriptedModel([AgentStep(type="assistant", content="fork review done")]),
        tools=create_default_tool_registry(),
        messages=session.messages,
        user_text="/audit",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    switched = apply_local_command(
        "/session new",
        model=ScriptedModel([]),
        tools=create_default_tool_registry(),
        messages=list(session.messages),
        cwd=str(tmp_path),
        session=session,
        store=store,
        system_prompt="sys",
    )
    assert switched.session is not None
    listed = apply_local_command(
        "/skills",
        model=ScriptedModel([]),
        tools=create_default_tool_registry(),
        messages=list(switched.session.messages),
        cwd=str(tmp_path),
        session=switched.session,
        store=store,
    )
    assert "已激活" not in listed.output
