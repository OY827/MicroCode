from microcode.model.mock import MockModelAdapter
from microcode.app.repl import apply_local_command
from microcode.tools.registry import ToolRegistry
from microcode.tui.app import _bind_prompts, _run_turn, should_use_tui, submit_line, transcript_from_messages
from microcode.tui.chrome import render_banner, render_permission_prompt
from microcode.tui.commands import matching_slash_commands
from microcode.tui.input_parser import KeyEvent, TextEvent, parse_input_chunk
from microcode.tui.keys import handle_event
from microcode.tui.screen import is_dumb_terminal
from microcode.tui.state import PendingPrompt, ScreenState, TuiContext
from microcode.tui.transcript import render_transcript
from microcode.tui.types import TranscriptEntry


def _ctx() -> TuiContext:
    return TuiContext(
        model=MockModelAdapter(),
        tools=ToolRegistry([]),
        messages=[{"role": "system", "content": "sys"}],
        cwd=".",
    )


def test_parse_enter_backspace_and_arrows() -> None:
    parsed = parse_input_chunk("ab\x7f")
    kinds = [(type(event).__name__, getattr(event, "name", getattr(event, "text", ""))) for event in parsed.events]
    assert ("TextEvent", "a") in kinds
    assert ("TextEvent", "b") in kinds
    assert ("KeyEvent", "backspace") in kinds
    assert parse_input_chunk("\r").events[0].name == "return"

    arrows = parse_input_chunk("\x1b[A\x1b[B\x1b[C\x1b[D")
    assert [event.name for event in arrows.events] == ["up", "down", "right", "left"]


def test_parse_ctrl_c() -> None:
    parsed = parse_input_chunk("\x03")
    assert parsed.events == [KeyEvent(name="c", ctrl=True, meta=False)]


def test_parse_incomplete_escape_is_held() -> None:
    parsed = parse_input_chunk("\x1b[")
    assert parsed.events == []
    assert parsed.rest == "\x1b["


def test_render_banner_includes_model_and_cwd() -> None:
    rendered = render_banner(
        model="gpt-test",
        cwd="/tmp/demo",
        session_id="abc12345",
        mode="ask",
        message_count=4,
        width=80,
    )
    assert "MicroCode" in rendered
    assert "gpt-test" in rendered
    assert "/tmp/demo" in rendered
    assert "ask" in rendered


def test_render_transcript_shows_tool_and_hides_collapsed_body() -> None:
    entries = [
        TranscriptEntry(id=1, kind="user", body="hi"),
        TranscriptEntry(
            id=2,
            kind="tool",
            body="full output here",
            tool_name="read_file",
            status="success",
            collapsed=True,
            collapsed_summary="short summary",
        ),
    ]
    rendered = render_transcript(entries, scroll_offset=0, width=80, height=8)
    assert "read_file" in rendered
    assert "short summary" in rendered
    assert "full output here" not in rendered


def test_render_permission_prompt_lists_choices() -> None:
    rendered = render_permission_prompt(
        PendingPrompt(kind="approve", summary="Need approval for notes.txt"),
        width=80,
    )
    assert "Need approval for notes.txt" in rendered
    assert "[y] yes once" in rendered
    assert "[s] session" in rendered


def test_tui_approval_summary_has_path_counts_reason_and_full_diff_without_delay() -> None:
    import threading
    import time

    preview = "--- a/notes.md\n+++ b/notes.md\n@@ -1 +1 @@\n-old\n+hello"
    state = ScreenState(
        last_user_request="tighten the greeting",
        active_tool_name="write_file",
        active_tool_input={"reason": "keep greeting accurate"},
    )
    _on_approve, _on_ask, on_revise = _bind_prompts(state, lambda: None, cwd=".")
    result: dict = {}
    worker = threading.Thread(
        target=lambda: result.setdefault("decision", on_revise("notes.md", "hello\n", preview))
    )
    worker.start()
    for _ in range(500):
        if state.pending is not None:
            break
        time.sleep(0.01)
    assert state.pending is not None
    first_line = state.pending.summary.splitlines()[0]
    assert first_line.startswith("Write notes.md? +1 -1")
    assert "keep greeting accurate" in first_line
    assert "-old" in state.pending.summary and "+hello" in state.pending.summary
    rendered = render_permission_prompt(state.pending, width=80)
    assert "notes.md" in rendered and "keep greeting accurate" in rendered
    state.resolve_approval("yes")
    worker.join(2)
    assert not worker.is_alive()
    assert result["decision"].allow is True

    fallback = ScreenState(
        last_user_request="please update the greeting",
        active_tool_name="write_file",
        active_tool_input={},
    )
    _on_approve, _on_ask, fallback_revise = _bind_prompts(fallback, lambda: None, cwd=".")
    fallback_result: dict = {}
    worker = threading.Thread(
        target=lambda: fallback_result.setdefault(
            "decision", fallback_revise("notes.md", "hello\n", preview)
        )
    )
    worker.start()
    for _ in range(500):
        if fallback.pending is not None:
            break
        time.sleep(0.01)
    assert fallback.pending is not None
    assert "please update the greeting" in fallback.pending.summary.splitlines()[0]
    fallback.resolve_approval("no")
    worker.join(2)
    assert fallback_result["decision"].allow is False


def test_matching_slash_commands_filters_prefix() -> None:
    names = [command.name for command in matching_slash_commands("/he")]
    assert "/help" in names
    alias_names = [command.name for command in matching_slash_commands("/h")]
    assert alias_names == ["/help", "/hooks"]
    assert matching_slash_commands("/help extra") == []
    assert matching_slash_commands("help") == []
    assert len(matching_slash_commands("/")) <= 8


def test_handle_event_types_and_submits_help() -> None:
    state = ScreenState()
    submitted: list[str] = []

    def submit(text: str) -> bool:
        submitted.append(text)
        return False

    handle_event(state, TextEvent(text="/help", ctrl=False, meta=False), submit, width=80, height=10)
    assert state.input == "/help"
    handle_event(
        state,
        KeyEvent(name="return", ctrl=False, meta=False),
        submit,
        width=80,
        height=10,
    )
    assert submitted == ["/help"]
    assert state.input == ""


def test_handle_event_prefix_completes_slash_command() -> None:
    state = ScreenState(input="/he", cursor_offset=3)
    submitted: list[str] = []
    handle_event(
        state,
        KeyEvent(name="return", ctrl=False, meta=False),
        lambda text: submitted.append(text) or False,
        width=80,
        height=10,
    )
    assert state.input == "/help"
    assert submitted == []


def test_handle_event_ctrl_c_exits() -> None:
    state = ScreenState()
    assert handle_event(
        state,
        KeyEvent(name="c", ctrl=True, meta=False),
        lambda _text: False,
        width=80,
        height=10,
    )


def test_handle_event_ctrl_c_cancels_busy_turn() -> None:
    state = ScreenState()
    cancelled: list[str] = []
    state.is_busy = True
    state.cancel_turn = lambda: cancelled.append("cancel")
    assert (
        handle_event(
            state,
            KeyEvent(name="c", ctrl=True, meta=False),
            lambda _text: False,
            width=80,
            height=10,
        )
        is False
    )
    assert cancelled == ["cancel"]


def test_tui_tool_status_words_and_footer_use_unified_vocabulary() -> None:
    from microcode.tui.chrome import render_footer

    for status, word in (
        ("running", "Running"),
        ("success", "Done"),
        ("error", "Failed"),
        ("stopped", "Stopped"),
        ("waiting", "Waiting"),
    ):
        rendered = render_transcript(
            [TranscriptEntry(id=1, kind="tool", body="out", tool_name="Bash", status=status)],
            width=80,
            height=4,
        )
        assert word in rendered
    assert "Working" in render_footer("Working", width=80)
    assert "Stopped" in render_footer("Stopped", width=80)


def test_tui_stop_event_loop_detected_shows_failed() -> None:
    from microcode.tui.app import _tool_callbacks

    state = ScreenState()
    callbacks = _tool_callbacks(state, lambda: None)
    callbacks["on_event"]({"type": "stop", "reason": "loop_detected"})
    assert state.status == "Failed"


def test_should_use_tui_skips_once_and_pipes(monkeypatch) -> None:
    assert should_use_tui(once=True) is False
    assert should_use_tui(once=False, force=False) is False
    monkeypatch.setattr("microcode.tui.app.sys.stdin.isatty", lambda: False)
    monkeypatch.setattr("microcode.tui.app.sys.stdout.isatty", lambda: True)
    assert should_use_tui(once=False, force=None) is False


def test_is_dumb_terminal_false_on_windows_with_empty_term(monkeypatch) -> None:
    monkeypatch.setattr("microcode.tui.screen.sys.platform", "win32")
    monkeypatch.setattr("microcode.tui.screen.sys.stdout.isatty", lambda: True)
    monkeypatch.delenv("TERM", raising=False)
    assert is_dumb_terminal() is False


def test_is_dumb_terminal_true_when_piped(monkeypatch) -> None:
    monkeypatch.setattr("microcode.tui.screen.sys.stdout.isatty", lambda: False)
    assert is_dumb_terminal() is True


def test_transcript_from_messages_maps_roles() -> None:
    entries = transcript_from_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello"},
            {
                "role": "tool_result",
                "toolName": "read_file",
                "content": "file body",
                "isError": False,
            },
        ]
    )
    assert [entry.kind for entry in entries] == ["user", "assistant", "tool"]
    assert entries[2].collapsed is True
    assert entries[2].tool_name == "read_file"


def test_submit_line_help_and_collapse() -> None:
    ctx = _ctx()
    state = ScreenState()
    assert submit_line(ctx, state, "/help", lambda: None) is False
    assert any(entry.kind == "user" and entry.body == "/help" for entry in state.transcript)
    assert any("/exit" in entry.body for entry in state.transcript if entry.kind == "assistant")

    state.push("tool", "full output here", tool_name="read_file", status="success")
    assert submit_line(ctx, state, "/collapse", lambda: None) is False
    tools = [entry for entry in state.transcript if entry.kind == "tool"]
    assert tools[-1].collapsed is True


def test_tui_events_show_thinking_text_and_tools(tmp_path) -> None:
    from microcode.tools.registry import ToolDefinition, ToolResult
    from microcode.types import AgentStep

    class ThinkingThenList:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            self.calls += 1
            if self.calls == 1:
                if on_thinking_delta is not None:
                    on_thinking_delta("look first")
                if on_text_delta is not None:
                    on_text_delta("listing")
                return AgentStep(
                    type="tool_calls",
                    content="listing",
                    calls=[{"id": "1", "toolName": "list_files", "input": {}}],
                    thinking=[{"type": "thinking", "thinking": "look first"}],
                )
            if on_text_delta is not None:
                on_text_delta("done")
            return AgentStep(type="assistant", content="done")

    tools = ToolRegistry(
        [
            ToolDefinition(
                name="list_files",
                description="list",
                input_schema={"type": "object", "properties": {}},
                validator=lambda value: value,
                run=lambda _value, _context: ToolResult(ok=True, output="microcode"),
            )
        ]
    )
    ctx = TuiContext(
        model=ThinkingThenList(),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    state = ScreenState()
    state.push("user", "list files")
    _run_turn(ctx, state, "list files", lambda: None)
    bodies = [entry.body for entry in state.transcript]
    kinds = [entry.kind for entry in state.transcript]
    assert any(entry.kind == "progress" and "thinking: look first" in entry.body for entry in state.transcript)
    assert any(entry.kind == "assistant" and "listing" in entry.body for entry in state.transcript) or any(
        "listing" in body for body in bodies
    )
    assert any(entry.kind == "tool" and entry.tool_name == "list_files" for entry in state.transcript)
    assert "tool" in kinds
    assert any(entry.kind == "assistant" and "done" in entry.body for entry in state.transcript)


def test_tui_shows_command_output_before_final_summary(tmp_path) -> None:
    from microcode.session.store import SessionStore
    from microcode.tools import create_default_tool_registry
    from microcode.types import AgentStep

    (tmp_path / "stream_demo.py").write_text(
        "import time\nprint('stream-one', flush=True)\ntime.sleep(1)\nprint('stream-two', flush=True)\n",
        encoding="utf-8",
    )

    class RunStream:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            self.calls += 1
            if self.calls == 1:
                return AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "Bash",
                            "input": {"command": "python stream_demo.py", "timeout": 10},
                        }
                    ],
                )
            return AgentStep(type="assistant", content="done")

    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    session.permission_mode = "yes"
    store.save(session)
    ctx = TuiContext(
        model=RunStream(),
        tools=create_default_tool_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    state = ScreenState()
    seen: list[str] = []

    def rerender() -> None:
        tool = next((entry for entry in state.transcript if entry.kind == "tool"), None)
        if tool is not None:
            seen.append(tool.body)

    _run_turn(ctx, state, "run stream", rerender)
    assert any("stream-one" in body and "exit_code" not in body for body in seen)
    tool = next(entry for entry in state.transcript if entry.kind == "tool")
    assert "exit_code: 0" in tool.body
    assert "stream-two" in tool.body


def test_submit_line_plan_toggles_session(tmp_path) -> None:
    from microcode.session.store import SessionStore

    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    ctx = TuiContext(
        model=MockModelAdapter(),
        tools=ToolRegistry([]),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    state = ScreenState()
    assert submit_line(ctx, state, "/plan on", lambda: None) is False
    assert any("plan-only: on" in entry.body for entry in state.transcript)
    assert store.load(session.id).plan_only is True
    assert submit_line(ctx, state, "/plan", lambda: None) is False
    assert submit_line(ctx, state, "/plan off", lambda: None) is False
    assert store.load(session.id).plan_only is False


def _wait_until_idle(state: ScreenState) -> None:
    import time

    deadline = time.time() + 5
    while state.is_busy and time.time() < deadline:
        time.sleep(0.05)
    assert state.is_busy is False


def test_tui_prompt_and_plan_task_match_constructed_user_text(tmp_path) -> None:
    from microcode.commands.catalog import bind_commands
    from microcode.session.store import SessionStore
    from microcode.tools import create_default_tool_registry
    from microcode.types import AgentStep

    command_dir = tmp_path / ".microcode" / "commands"
    command_dir.mkdir(parents=True)
    (command_dir / "scan.md").write_text("/ls\n", encoding="utf-8")
    (command_dir / "wrap.md").write_text("/review extra\n", encoding="utf-8")
    bind_commands(str(tmp_path))

    class RecordingModel:
        def __init__(self) -> None:
            self.seen: list[str] = []

        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            for message in reversed(messages):
                if message.get("role") == "user":
                    self.seen.append(str(message.get("content") or ""))
                    break
            return AgentStep(type="assistant", content="ok")

    def run_line(text: str) -> tuple[RecordingModel, object]:
        store = SessionStore(tmp_path)
        session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
        store.save(session)
        model = RecordingModel()
        ctx = TuiContext(
            model=model,
            tools=create_default_tool_registry(),
            messages=session.messages,
            cwd=str(tmp_path),
            session=session,
            store=store,
        )
        state = ScreenState()
        assert submit_line(ctx, state, text, lambda: None) is False
        _wait_until_idle(state)
        return model, store.load(session.id)

    scan_model, scan_session = run_line("/scan")
    assert scan_model.seen[0].startswith("/ls\n\nCurrent date: ")
    assert scan_model.seen[0].split("\n\nCurrent date: ", 1)[0] == "/ls"
    assert any(message.get("content") == "/ls" for message in scan_session.messages)

    wrap_model, wrap_session = run_line("/wrap")
    assert wrap_model.seen[0].startswith("/review extra\n\nCurrent date: ")
    assert wrap_model.seen[0].split("\n\nCurrent date: ", 1)[0] == "/review extra"
    assert any(message.get("content") == "/review extra" for message in wrap_session.messages)

    plan_model, plan_session = run_line("/plan /ls")
    assert plan_model.seen[0].startswith("/ls\n\nCurrent date: ")
    assert plan_model.seen[0].split("\n\nCurrent date: ", 1)[0] == "/ls"
    assert plan_session.plan_only is True
    assert any(message.get("content") == "/ls" for message in plan_session.messages)

    review_model, review_session = run_line("/plan /review extra")
    assert review_model.seen[0].startswith("/review extra\n\nCurrent date: ")
    assert review_model.seen[0].split("\n\nCurrent date: ", 1)[0] == "/review extra"
    assert review_session.plan_only is True
    assert any(message.get("content") == "/review extra" for message in review_session.messages)


def test_submit_line_exit() -> None:
    ctx = _ctx()
    state = ScreenState()
    assert submit_line(ctx, state, "/exit", lambda: None) is True


def test_tui_defined_agent_returns_summary(tmp_path) -> None:
    from microcode.tools import create_default_tool_registry
    from microcode.tools.registry import ToolContext
    from microcode.types import AgentStep

    class ExploreThenAnswer:
        def next(self, messages, on_text_delta=None, on_thinking_delta=None) -> AgentStep:
            if any(item.get("role") == "tool_result" and item.get("toolName") == "Agent" for item in messages):
                return AgentStep(type="assistant", content="tui parent done")
            if any(item.get("role") == "tool_result" and item.get("toolName") == "ToolSearch" for item in messages):
                return AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "2",
                            "toolName": "Agent",
                            "input": {
                                "description": "search",
                                "prompt": "look",
                                "subagent_type": "explore",
                            },
                        }
                    ],
                )
            if messages and messages[-1].get("role") == "user" and "discover-agent" in str(messages[-1].get("content")):
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "1", "toolName": "ToolSearch", "input": {"query": "select:Agent"}}],
                )
            return AgentStep(type="assistant", content="found notes")

    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    tools = create_default_tool_registry()
    ctx = TuiContext(
        model=ExploreThenAnswer(),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    state = ScreenState()
    _run_turn(ctx, state, "discover-agent explore look", lambda: None)
    assert any(entry.kind == "assistant" and "tui parent done" in entry.body for entry in state.transcript)
    assert any(
        item.get("role") == "tool_result" and "found notes" in str(item.get("content") or "")
        for item in ctx.messages
    )


def test_tui_worktree_agent_returns_cleanup_summary(tmp_path) -> None:
    import subprocess

    from microcode.tools import create_default_tool_registry

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "microcode@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "MicroCode"], cwd=tmp_path, check=True)
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(".microcode/\n", encoding="utf-8")
    subprocess.run(["git", "add", "notes.txt", ".gitignore"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    tools = create_default_tool_registry()
    ctx = TuiContext(
        model=MockModelAdapter(),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    state = ScreenState()
    _run_turn(ctx, state, "discover-agent-worktree explore look", lambda: None)
    joined = "\n".join(str(item.get("content") or "") for item in ctx.messages)
    assert "Worktree cleaned up." in joined
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "hello\n"


def test_apply_local_command_help_and_unknown_passthrough() -> None:
    result = apply_local_command(
        "/help",
        model=MockModelAdapter(),
        tools=ToolRegistry([]),
        messages=[{"role": "system", "content": "sys"}],
        cwd=".",
    )
    assert result.handled is True
    assert "/status" in result.output
    skipped = apply_local_command(
        "please list files",
        model=MockModelAdapter(),
        tools=ToolRegistry([]),
        messages=[{"role": "system", "content": "sys"}],
        cwd=".",
    )
    assert skipped.handled is False


def test_tui_team_create_spawn_and_send_message(tmp_path) -> None:
    import subprocess

    from microcode.teams.manager import get_team_manager, reset_team_managers
    from microcode.tools import create_default_tool_registry
    from microcode.worktree.manager import reset_managers

    reset_team_managers()
    reset_managers()
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "microcode@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "MicroCode"], cwd=tmp_path, check=True)
    (tmp_path / "server.py").write_text("print('main')\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(".microcode/\n", encoding="utf-8")
    subprocess.run(["git", "add", "server.py", ".gitignore"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    tools = create_default_tool_registry(str(tmp_path))
    ctx = TuiContext(
        model=MockModelAdapter(),
        tools=tools,
        messages=[{"role": "system", "content": "sys"}],
        cwd=str(tmp_path),
    )
    state = ScreenState()
    _run_turn(ctx, state, "discover-team crew alice", lambda: None)
    joined = "\n".join(str(item.get("content") or "") for item in ctx.messages)
    assert "TeamCreate" in joined or "crew" in joined
    assert "alice" in joined
    get_team_manager(tmp_path).wait_until_idle("alice")
    _run_turn(ctx, state, "send-team alice hello", lambda: None)
    sent = "\n".join(str(item.get("content") or "") for item in ctx.messages)
    assert "SendMessage" in sent or "delivered" in sent or "Team message sent" in sent
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    reset_team_managers()
    reset_managers()
