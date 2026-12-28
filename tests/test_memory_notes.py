import asyncio
import json
import tempfile
import threading
import time
from pathlib import Path

import pytest

from microcode.agent.prompt import build_system_prompt
from microcode.app.repl import apply_local_command
from microcode.memory.store import IndexEntry, ProjectMemory
from microcode.memory.updater import (
    TRIGGER_EVERY_N_TURNS,
    after_turn,
    has_trigger_keyword,
    note_completed_turn,
    pending_update_count,
    reset_trigger_state,
    run_memory_update,
    start_update_task,
    wait_for_updates,
)
from microcode.model.mock import MockModelAdapter
from microcode.session.store import SessionStore
from microcode.tools.registry import ToolRegistry
from microcode.types import AgentStep


class UpdateModel:
    def __init__(self, responses, delay: float = 0.0) -> None:
        self.responses = list(responses) if isinstance(responses, list) else [responses]
        self.requests: list[list[dict]] = []
        self.delay = delay

    def next_without_tools(self, messages) -> AgentStep:
        self.requests.append([dict(item) for item in messages])
        if self.delay:
            time.sleep(self.delay)
        response = self.responses[min(len(self.requests) - 1, len(self.responses) - 1)]
        if isinstance(response, BaseException):
            raise response
        return AgentStep(type="assistant", content=str(response))


@pytest.fixture(autouse=True)
def _clean_trigger_state() -> None:
    reset_trigger_state()
    yield
    wait_for_updates(timeout=5)
    reset_trigger_state()


def _sample_messages() -> list[dict]:
    return [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "记住 use pytest"},
        {"role": "assistant", "content": "ok"},
    ]


def test_keyword_and_turn_triggers(tmp_path: Path) -> None:
    assert has_trigger_keyword("记住这个约定")
    assert has_trigger_keyword("please MEMO this")
    assert has_trigger_keyword("please remember")
    assert not has_trigger_keyword("normal discussion")

    for keyword in ("记住", "记忆", "别忘", "remember", "memo"):
        reset_trigger_state()
        assert note_completed_turn(tmp_path, "s1", f"please {keyword}") is True
        assert note_completed_turn(tmp_path, "s1", keyword) is True

    reset_trigger_state()
    for index in range(TRIGGER_EVERY_N_TURNS - 1):
        assert note_completed_turn(tmp_path, "s1", "plain") is False
    assert note_completed_turn(tmp_path, "s1", "plain") is True
    assert note_completed_turn(tmp_path, "s1", "plain") is False
    assert note_completed_turn(tmp_path, "s1", "plain", success=False) is False
    assert note_completed_turn(tmp_path, "s1", "记住", success=False) is False


def test_after_turn_schedules_thread_without_tools_and_writes_note(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path, home=tmp_path / "home")
    model = UpdateModel(
        json.dumps(
            [
                {
                    "action": "create",
                    "level": "project",
                    "type": "project_knowledge",
                    "title": "Use pytest",
                    "description": "Run unit tests with pytest",
                    "content": "Always run pytest.",
                }
            ]
        )
    )
    messages = _sample_messages()
    assert after_turn(
        memory,
        model,
        messages,
        session_id="s1",
        user_text="记住 use pytest",
        success=True,
    )
    wait_for_updates(timeout=5)
    assert pending_update_count() == 0
    assert len(model.requests) == 1
    request = model.requests[0]
    assert [item["role"] for item in request] == ["system", "user"]
    assert len(request) == 2
    assert not any("tools" in item for item in request)
    assert (memory.project_dir / "project_knowledge_use_pytest.md").is_file()
    assert "Use pytest" in memory.read_index("project")

    # A failed turn is ignored and does not call the model or count toward triggers.
    before = len(model.requests)
    assert after_turn(
        memory,
        model,
        messages,
        session_id="s1",
        user_text="记住 ignored",
        success=False,
    ) is False
    assert len(model.requests) == before


def test_after_turn_error_is_silent_and_not_retried(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path, home=tmp_path / "home")
    model = UpdateModel(RuntimeError("provider down"))
    assert after_turn(
        memory,
        model,
        _sample_messages(),
        session_id="s1",
        user_text="remember error",
        success=True,
    )
    wait_for_updates(timeout=5)
    assert len(model.requests) == 1
    assert memory.note_count() == 0


def test_async_update_task_runs_and_applies_code_fenced_json(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path, home=tmp_path / "home")
    response = "```json\n" + json.dumps(
        [
            {
                "action": "create",
                "level": "user",
                "type": "user_preference",
                "title": "Dark theme",
                "description": "Prefer dark mode",
                "content": "Use dark theme.",
            }
        ]
    ) + "\n```"
    model = UpdateModel(response)

    async def runner():
        task = start_update_task(memory, model, _sample_messages())
        assert task is not None
        return await task

    applied = asyncio_run(runner())
    assert applied and applied[0]["action"] == "create"
    assert (tmp_path / "home" / "memory" / "user_preference_dark_theme.md").is_file()
    assert "Dark theme" in memory.read_index("user")


def asyncio_run(coro):
    import asyncio

    return asyncio.run(coro)


def test_fallback_sync_and_async_model_interfaces(tmp_path: Path) -> None:
    payload = json.dumps(
        [
            {
                "action": "create",
                "level": "project",
                "type": "project_knowledge",
                "title": "Fallback interface",
                "description": "works without a dedicated tool-free method",
                "content": "Body.",
            }
        ]
    )

    class NextOnly:
        def next(self, messages):
            return AgentStep(type="assistant", content=payload)

    memory = ProjectMemory(tmp_path, home=tmp_path / "home")
    model = NextOnly()
    assert after_turn(
        memory,
        model,
        _sample_messages(),
        session_id="sync-fallback",
        user_text="记住 fallback",
    )
    wait_for_updates(timeout=5)
    assert "Fallback interface" in memory.read_index("project")

    class AsyncOnly:
        def next(self, messages):
            raise AssertionError("async path should call anext")

        async def anext(self, messages):
            return AgentStep(type="assistant", content=payload)

    async_memory = ProjectMemory(tmp_path / "async", home=tmp_path / "home-async")
    async_model = AsyncOnly()

    async def runner():
        task = start_update_task(async_memory, async_model, _sample_messages())
        assert task is not None
        return await task

    applied = asyncio_run(runner())
    assert applied and applied[0]["action"] == "create"
    assert "Fallback interface" in async_memory.read_index("project")


def test_sync_and_async_turn_paths_trigger_memory_update(tmp_path: Path) -> None:
    from microcode.app.repl import arun_user_turn, run_user_turn
    from microcode.memory import updater

    payload = json.dumps(
        [
            {
                "action": "create",
                "level": "project",
                "type": "project_knowledge",
                "title": "Turn path note",
                "description": "written after a real turn",
                "content": "SECRET_TURN_BODY",
            }
        ]
    )

    class TurnModel:
        def __init__(self) -> None:
            self.memory_requests: list[list[dict]] = []

        def next(self, messages, on_text_delta=None, on_thinking_delta=None):
            return AgentStep(type="assistant", content="done")

        async def anext(self, messages, on_text_delta=None, on_thinking_delta=None):
            return AgentStep(type="assistant", content="done")

        def next_without_tools(self, messages, on_text_delta=None, on_thinking_delta=None):
            self.memory_requests.append([dict(item) for item in messages])
            return AgentStep(type="assistant", content=payload)

    sync_cwd = tmp_path / "sync"
    sync_cwd.mkdir()
    sync_memory = ProjectMemory(sync_cwd, home=tmp_path / "home")
    sync_model = TurnModel()
    run_user_turn(
        model=sync_model,
        tools=ToolRegistry([]),
        messages=[],
        user_text="记住 this convention",
        cwd=str(sync_cwd),
        memory=sync_memory,
        system_prompt="sys",
    )
    wait_for_updates(timeout=5)
    assert "Turn path note" in sync_memory.read_index("project")
    assert len(sync_model.memory_requests) == 1
    assert all("tools" not in item for item in sync_model.memory_requests[0])

    web_cwd = tmp_path / "web"
    web_cwd.mkdir()
    web_memory = ProjectMemory(web_cwd, home=tmp_path / "home")
    web_model = TurnModel()

    async def runner():
        before = len(updater._tasks)
        await arun_user_turn(
            model=web_model,
            tools=ToolRegistry([]),
            messages=[],
            user_text="remember this convention",
            cwd=str(web_cwd),
            memory=web_memory,
            system_prompt="sys",
        )
        new_tasks = updater._tasks[before:]
        assert new_tasks, "web turn should schedule a memory task"
        await asyncio.gather(*new_tasks)

    asyncio_run(runner())
    assert "Turn path note" in web_memory.read_index("project")
    assert len(web_model.memory_requests) == 1
    prompt = build_system_prompt(
        "sys", str(web_cwd), instructions="", memory=web_memory.index_text()
    )
    assert "Turn path note" in prompt
    assert "SECRET_TURN_BODY" not in prompt


def test_invalid_json_and_invalid_operations_are_ignored(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path, home=tmp_path / "home")
    invalid = UpdateModel("this is not json")
    assert run_memory_update(memory, invalid, _sample_messages()) == []
    assert memory.note_count() == 0

    bogus = UpdateModel(
        json.dumps(
            [
                {"action": "destroy", "level": "project", "title": "x"},
                {"action": "create", "level": "nowhere", "type": "project_knowledge", "title": "x"},
                {"action": "create", "level": "project", "type": "bogus", "title": "x"},
            ]
        )
    )
    assert run_memory_update(memory, bogus, _sample_messages()) == []
    assert memory.note_count() == 0


def test_overflow_triggers_merge_request_and_truncates_without_touching_kept_notes(
    tmp_path: Path,
) -> None:
    memory = ProjectMemory(tmp_path, home=tmp_path / "home")
    keep = memory.create_note(
        "project", "project_knowledge", "Keep", "keep this", "Keep body."
    )
    stay = memory.create_note(
        "project", "project_knowledge", "Stay", "stay here", "Stay body."
    )
    entries = [
        IndexEntry("project_knowledge", "Keep", "keep this"),
        IndexEntry("project_knowledge", "Stay", "stay here"),
    ] + [
        IndexEntry("reference_material", f"Note {index}", f"description {index}")
        for index in range(205)
    ]
    memory.write_index("project", entries)
    assert memory.overflow_levels() == ["project"]

    model = UpdateModel(
        [
            "[]",
            json.dumps(
                [
                    {
                        "action": "delete",
                        "level": "project",
                        "type": "project_knowledge",
                        "title": "Keep",
                    }
                ]
            ),
        ]
    )
    applied = run_memory_update(memory, model, _sample_messages())
    assert len(model.requests) == 2
    assert "exceeds" in model.requests[1][1]["content"]
    assert any(item["action"] == "delete" for item in applied)
    assert memory.overflow_levels() == []
    assert len([line for line in memory.read_index("project").splitlines() if line.strip()]) == 200
    assert len(memory.read_index("project").encode("utf-8")) <= 25 * 1024
    assert not (memory.project_dir / keep.filename).exists()
    assert (memory.project_dir / stay.filename).is_file()


def test_overflow_merge_failure_still_truncates_and_keeps_note_files(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path, home=tmp_path / "home")
    note = memory.create_note(
        "project", "project_knowledge", "Stay", "stay here", "Stay body."
    )
    entries = [IndexEntry("project_knowledge", "Stay", "stay here")] + [
        IndexEntry("reference_material", f"Note {index}", f"description {index}")
        for index in range(205)
    ]
    memory.write_index("project", entries)
    model = UpdateModel(["[]", RuntimeError("merge failed")])
    applied = run_memory_update(memory, model, _sample_messages())
    assert applied == []
    assert len(model.requests) == 2
    assert memory.overflow_levels() == []
    assert len(memory.read_index("project").splitlines()) == 200
    assert (memory.project_dir / note.filename).is_file()


def test_memory_update_and_compact_are_concurrency_safe(tmp_path: Path) -> None:
    memory = ProjectMemory(tmp_path, home=tmp_path / "home")
    store = SessionStore(tmp_path)
    messages = [{"role": "system", "content": "sys"}]
    for index in range(8):
        messages.append({"role": "user", "content": f"old task {index} " + ("u" * 2000)})
        messages.append({"role": "assistant", "content": f"answer {index} " + ("a" * 2000)})
    messages.append({"role": "user", "content": "recent question"})
    session = store.create(str(tmp_path), messages)
    store.save(session)
    snapshot = [dict(item) for item in session.messages]

    update_model = UpdateModel(
        json.dumps(
            [
                {
                    "action": "create",
                    "level": "project",
                    "type": "project_knowledge",
                    "title": "Concurrent note",
                    "description": "written while compacting",
                    "content": "Note body only.",
                }
            ]
        ),
        delay=0.2,
    )
    results: dict[str, object] = {}

    def update_worker() -> None:
        results["applied"] = run_memory_update(memory, update_model, list(snapshot))

    worker = threading.Thread(target=update_worker)
    worker.start()
    time.sleep(0.05)

    class BadSummary:
        def next_without_tools(self, messages):
            raise RuntimeError("summary unavailable")

    compact_result = apply_local_command(
        "/compact",
        model=BadSummary(),
        tools=ToolRegistry([]),
        messages=list(snapshot),
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    worker.join(timeout=5)
    assert not worker.is_alive()
    assert compact_result.handled is True
    assert compact_result.messages is not None
    assert results["applied"]
    assert "Concurrent note" in memory.read_index("project")
    stored = store.load(session.id)
    assert stored.messages == compact_result.messages
    assert all("Concurrent note" not in str(item.get("content") or "") for item in stored.messages)
    assert len(store.list_summaries()) == 1


def test_index_injection_has_no_bodies_and_legacy_memory_json_is_ignored(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "home"))
    legacy = tmp_path / ".microcode" / "memory.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text(json.dumps({"entries": [{"content": "OLD_JSON_SECRET"}]}), encoding="utf-8")
    memory = ProjectMemory(tmp_path)
    memory.create_note(
        "project",
        "project_knowledge",
        "Visible Title",
        "Visible description",
        "SECRET_BODY_CONTENT",
    )
    assert memory.note_count() == 1
    prompt = build_system_prompt("sys", str(tmp_path), instructions="", memory=memory.index_text())
    assert "Visible Title" in prompt
    assert "Visible description" in prompt
    assert "SECRET_BODY_CONTENT" not in prompt
    assert "OLD_JSON_SECRET" not in prompt
    assert "OLD_JSON_SECRET" not in memory.display()

    huge_index = "\n".join(
        f"- [project_knowledge] Note {index} — {'x' * 100}" for index in range(500)
    )
    memory.index_path("project").write_text(huge_index, encoding="utf-8")
    combined = memory.index_text()
    assert len(combined.encode("utf-8")) <= 25 * 1024
    assert combined.endswith("(index truncated)")
