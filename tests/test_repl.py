from pathlib import Path

from microcode.agent.loop import INTERRUPTED_MESSAGE
from microcode.app.repl import apply_local_command, handle_local_command, run_repl, run_user_turn
from microcode.session.store import SessionStore
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
from microcode.types import AgentStep, ChatMessage, TokenUsage
from microcode.model.usage import UsageLedger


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
                description="echo tool",
                input_schema={"type": "object"},
                validator=lambda value: value,
                run=lambda input_data, _context: ToolResult(
                    ok=True, output=f"echo:{input_data['text']}"
                ),
            )
        ]
    )


def test_handle_local_exit_and_help() -> None:
    assert handle_local_command("/exit") == "exit"
    assert handle_local_command("  /QUIT  ") == "exit"
    assert handle_local_command("/help") == "help"
    assert handle_local_command("/status") == "status"
    assert handle_local_command("/replay") == "replay"
    assert handle_local_command("/replay latest") == "replay"
    assert handle_local_command("/tape") == "tape"
    assert handle_local_command("/tape 5") == "tape"
    assert handle_local_command("/tape path") == "tape"
    assert handle_local_command("/fixture") == "fixture"
    assert handle_local_command("/model") == "model"
    assert handle_local_command("/model mock") == "model"
    assert handle_local_command("/cost") == "cost"
    assert handle_local_command("/session") == "session"
    assert handle_local_command("/sessions") == "sessions"
    assert handle_local_command("/undo") == "undo"
    assert handle_local_command("/redo") == "redo"
    assert handle_local_command("/mode") == "mode"
    assert handle_local_command("/mode read") == "mode"
    assert handle_local_command("/plan") == "plan"
    assert handle_local_command("/plan on") == "plan"
    assert handle_local_command("/plan off") == "plan"
    assert handle_local_command("/checkpoints") == "checkpoints"
    assert handle_local_command("/rewind") == "rewind"
    assert handle_local_command("/rewind cp_1") == "rewind"
    assert handle_local_command("/rewind-preview") == "rewind-preview"
    assert handle_local_command("/rewind-preview cp_1") == "rewind-preview"
    assert handle_local_command("/compact") == "compact"
    assert handle_local_command("/memory") == "memory"
    assert handle_local_command("/memory add Use pytest") == "memory"
    assert handle_local_command("/memory search pytest") == "memory"
    assert handle_local_command("/memory maintain") == "memory"
    assert handle_local_command("/skills") == "skills"
    assert handle_local_command("/mcp") == "mcp"
    assert handle_local_command("/permissions") == "permissions"
    assert handle_local_command("/permissions clear") == "permissions"
    assert handle_local_command("/permissions remove write notes.txt") == "permissions"
    assert handle_local_command("/todos") == "todos"
    assert handle_local_command("/jobs") == "jobs"
    assert handle_local_command("/readiness") == "readiness"
    assert handle_local_command("/init") == "init"
    assert handle_local_command("list files") is None
    assert handle_local_command("/review") is None
    assert handle_local_command("/clear") == "clear"
    assert handle_local_command("/do") == "do"


def test_help_and_status_local_output(tmp_path: Path) -> None:
    tools = _echo_registry()
    help_list = apply_local_command(
        "/help",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert help_list.handled is True
    assert "/status" in help_list.output
    assert "/compact" in help_list.output

    help_status = apply_local_command(
        "/help status",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert "/status" in help_status.output
    assert "/s" in help_status.output
    assert "Snapshot of this chat" in help_status.output
    assert "usage:" in help_status.output

    status = apply_local_command(
        "/status",
        model=ScriptedModel([]),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    assert "tools: 1" in status.output


def test_cli_sync_entry_emits_command_output_before_summary(tmp_path: Path) -> None:
    from microcode.tools import create_default_tool_registry

    (tmp_path / "stream_demo.py").write_text(
        "import time\nprint('stream-one', flush=True)\ntime.sleep(1)\nprint('stream-two', flush=True)\n",
        encoding="utf-8",
    )
    events: list[dict] = []
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "Bash",
                        "input": {"command": "python stream_demo.py", "timeout": 10},
                    }
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )
    messages = run_user_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=[{"role": "system", "content": "sys"}],
        user_text="run stream",
        cwd=str(tmp_path),
        on_event=events.append,
        on_approve=lambda _summary: True,
    )
    outputs = [item.get("text", "") for item in events if item.get("type") == "tool_output"]
    assert any("stream-one" in text for text in outputs)
    tool = next(item for item in messages if item.get("role") == "tool_result")
    assert "exit_code: 0" in str(tool.get("content") or "")
    assert messages[-1]["content"] == "done"


def test_cli_stop_event_uses_unified_status_words(capsys) -> None:
    from microcode.app.main import _print_event

    _print_event({"type": "stop", "reason": "cancelled"})
    err = capsys.readouterr().err
    assert "[stop] Stopped" in err
    assert "cancelled" not in err
    _print_event({"type": "stop", "reason": "error"})
    assert "[stop] Failed" in capsys.readouterr().err
    _print_event({"type": "stop", "reason": "no_tool_calls"})
    assert "[stop] Done" in capsys.readouterr().err
    _print_event({"type": "stop", "reason": "loop_detected"})
    assert "[stop] Failed" in capsys.readouterr().err


def test_run_user_turn_appends_and_keeps_history() -> None:
    model = ScriptedModel(
        [
            AgentStep(type="assistant", content="first"),
            AgentStep(type="assistant", content="second"),
        ]
    )
    messages = [{"role": "system", "content": "sys"}]
    messages = run_user_turn(
        model=model,
        tools=_echo_registry(),
        messages=messages,
        user_text="one",
        cwd=".",
    )
    messages = run_user_turn(
        model=model,
        tools=_echo_registry(),
        messages=messages,
        user_text="two",
        cwd=".",
    )

    assert [message["role"] for message in messages] == [
        "system",
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert messages[1]["content"] == "one"
    assert messages[3]["content"] == "two"
    assert messages[-1]["content"] == "second"
    assert any(item["role"] == "user" and item["content"] == "one" for item in model.seen[1])


def test_repl_stops_on_exit_and_runs_one_turn() -> None:
    model = ScriptedModel([AgentStep(type="assistant", content="hi")])
    lines = iter(["hello", "/exit"])

    messages = run_repl(
        model=model,
        tools=_echo_registry(),
        messages=[{"role": "system", "content": "sys"}],
        cwd=".",
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
    )

    assert model.calls == 1
    assert messages[-1] == {"role": "assistant", "content": "hi"}


class InterruptOnceModel:
    def __init__(self) -> None:
        self.calls = 0
        self.seen: list[list[ChatMessage]] = []

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        self.seen.append(list(messages))
        self.calls += 1
        if self.calls == 1:
            return AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "echo", "input": {"text": "hi"}}],
            )
        return AgentStep(type="assistant", content="continued")


def _interrupt_registry() -> ToolRegistry:
    def run_echo(_input_data: dict, _context) -> ToolResult:
        raise KeyboardInterrupt()

    return ToolRegistry(
        [
            ToolDefinition(
                name="echo",
                description="echo tool",
                input_schema={"type": "object"},
                validator=lambda value: value,
                run=run_echo,
            )
        ]
    )


def test_interrupt_keeps_history_for_next_turn() -> None:
    model = InterruptOnceModel()
    messages = [{"role": "system", "content": "sys"}]
    messages = run_user_turn(
        model=model,
        tools=_interrupt_registry(),
        messages=messages,
        user_text="do it",
        cwd=".",
    )
    assert messages[-1]["content"] == INTERRUPTED_MESSAGE

    messages = run_user_turn(
        model=model,
        tools=_echo_registry(),
        messages=messages,
        user_text="continue",
        cwd=".",
    )
    assert messages[-1]["content"] == "continued"
    assert any(
        item["role"] == "assistant" and item["content"] == INTERRUPTED_MESSAGE
        for item in model.seen[1]
    )


def test_interrupt_saves_session(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    run_user_turn(
        model=InterruptOnceModel(),
        tools=_interrupt_registry(),
        messages=session.messages,
        user_text="do it",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    loaded = store.load(session.id)
    assert loaded.messages[-1]["content"] == INTERRUPTED_MESSAGE
    assert loaded.messages[1]["content"] == "do it"


def test_repl_ctrl_c_at_prompt_stays_in_session() -> None:
    model = ScriptedModel([AgentStep(type="assistant", content="hi")])
    calls = {"n": 0}

    def read_line() -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise KeyboardInterrupt()
        return "/exit\n"

    messages = run_repl(
        model=model,
        tools=_echo_registry(),
        messages=[{"role": "system", "content": "sys"}],
        cwd=".",
        read_line=read_line,
        on_assistant_message=lambda _text: None,
    )
    assert calls["n"] == 2
    assert model.calls == 0
    assert messages[-1]["role"] == "system"


def test_repl_interrupt_during_turn_then_continues() -> None:
    model = InterruptOnceModel()
    lines = iter(["do it", "continue", "/exit"])
    messages = run_repl(
        model=model,
        tools=_interrupt_registry(),
        messages=[{"role": "system", "content": "sys"}],
        cwd=".",
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
    )
    assert model.calls == 2
    assert messages[-1]["content"] == "continued"
    assert any(
        item["role"] == "assistant" and item["content"] == INTERRUPTED_MESSAGE for item in messages
    )


def test_repl_replay_cost_and_model_switch(tmp_path: Path, capsys) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    model = ScriptedModel(
        [AgentStep(type="assistant", content="hi there", usage=TokenUsage(12, 4))]
    )
    lines = iter(["hello", "/cost", "/replay", "/model mock", "/model", "/exit"])

    run_repl(
        model=model,
        tools=_echo_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        read_line=lambda: next(lines) + "\n",
        session=session,
        store=store,
        on_assistant_message=lambda _text: None,
        usage=UsageLedger(),
    )

    err = capsys.readouterr().err
    assert "model calls: 1" in err
    assert "input tokens: 12" in err
    assert "[1] you" in err
    assert "hello" in err
    assert "hi there" in err
    assert "Switched to offline mock" in err
    assert "offline mock (not a live network model)" in err
    loaded = store.load(session.id)
    assert loaded.model_name == "mock"
    assert loaded.usage["calls"] == 1


class RecordingModel:
    def __init__(self) -> None:
        self.calls = 0
        self.seen: list[str] = []

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        self.calls += 1
        for message in reversed(messages):
            if message.get("role") == "user":
                self.seen.append(str(message.get("content") or ""))
                break
        return AgentStep(type="assistant", content="ok")


def _write_project_command(root: Path, name: str, body: str) -> None:
    path = root / ".microcode" / "commands" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def _strip_current_date(text: str) -> str:
    return text.split("\n\nCurrent date: ", 1)[0]


def test_repl_prompt_command_sends_constructed_text_not_shortcut(tmp_path: Path) -> None:
    from microcode.tools import create_default_tool_registry

    _write_project_command(tmp_path, "scan.md", "/ls\n")
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    model = RecordingModel()
    lines = iter(["/scan", "/exit"])

    run_repl(
        model=model,
        tools=create_default_tool_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
    )

    assert model.calls >= 1
    assert model.seen[0].startswith("/ls\n\nCurrent date: ")
    assert _strip_current_date(model.seen[0]) == "/ls"
    loaded = store.load(session.id)
    assert any(message.get("role") == "user" and message.get("content") == "/ls" for message in loaded.messages)


def test_repl_plan_task_that_looks_like_shortcut_goes_to_model(tmp_path: Path) -> None:
    from microcode.tools import create_default_tool_registry

    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    model = RecordingModel()
    lines = iter(["/plan /ls", "/exit"])

    run_repl(
        model=model,
        tools=create_default_tool_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
    )

    assert model.calls >= 1
    assert model.seen[0].startswith("/ls\n\nCurrent date: ")
    assert _strip_current_date(model.seen[0]) == "/ls"
    loaded = store.load(session.id)
    assert loaded.plan_only is True
    assert any(message.get("role") == "user" and message.get("content") == "/ls" for message in loaded.messages)


def test_repl_prompt_command_expands_only_once(tmp_path: Path) -> None:
    from microcode.tools import create_default_tool_registry

    _write_project_command(tmp_path, "wrap.md", "/review extra\n")
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    model = RecordingModel()
    lines = iter(["/wrap", "/exit"])

    run_repl(
        model=model,
        tools=create_default_tool_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
    )

    assert model.calls >= 1
    assert model.seen[0].startswith("/review extra\n\nCurrent date: ")
    assert _strip_current_date(model.seen[0]) == "/review extra"
    loaded = store.load(session.id)
    assert any(
        message.get("role") == "user" and message.get("content") == "/review extra"
        for message in loaded.messages
    )


def test_repl_plan_task_keeps_prompt_command_text(tmp_path: Path) -> None:
    from microcode.tools import create_default_tool_registry

    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    model = RecordingModel()
    lines = iter(["/plan /review extra", "/exit"])

    run_repl(
        model=model,
        tools=create_default_tool_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
    )

    assert model.calls >= 1
    assert model.seen[0].startswith("/review extra\n\nCurrent date: ")
    assert _strip_current_date(model.seen[0]) == "/review extra"
    loaded = store.load(session.id)
    assert loaded.plan_only is True
    assert any(
        message.get("role") == "user" and message.get("content") == "/review extra"
        for message in loaded.messages
    )


def test_repl_plan_command_views_and_toggles(tmp_path: Path, capsys) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    lines = iter(["/plan", "/plan on", "/plan", "/plan off", "/exit"])
    run_repl(
        model=ScriptedModel([]),
        tools=_echo_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        read_line=lambda: next(lines) + "\n",
        on_assistant_message=lambda _text: None,
    )
    err = capsys.readouterr().err
    assert "plan-only: off" in err
    assert "plan-only: on" in err
    assert store.load(session.id).plan_only is False


def test_legacy_run_command_call_replays_as_bash(tmp_path: Path) -> None:
    from microcode.hooks.invoke import invoke_tool
    from microcode.tools import create_default_tool_registry
    from microcode.tools.registry import ToolContext

    tools = create_default_tool_registry()
    assert tools.find("run_command") is None
    result = invoke_tool(
        tools,
        "run_command",
        {"command": "echo hi && echo bye"},
        ToolContext(cwd=str(tmp_path), permission_mode="yes"),
    )
    assert result.ok
    assert "hi" in result.output
    assert "bye" in result.output


def test_graph_and_loop_run_the_same_bash_chain(tmp_path: Path, monkeypatch) -> None:
    from microcode.agent.loop import run_agent_turn
    from microcode.tools import create_default_tool_registry

    outputs: dict[str, str] = {}
    for engine in ("graph", "loop"):
        monkeypatch.setenv("MICROCODE_AGENT_ENGINE", engine)
        model = ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "Bash",
                            "input": {"command": "echo hi && echo bye"},
                        }
                    ],
                ),
                AgentStep(type="assistant", content="done"),
            ]
        )
        messages = run_agent_turn(
            model=model,
            tools=create_default_tool_registry(),
            messages=[{"role": "user", "content": "run"}],
            cwd=str(tmp_path),
            permission_mode="yes",
            engine=engine,
        )
        tool = next(item for item in messages if item.get("role") == "tool_result")
        outputs[engine] = str(tool.get("content") or "")
        assert "hi" in outputs[engine]
        assert "bye" in outputs[engine]
        assert "exit_code: 0" in outputs[engine]
    assert ("hi" in outputs["graph"]) == ("hi" in outputs["loop"])
    assert ("bye" in outputs["graph"]) == ("bye" in outputs["loop"])
