import asyncio
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from microcode.agent.loop import run_agent_turn
from microcode.app import main as app_main
from microcode.app.repl import apply_local_command
from microcode.model.mock import MockModelAdapter
from microcode.session.graph_store import load_thread_messages
from microcode.session.resume import PAUSE_HOURS, format_pause_notice, resume_session
from microcode.session.store import Session, SessionStore, display_title, human_size
from microcode.session.switch import format_session_candidates
from microcode.session.writer import open_connection
from microcode.tools.registry import ToolRegistry
from microcode.tui.app import submit_line
from microcode.tui.chrome import render_resume_selector
from microcode.tui.keys import handle_event
from microcode.tui.input_parser import KeyEvent, TextEvent
from microcode.tui.state import (
    ScreenState,
    SessionState,
    TuiContext,
    filtered_resume_sessions,
)
from microcode.types import AgentStep


class _Answer:
    def next(self, messages, on_text_delta=None) -> AgentStep:
        return AgentStep(type="assistant", content="answer")


def _local(text: str, tmp_path: Path, session, store):
    return apply_local_command(
        text,
        model=MockModelAdapter(),
        tools=ToolRegistry([]),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        system_prompt="sys",
    )


def test_session_listing_truncates_title_and_formats_metadata(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    long_title = "A" * 70
    session = store.create(
        str(tmp_path),
        [{"role": "user", "content": long_title}],
    )
    session.model_name = "mock-model"
    store.save(session)
    summary = store.list_summaries()[0]
    assert summary.display_title == display_title(long_title)
    assert len(summary.display_title) == 50
    assert summary.display_title.endswith("...")
    assert summary.model_label == "mock-model"
    assert summary.size_bytes > 0
    assert summary.size_label == human_size(summary.size_bytes)
    empty = store.create(str(tmp_path), [])
    store.save(empty)
    empty_summary = next(item for item in store.list_summaries() if item.id == empty.id)
    assert empty_summary.title == ""
    assert empty_summary.display_title == empty.id
    assert empty_summary.model_label == "default"
    assert empty_summary.matches("default")
    assert empty_summary.matches(empty.id.upper())
    formatted = format_session_candidates(store.list_sessions())
    assert session.id in formatted and empty.id in formatted


def test_resume_command_restores_sqlite_session_and_keeps_others(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    first = store.create(str(tmp_path), [{"role": "system", "content": "sys"}, {"role": "user", "content": "first"}])
    store.save(first)
    second = store.create(str(tmp_path), [{"role": "system", "content": "sys"}, {"role": "user", "content": "second"}])
    store.save(second)
    legacy_dir = tmp_path / ".microcode" / "sessions"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    legacy = legacy_dir / "20250101-000000-dead.json"
    legacy.write_text("{}", encoding="utf-8")

    listed = _local("/session list", tmp_path, second, store)
    assert first.id in listed.output and second.id in listed.output
    resumed = _local(f"/resume {first.id}", tmp_path, second, store)
    assert resumed.session is not None
    assert resumed.session.id == first.id
    assert resumed.messages == first.messages
    assert f"已恢复会话 {first.id}，共 " in resumed.output
    assert legacy.is_file()
    assert store.exists(second.id)
    assert store.exists(first.id)


def test_resume_uses_last_compact_and_truncates_orphan_tool_tail(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(
        str(tmp_path),
        [{"role": "user", "content": "before compact"}],
    )
    store.save(session)
    store.replace_messages(
        session,
        [
            {"role": "user", "content": "after compact"},
            {"role": "assistant", "content": "reply"},
            {"role": "assistant_tool_call", "toolUseId": "orphan", "toolName": "read_file", "input": {}},
        ],
    )
    resumed = resume_session(store, session.id, cwd=str(tmp_path))
    assert [item["content"] for item in resumed.messages] == ["after compact", "reply"]


def test_resume_precompacts_when_over_threshold(tmp_path: Path, monkeypatch) -> None:
    store = SessionStore(tmp_path)
    session = store.create(
        str(tmp_path),
        [
            {"role": "user", "content": "one"},
            {"role": "assistant", "content": "two"},
        ],
    )
    store.save(session)
    calls: list[dict] = []

    def fake_compact(messages, **kwargs):
        calls.append({"messages": list(messages), "kwargs": kwargs})
        return [{"role": "user", "content": "compacted summary"}], SimpleNamespace(compacted=1)

    monkeypatch.setattr("microcode.session.resume.auto_compact_threshold", lambda: 0)
    monkeypatch.setattr("microcode.session.resume.compact_messages", fake_compact)
    resumed = resume_session(store, session.id, cwd=str(tmp_path))
    assert calls
    assert resumed.compacted is True
    assert resumed.messages == [{"role": "user", "content": "compacted summary"}]
    assert store.load(session.id).messages == resumed.messages


def test_resume_adds_pause_notice_only_after_six_hours(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    stamp = datetime.now(timezone.utc).replace(microsecond=0)
    session = store.create(str(tmp_path), [{"role": "user", "content": "old question"}])
    session.last_message_at = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
    store.save(session)

    fresh = resume_session(
        store,
        session.id,
        cwd=str(tmp_path),
        now=stamp + timedelta(hours=PAUSE_HOURS - 1),
    )
    assert fresh.pause_notice == ""
    assert all("暂停" not in str(item.get("content") or "") for item in fresh.messages)

    stale = resume_session(
        store,
        session.id,
        cwd=str(tmp_path),
        now=stamp + timedelta(hours=PAUSE_HOURS + 1),
    )
    assert "小时" in stale.pause_notice and "暂停" in stale.pause_notice
    assert stale.pause_notice.startswith("[系统提示] 本会话已暂停 ")
    assert stale.pause_notice == format_pause_notice("超过 7 小时")
    assert stale.messages[-1]["role"] == "user"
    assert "暂停" in stale.messages[-1]["content"]
    assert "暂停" in store.load(session.id).messages[-1]["content"]
    # Continuing a resumed session appends to the same row without creating a new id.
    store.append_message(session.id, {"role": "assistant", "content": "continued"})
    assert len(store.list_summaries()) == 1
    assert store.load(session.id).messages[-1]["content"] == "continued"


def test_resume_ignores_stale_graph_thread_messages(tmp_path: Path) -> None:
    session_id = "20260101-120000-abcd"
    run_agent_turn(
        model=_Answer(),
        tools=ToolRegistry([]),
        messages=[{"role": "user", "content": "graph only"}],
        cwd=str(tmp_path),
        thread_id=session_id,
    )
    assert load_thread_messages(str(tmp_path), session_id)
    store = SessionStore(tmp_path)
    session = Session(
        id=session_id,
        cwd=str(tmp_path),
        created_at="2026-01-01T12:00:00Z",
        updated_at="2026-01-01T12:00:00Z",
        messages=[{"role": "user", "content": "sqlite only"}],
    )
    store.save(session)
    resumed = resume_session(store, session_id, cwd=str(tmp_path))
    assert resumed.messages == [{"role": "user", "content": "sqlite only"}]
    assert load_thread_messages(str(tmp_path), session_id) is None


def test_cleanup_removes_only_sessions_older_than_30_days(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    now = datetime.now()
    old_id = (now - timedelta(days=31)).strftime("%Y%m%d-%H%M%S") + "-abcd"
    recent_id = (now - timedelta(days=29)).strftime("%Y%m%d-%H%M%S") + "-beef"

    def save_at(session_id: str) -> None:
        session = Session(
            id=session_id,
            cwd=str(tmp_path),
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
            messages=[{"role": "user", "content": session_id}],
        )
        store.save(session)
        directory = store.session_dir(session_id)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "keep.txt").write_text("x", encoding="utf-8")

    save_at(old_id)
    save_at(recent_id)
    conn = sqlite3.connect(store.db_path)
    try:
        conn.execute(
            "INSERT INTO sessions (id, cwd, created_at, updated_at, title, model_name, size_bytes, meta)"
            " VALUES ('legacy-id', '', '', '', '', '', 0, '{}')"
        )
        conn.commit()
    finally:
        conn.close()
    legacy_json = tmp_path / ".microcode" / "sessions" / "20200101-000000-dead.json"
    legacy_json.parent.mkdir(parents=True, exist_ok=True)
    legacy_json.write_text("{}", encoding="utf-8")

    removed = store.cleanup_expired(days=30, now=now)
    assert removed == [old_id]
    assert not store.exists(old_id)
    assert not store.session_dir(old_id).exists()
    assert store.exists(recent_id)
    assert store.session_dir(recent_id).exists()
    assert legacy_json.is_file()
    # Legacy-format SQLite rows are ignored by cleanup and listing.
    assert all(item.id != "legacy-id" for item in store.list_summaries())


def test_cleanup_isolates_single_session_failure_and_background_thread(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    old = (datetime.now() - timedelta(days=40)).strftime("%Y%m%d-%H%M%S")
    failing_id = old + "-aaaa"
    healthy_id = old + "-bbbb"

    def save_at(session_id: str) -> None:
        store.save(
            Session(
                id=session_id,
                cwd=str(tmp_path),
                created_at="2026-01-01T00:00:00Z",
                updated_at="2026-01-01T00:00:00Z",
                messages=[{"role": "user", "content": session_id}],
            )
        )

    save_at(failing_id)
    save_at(healthy_id)
    original_delete = store.delete

    def flaky_delete(session_id: str) -> bool:
        if session_id == failing_id:
            raise OSError("disk busy")
        return original_delete(session_id)

    store.delete = flaky_delete  # type: ignore[method-assign]
    removed = store.cleanup_expired(days=30)
    assert removed == [healthy_id]
    assert store.exists(failing_id)
    assert not store.exists(healthy_id)

    thread_store = SessionStore(tmp_path / "bg")
    bg_id = old + "-cccc"
    thread_store.save(
        Session(
            id=bg_id,
            cwd=str(tmp_path / "bg"),
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
            messages=[],
        )
    )
    thread = thread_store.start_background_cleanup(days=30)
    assert thread.daemon is True
    thread.join(timeout=5)
    assert not thread_store.exists(bg_id)


def _tui_context(tmp_path: Path, store: SessionStore) -> TuiContext:
    return TuiContext(
        model=MockModelAdapter(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
        store=store,
        system_prompt="sys",
    )


def _key(name: str) -> KeyEvent:
    return KeyEvent(name=name, ctrl=False, meta=False)


def _text(text: str) -> TextEvent:
    return TextEvent(text=text, ctrl=False, meta=False)


def test_tui_resume_selector_state_filtering_and_restore(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    alpha = store.create(str(tmp_path), [{"role": "system", "content": "sys"}, {"role": "user", "content": "alpha report"}])
    alpha.model_name = "gpt-test"
    store.save(alpha)
    beta = store.create(str(tmp_path), [{"role": "system", "content": "sys"}, {"role": "user", "content": "beta notes"}])
    beta.model_name = "claude-test"
    store.save(beta)
    gamma = store.create(str(tmp_path), [{"role": "system", "content": "sys"}, {"role": "user", "content": "gamma"}])
    store.save(gamma)

    ctx = _tui_context(tmp_path, store)
    state = ScreenState()
    submit_line(ctx, state, "/resume", lambda: None)
    assert state.session_state == SessionState.RESUMING
    assert state.status == "RESUMING"
    assert len(state.resume_sessions) == 3
    rendered = render_resume_selector(state, width=80)
    assert "Resume session" in rendered
    assert "alpha report" in rendered
    assert "default" in rendered or "gpt-test" in rendered

    handle_event(state, _key("down"), lambda _text: False, width=80, height=20)
    assert state.resume_selected == 1
    handle_event(state, _key("up"), lambda _text: False, width=80, height=20)
    assert state.resume_selected == 0
    handle_event(state, _key("up"), lambda _text: False, width=80, height=20)
    assert state.resume_selected == 2

    handle_event(state, _text("CLAUDE"), lambda _text: False, width=80, height=20)
    assert state.resume_selected == 0
    matches = filtered_resume_sessions(state)
    assert [item.id for item in matches] == [beta.id]
    assert "claude-test" in render_resume_selector(state, width=80)

    handle_event(state, _key("backspace"), lambda _text: False, width=80, height=20)
    assert state.resume_query == "CLAUD"
    handle_event(state, _key("escape"), lambda _text: False, width=80, height=20)
    assert state.session_state == SessionState.IDLE
    assert state.resume_query == ""
    assert state.status == "Idle"

    ctx = _tui_context(tmp_path, store)
    state = ScreenState()
    submit_line(ctx, state, "/resume", lambda: None)
    handle_event(state, _text("beta"), lambda _text: False, width=80, height=20)
    restored: list[bool] = []

    def submit(text: str) -> bool:
        restored.append(True)
        return submit_line(ctx, state, text, lambda: None)

    handle_event(state, _key("return"), submit, width=80, height=20)
    assert restored == [True]
    assert state.session_state == SessionState.IDLE
    assert state.status == "Idle"
    assert ctx.session is not None and ctx.session.id == beta.id
    assert "已恢复会话" in "\n".join(entry.body for entry in state.transcript)


def test_tui_resume_busy_and_resuming_reject_new_commands(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "user", "content": "one"}])
    store.save(session)
    ctx = _tui_context(tmp_path, store)
    state = ScreenState(is_busy=True, session_state=SessionState.RUNNING)
    submit_line(ctx, state, "/resume", lambda: None)
    assert state.session_state == SessionState.RUNNING
    assert any("请等待当前任务完成" in entry.body for entry in state.transcript)

    state = ScreenState(session_state=SessionState.RESUMING)
    assert submit_line(ctx, state, "hello", lambda: None) is False
    assert state.session_state == SessionState.RESUMING
    assert not state.is_busy


def test_startup_order_loads_instructions_memory_cleanup_then_prompt(tmp_path: Path, monkeypatch) -> None:
    events: list[str] = []
    seen: dict[str, object] = {}

    monkeypatch.setattr(app_main, "load_instructions", lambda cwd: events.append("instructions") or "RULES")

    class FakeMemory:
        def __init__(self, cwd):
            events.append("memory")
            self.workspace = Path(cwd)
            self.project_dir = Path(cwd) / ".microcode" / "memory"
            self.project_dir.mkdir(parents=True, exist_ok=True)

        def index_text(self) -> str:
            events.append("index")
            return "INDEX"

        def note_count(self) -> int:
            return 1

    monkeypatch.setattr(app_main, "ProjectMemory", FakeMemory)

    def fake_cleanup(self, **kwargs):
        events.append("cleanup")
        return None

    monkeypatch.setattr(SessionStore, "start_background_cleanup", fake_cleanup)

    def fake_prompt(base, cwd, **kwargs):
        events.append("prompt")
        seen.update(kwargs)
        return "SYSTEM PROMPT"

    monkeypatch.setattr(app_main, "build_system_prompt", fake_prompt)

    code = app_main.main(
        [
            "--cwd",
            str(tmp_path),
            "--once",
            "--mock",
            "--yes",
            "--no-tui",
            "hello",
        ]
    )
    assert code == 0
    assert events[:5] == ["instructions", "memory", "index", "cleanup", "prompt"]
    assert seen["instructions"] == "RULES"
    assert seen["memory"] == "INDEX"


def test_resume_list_query_is_fast_for_fifty_sessions(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    base = datetime.now(timezone.utc).replace(microsecond=0)
    conn = open_connection(store.db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        for index in range(50):
            stamp = (base - timedelta(minutes=index)).strftime("%Y-%m-%dT%H:%M:%SZ")
            session_id = f"20261228-{index:06d}-0000"
            conn.execute(
                "INSERT INTO sessions (id, cwd, created_at, updated_at, title, model_name,"
                " size_bytes, meta) VALUES (?, ?, ?, ?, ?, ?, ?, '{}')",
                (session_id, str(tmp_path), stamp, stamp, f"session {index}", "mock", index),
            )
        conn.execute("COMMIT")
    finally:
        conn.close()
    started = time.perf_counter()
    summaries = store.list_summaries()
    elapsed_ms = (time.perf_counter() - started) * 1000
    print(f"list_summaries(50) took {elapsed_ms:.3f} ms")
    assert len(summaries) == 50
    assert elapsed_ms < 500
