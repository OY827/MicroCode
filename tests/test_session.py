from pathlib import Path

from microcode.app.repl import apply_local_command, run_user_turn
from microcode.session.store import SessionStore, summarize_session
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
from microcode.types import AgentStep, ChatMessage


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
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
                run=lambda input_data, _context: ToolResult(ok=True, output=input_data["text"]),
            )
        ]
    )


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)

    loaded = store.load()
    assert loaded.id == session.id
    assert loaded.messages[0]["content"] == "sys"
    assert (tmp_path / ".microcode" / "sessions.sqlite").is_file()
    assert store.exists(session.id)


def test_same_second_creates_get_unique_ids(tmp_path: Path, monkeypatch) -> None:
    # _new_id has second precision; a collision must not merge two sessions.
    monkeypatch.setattr("microcode.session.store._new_id", lambda: "20261202-090107")
    store = SessionStore(tmp_path)
    first = store.create(str(tmp_path))
    store.save(first)
    second = store.create(str(tmp_path))
    store.save(second)
    assert first.id != second.id
    assert store.load(first.id).id == first.id
    assert store.load(second.id).id == second.id


def test_delete_removes_the_file_and_repairs_latest(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    first = store.create(str(tmp_path), [{"role": "user", "content": "one"}])
    store.save(first)
    second = store.create(str(tmp_path), [{"role": "user", "content": "two"}])
    store.save(second)
    assert store.latest_id() == second.id

    assert store.delete(second.id) is True
    assert not store.exists(second.id)
    assert store.latest_id() == first.id
    assert store.load().id == first.id

    assert store.delete(first.id) is True
    assert store.latest_id() is None
    assert store.delete(first.id) is False
    assert store.delete("../escape") is False


def test_load_missing_session_raises(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    try:
        store.load("missing")
        raise AssertionError("expected FileNotFoundError")
    except FileNotFoundError:
        pass


def test_user_turn_persists_messages(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    model = ScriptedModel([AgentStep(type="assistant", content="done")])

    run_user_turn(
        model=model,
        tools=_echo_registry(),
        messages=session.messages,
        user_text="hello",
        cwd=str(tmp_path),
        session=session,
        store=store,
    )

    loaded = store.load(session.id)
    assert [message["role"] for message in loaded.messages] == ["system", "user", "assistant"]
    assert loaded.messages[1]["content"] == "hello"
    assert loaded.messages[-1]["content"] == "done"
    assert "id:" in summarize_session(loaded)


def test_resume_reads_compacted_messages_snapshot(tmp_path: Path) -> None:
    from microcode.app.repl import apply_local_command
    from microcode.types import AgentStep

    class SummaryModel:
        def next(self, messages, on_text_delta=None) -> AgentStep:
            return AgentStep(
                type="assistant",
                content="<summary>\nPrimary Request and Intent\nkeep going\n</summary>",
            )

        def next_without_tools(self, messages, on_text_delta=None) -> AgentStep:
            return self.next(messages, on_text_delta=on_text_delta)

    history = [{"role": "system", "content": "sys"}]
    for index in range(8):
        history.append({"role": "user", "content": f"old task {index}"})
        history.append({"role": "assistant", "content": ("x" * 90_000) + f"-{index}"})
    history.extend(
        [
            {"role": "user", "content": "recent"},
            {"role": "assistant", "content": "ok"},
            {"role": "user", "content": "continue"},
        ]
    )
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), history)
    store.save(session)
    apply_local_command(
        "/compact",
        model=SummaryModel(),
        tools=_echo_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    loaded = store.load(session.id)
    joined = "\n".join(str(message.get("content", "")) for message in loaded.messages)
    assert "This conversation was compacted" in joined
    assert "old task 0" not in joined
    assert len(loaded.messages) < len(history)


def test_plan_only_roundtrip_and_missing_keys_default_off(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    assert session.plan_only is False
    session.plan_only = True
    session.plan_decision = "approved"
    session.plan = {"summary": "edit notes", "items": [{"action": "write_file", "target": "notes.txt", "why": "sync"}]}
    store.save(session)

    loaded = store.load(session.id)
    assert loaded.plan_only is True
    assert loaded.plan_decision == "approved"
    assert loaded.plan["items"][0]["target"] == "notes.txt"

    import json
    import sqlite3

    conn = sqlite3.connect(tmp_path / ".microcode" / "sessions.sqlite")
    try:
        row = conn.execute("SELECT meta FROM sessions WHERE id = ?", (session.id,)).fetchone()
        data = json.loads(row[0])
        data.pop("plan_only", None)
        data.pop("plan_decision", None)
        data.pop("plan", None)
        conn.execute(
            "UPDATE sessions SET meta = ? WHERE id = ?",
            (json.dumps(data), session.id),
        )
        conn.commit()
    finally:
        conn.close()
    restored = store.load(session.id)
    assert restored.plan_only is False
    assert restored.plan_decision == ""
    assert restored.plan == {}


def _local(text: str, tmp_path: Path, session, store, messages=None):
    return apply_local_command(
        text,
        model=ScriptedModel([]),
        tools=_echo_registry(),
        messages=messages if messages is not None else session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        system_prompt="sys",
    )


def test_clear_starts_new_session_and_keeps_old_file(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(
        str(tmp_path),
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "hello"}],
    )
    store.save(session)
    result = _local("/clear", tmp_path, session, store)
    assert result.handled is True
    assert result.session is not None
    assert result.session.id != session.id
    assert store.path_for(session.id).is_file()
    loaded_old = store.load(session.id)
    assert any(message.get("content") == "hello" for message in loaded_old.messages)
    loaded_new = store.load(result.session.id)
    assert not any(message.get("role") == "user" for message in loaded_new.messages)


def test_session_resume_lists_then_restores_by_index(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    first = store.create(
        str(tmp_path),
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "first chat"}],
    )
    store.save(first)
    second = store.create(
        str(tmp_path),
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "second chat"}],
    )
    store.save(second)
    listed = _local("/session resume", tmp_path, second, store)
    assert listed.handled is True
    assert first.id in listed.output
    assert second.id in listed.output
    index = next(
        line.split(".", 1)[0]
        for line in listed.output.splitlines()
        if f"{first.id}  " in line
    )
    resumed = _local(f"/session resume {index}", tmp_path, second, store)
    assert resumed.session is not None
    assert resumed.session.id == first.id
    assert resumed.messages == first.messages


def test_session_delete_requires_target_and_replaces_current(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(
        str(tmp_path),
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "keep me"}],
    )
    store.save(session)
    missing = _local("/session delete", tmp_path, session, store)
    assert "Usage: /session delete" in missing.output
    assert store.exists(session.id)
    deleted = _local(f"/session delete {session.id}", tmp_path, session, store)
    assert deleted.session is not None
    assert deleted.session.id != session.id
    assert not store.exists(session.id)
    assert store.exists(deleted.session.id)
    traversal = _local("/session delete ../secret", tmp_path, deleted.session, store)
    assert "not found" in traversal.output.lower() or "Invalid" in traversal.output
