from __future__ import annotations

import asyncio
import json
import os
import platform
from datetime import date
from pathlib import Path

from microcode.agent import date_context
from microcode.agent.date_context import (
    format_current_date,
    strip_current_date,
    with_current_date,
)
from microcode.agent.loop import run_agent_turn
from microcode.agent.prompt import (
    PRIORITY_ENVIRONMENT,
    PRIORITY_PLAN_MODE,
    build_prompt_modules,
    build_system_prompt,
)
from microcode.app.repl import apply_local_command, arun_user_turn, run_user_turn
from microcode.session.store import SessionStore
from microcode.tools.registry import ToolRegistry
from microcode.types import AgentStep


class CaptureModel:
    def __init__(self) -> None:
        self.requests: list[list[dict]] = []

    def next(self, messages, on_text_delta=None) -> AgentStep:
        self.requests.append([dict(message) for message in messages])
        return AgentStep(type="assistant", content="ok")

    def last_system(self) -> str:
        for message in self.requests[-1]:
            if message.get("role") == "system":
                return str(message.get("content") or "")
        return ""

    def last_user(self) -> str:
        for message in reversed(self.requests[-1]):
            if message.get("role") == "user":
                return str(message.get("content") or "")
        return ""


def _session(tmp_path: Path, *, plan_only: bool = False):
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "old"}])
    session.plan_only = plan_only
    store.save(session)
    return store, session


def test_environment_module_is_ordered_and_stable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    messy = str(workspace / "nested" / "..")
    base = build_system_prompt("base prompt", messy, instructions="", init_text="", memory="")
    again = build_system_prompt("base prompt", messy, instructions="", init_text="", memory="")
    assert base == again

    modules = build_prompt_modules(
        "base prompt",
        messy,
        instructions="RULE",
        init_text="",
        memory="",
        plan_only=False,
    )
    names = [module.name for module in modules]
    assert names[:3] == ["base", "environment", "custom-instructions"]
    environment = next(module for module in modules if module.name == "environment")
    assert environment.priority == PRIORITY_ENVIRONMENT == 20
    assert "# Environment" in environment.content
    assert f"Working directory: {os.path.abspath(messy)}" in environment.content
    assert f"Operating system: {platform.system()}" in environment.content
    expected_shell = "cmd.exe" if os.name == "nt" else "/bin/sh"
    assert f"Default shell: {expected_shell}" in environment.content
    assert "Current date" not in environment.content
    assert "2026" not in environment.content


def test_plan_mode_module_only_when_enabled(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    normal = build_prompt_modules(
        "base prompt",
        str(tmp_path),
        instructions="RULE",
        init_text="",
        memory="",
        plan_only=False,
    )
    planned = build_prompt_modules(
        "base prompt",
        str(tmp_path),
        instructions="RULE",
        init_text="",
        memory="",
        plan_only=True,
    )
    assert "plan-mode" not in [module.name for module in normal]
    names = [module.name for module in planned]
    assert names.index("environment") < names.index("plan-mode") < names.index(
        "custom-instructions"
    )
    plan_module = next(module for module in planned if module.name == "plan-mode")
    assert plan_module.priority == PRIORITY_PLAN_MODE == 70
    assert "read-only" in plan_module.content
    assert "blocked" in plan_module.content

    prompt = build_system_prompt(
        "base prompt",
        str(tmp_path),
        instructions="RULE",
        init_text="",
        memory="",
        plan_only=True,
    )
    assert "# Plan mode" in prompt
    assert "Current date" not in prompt
    assert "# Plan mode" not in build_system_prompt(
        "base prompt",
        str(tmp_path),
        instructions="RULE",
        init_text="",
        memory="",
        plan_only=False,
    )


def test_plan_mode_prompt_follows_session_toggle_in_sync_and_async_turns(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    store, session = _session(tmp_path, plan_only=True)
    model = CaptureModel()
    tools = ToolRegistry([])
    run_user_turn(
        model=model,
        tools=tools,
        messages=session.messages,
        user_text="plan it",
        cwd=str(tmp_path),
        session=session,
        store=store,
        system_prompt="base prompt",
    )
    assert "# Environment" in model.last_system()
    assert "# Plan mode" in model.last_system()

    loaded = store.load(session.id)
    apply_local_command(
        "/plan off",
        model=model,
        tools=tools,
        messages=loaded.messages,
        cwd=str(tmp_path),
        session=loaded,
        store=store,
    )
    loaded = store.load(session.id)
    assert loaded.plan_only is False
    run_user_turn(
        model=model,
        tools=tools,
        messages=loaded.messages,
        user_text="do it",
        cwd=str(tmp_path),
        session=loaded,
        store=store,
        system_prompt="base prompt",
    )
    assert "# Plan mode" not in model.last_system()

    async_dir = tmp_path / "async"
    async_dir.mkdir()
    async_store, async_session = _session(async_dir, plan_only=True)
    async_model = CaptureModel()
    asyncio.run(
        arun_user_turn(
            model=async_model,
            tools=tools,
            messages=async_session.messages,
            user_text="plan async",
            cwd=str(tmp_path),
            session=async_session,
            store=async_store,
            system_prompt="base prompt",
        )
    )
    assert "# Plan mode" in async_model.last_system()


def test_with_current_date_copies_last_user_only(monkeypatch) -> None:
    monkeypatch.setattr(date_context, "current_date", lambda: date(2026, 12, 29))
    original = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": "latest"},
    ]
    updated = with_current_date(original)
    assert updated is not original
    assert updated[0] == original[0]
    assert updated[1] == original[1]
    assert updated[2] == original[2]
    assert updated[3]["content"] == "latest\n\nCurrent date: 2026-12-29 (Tuesday)"
    assert original[3]["content"] == "latest"
    assert format_current_date(date(2026, 12, 29)) == "Current date: 2026-12-29 (Tuesday)"
    assert with_current_date([{"role": "assistant", "content": "x"}]) == [
        {"role": "assistant", "content": "x"}
    ]
    assert strip_current_date(updated[3]["content"]) == "latest"
    assert strip_current_date("plain text") == "plain text"


def test_date_is_request_only_and_prompt_is_stable_across_days(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    monkeypatch.setenv("MICROCODE_TURN_TAPE", "1")
    store, session = _session(tmp_path)
    model = CaptureModel()
    events: list[dict] = []
    tools = ToolRegistry([])

    monkeypatch.setattr(date_context, "current_date", lambda: date(2026, 12, 29))
    run_user_turn(
        model=model,
        tools=tools,
        messages=session.messages,
        user_text="first",
        cwd=str(tmp_path),
        session=session,
        store=store,
        system_prompt="base prompt",
        on_event=events.append,
    )
    loaded = store.load(session.id)
    monkeypatch.setattr(date_context, "current_date", lambda: date(2026, 12, 30))
    run_user_turn(
        model=model,
        tools=tools,
        messages=loaded.messages,
        user_text="second",
        cwd=str(tmp_path),
        session=session,
        store=store,
        system_prompt="base prompt",
        on_event=events.append,
    )

    first_request, second_request = model.requests
    assert [m["content"] for m in first_request if m["role"] == "user"] == [
        "first\n\nCurrent date: 2026-12-29 (Tuesday)"
    ]
    assert [m["content"] for m in second_request if m["role"] == "user"] == [
        "first",
        "second\n\nCurrent date: 2026-12-30 (Wednesday)",
    ]
    assert all("Current date" not in str(m["content"]) for m in first_request if m["role"] == "system")
    assert all("Current date" not in str(m["content"]) for m in second_request if m["role"] == "system")
    assert first_request[0]["content"] == second_request[0]["content"]

    stored = store.load(session.id)
    assert [m["content"] for m in stored.messages if m["role"] == "user"] == ["first", "second"]
    assert all("Current date" not in str(m["content"]) for m in stored.messages)
    assert [event["text"] for event in events if event["type"] == "user_message"] == [
        "first",
        "second",
    ]
    tape_file = tmp_path / ".microcode" / "turns.jsonl"
    tape_records = [
        json.loads(line)
        for line in tape_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [record["text"] for record in tape_records if record.get("kind") == "user"] == [
        "first",
        "second",
    ]
    assert all(
        "Current date" not in json.dumps(record, ensure_ascii=False)
        for record in tape_records
    )
    from microcode.tui.app import transcript_from_messages

    ui_users = [
        entry.body
        for entry in transcript_from_messages(stored.messages)
        if entry.kind == "user"
    ]
    assert ui_users == ["first", "second"]


def test_cli_resume_keeps_plan_mode_in_system_prompt(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    from microcode.app.main import main

    monkeypatch.chdir(tmp_path)
    store, session = _session(tmp_path, plan_only=True)
    code = main(
        [
            "--cwd",
            str(tmp_path),
            "--resume",
            session.id,
            "--once",
            "--mock",
            "--yes",
            "--no-tui",
            "resume while planning",
        ]
    )
    capsys.readouterr()
    assert code == 0
    resumed = store.load(session.id)
    assert resumed.plan_only is True
    system_text = str(resumed.messages[0].get("content") or "")
    assert "# Environment" in system_text
    assert "# Plan mode" in system_text
    assert all(
        "Current date" not in str(message.get("content") or "")
        for message in resumed.messages
    )


def test_graph_and_loop_inject_same_date_without_polluting_history(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    monkeypatch.setattr(date_context, "current_date", lambda: date(2026, 12, 29))
    for engine in ("graph", "loop"):
        cwd = tmp_path / engine
        cwd.mkdir()
        model = CaptureModel()
        history = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hello"},
        ]
        result = run_agent_turn(
            model=model,
            tools=ToolRegistry([]),
            messages=history,
            cwd=str(cwd),
            engine=engine,
        )
        assert model.last_user() == "hello\n\nCurrent date: 2026-12-29 (Tuesday)"
        assert model.last_system() == "sys"
        assert history[1]["content"] == "hello"
        assert any(message.get("role") == "user" and message.get("content") == "hello" for message in result)
