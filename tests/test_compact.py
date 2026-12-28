from pathlib import Path

from microcode.agent.compact import (
    COMPACT_HINT,
    COMPACT_PREFIX,
    RESULTS_DIR,
    SINGLE_RESULT_CHAR_LIMIT,
    cleanup_tool_results,
    compact_messages,
    context_chars,
)
from microcode.agent.prompt import build_system_prompt
from microcode.app.repl import apply_local_command, run_repl, run_user_turn
from microcode.model.usage import estimate_context_tokens
from microcode.session.store import SessionStore, summarize_session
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
                run=lambda input_data, _context: ToolResult(ok=True, output=input_data["text"]),
            )
        ]
    )


def _history_with_old_tool_result(blob: str) -> list[ChatMessage]:
    return [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "old task"},
        {
            "role": "assistant_tool_call",
            "toolUseId": "1",
            "toolName": "read_file",
            "input": {"path": "big.txt"},
        },
        {
            "role": "tool_result",
            "toolUseId": "1",
            "toolName": "read_file",
            "content": blob,
        },
        {"role": "assistant", "content": "old answer"},
        {"role": "user", "content": "new task"},
    ]


def test_layer1_spills_single_result_over_limit(tmp_path: Path) -> None:
    blob = "HEADMARK" + ("x" * SINGLE_RESULT_CHAR_LIMIT) + "TAILMARK"
    messages, report = compact_messages(
        _history_with_old_tool_result(blob),
        cwd=str(tmp_path),
    )
    assert report.compacted >= 1
    assert report.after < report.before
    assert messages[0] == {"role": "system", "content": "sys"}
    assert messages[-1]["content"] == "new task"
    stub = str(messages[3]["content"])
    assert stub.startswith(COMPACT_PREFIX)
    assert f"{len(blob)} chars" in stub
    assert "HEADMARK" in stub
    assert "TAILMARK" in stub
    assert "saved .microcode/tool-results/1.txt" in stub
    saved = tmp_path / RESULTS_DIR / "1.txt"
    assert saved.read_text(encoding="utf-8") == blob


def test_under_single_limit_is_noop() -> None:
    messages = _history_with_old_tool_result("tiny")
    compacted, report = compact_messages(messages)
    assert report.compacted == 0
    assert compacted[3]["content"] == "tiny"


def test_char_threshold_80000_no_longer_triggers() -> None:
    blob = "y" * 2000
    compacted, report = compact_messages(
        _history_with_old_tool_result(blob),
        max_chars=500,
    )
    assert report.compacted == 0
    assert compacted[3]["content"] == blob


def test_already_compacted_is_not_double_wrapped() -> None:
    blob = "z" * (SINGLE_RESULT_CHAR_LIMIT + 10)
    once, _ = compact_messages(_history_with_old_tool_result(blob))
    twice, report = compact_messages(once)
    assert report.compacted == 0
    assert twice[3]["content"] == once[3]["content"]


def test_recent_small_tool_result_is_kept() -> None:
    blob = "w" * 2000
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "now"},
        {
            "role": "tool_result",
            "toolUseId": "1",
            "toolName": "read_file",
            "content": blob,
        },
    ]
    compacted, report = compact_messages(messages, max_chars=500)
    assert report.compacted == 0
    assert compacted[2]["content"] == blob


def test_large_tool_call_input_is_compacted() -> None:
    payload = {"path": "a.py", "content": "print(1)\n" * 400}
    messages, report = compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "old"},
            {
                "role": "assistant_tool_call",
                "toolUseId": "1",
                "toolName": "write_file",
                "input": payload,
            },
            {"role": "user", "content": "next"},
        ]
    )
    assert report.compacted == 1
    compacted_input = messages[2]["input"]
    assert compacted_input["_compacted"] is True
    assert compacted_input["path"] == "a.py"
    assert compacted_input["original_chars"] > 400


def test_current_turn_tool_call_input_is_preserved() -> None:
    payload = {"prompt": "work " * 200, "description": "current"}
    messages, report = compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": "old answer"},
            {"role": "user", "content": "now"},
            {
                "role": "assistant_tool_call",
                "toolUseId": "1",
                "toolName": "Agent",
                "input": payload,
            },
            {"role": "tool_result", "toolUseId": "1", "toolName": "Agent", "content": "ok"},
        ]
    )
    assert report.compacted == 0
    assert messages[4]["input"] == payload


def test_compacted_tool_input_is_not_replayed_to_model() -> None:
    from langchain_core.messages import AIMessage

    from microcode.model.messages import to_langchain_messages

    payload = {"path": "a.py", "content": "print(1)\n" * 400}
    messages, report = compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "old"},
            {
                "role": "assistant_tool_call",
                "toolUseId": "1",
                "toolName": "write_file",
                "input": payload,
            },
            {"role": "tool_result", "toolUseId": "1", "toolName": "write_file", "content": "ok"},
            {"role": "user", "content": "next"},
        ]
    )
    assert report.compacted == 1
    converted = to_langchain_messages(messages)
    ai = next(message for message in converted if isinstance(message, AIMessage) and message.tool_calls)
    assert ai.tool_calls[0]["args"] == {}
    assert "_compacted" not in str(ai.tool_calls)


def test_run_user_turn_compacts_before_model_sees_history(tmp_path: Path) -> None:
    blob = "q" * (SINGLE_RESULT_CHAR_LIMIT + 20)
    history = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "old"},
        {
            "role": "tool_result",
            "toolUseId": "spill-1",
            "toolName": "read_file",
            "content": blob,
        },
        {"role": "assistant", "content": "done"},
    ]
    model = ScriptedModel([AgentStep(type="assistant", content="ok")])
    reports: list[str] = []
    run_user_turn(
        model=model,
        tools=_echo_registry(),
        messages=history,
        user_text="next",
        cwd=str(tmp_path),
        compact_max_chars=800,
        on_compact=lambda report: reports.append(report.summary()),
    )
    seen = model.seen[0]
    old_result = next(message for message in seen if message.get("role") == "tool_result")
    assert str(old_result["content"]).startswith(COMPACT_PREFIX)
    assert reports and "compacted" in reports[0]
    assert (tmp_path / RESULTS_DIR / "spill-1.txt").is_file()


def test_tool_result_is_spilled_to_disk(tmp_path: Path) -> None:
    blob = "HEADMARK" + ("body " * 12_000) + "TAILMARK"
    assert len(blob) > SINGLE_RESULT_CHAR_LIMIT
    messages, report = compact_messages(
        _history_with_old_tool_result(blob),
        cwd=str(tmp_path),
    )
    stub = str(messages[3]["content"])
    assert report.spilled == 1
    assert "saved .microcode/tool-results/1.txt" in stub
    saved = tmp_path / RESULTS_DIR / "1.txt"
    assert saved.read_text(encoding="utf-8") == blob
    assert "HEADMARK" in stub
    assert "TAILMARK" in stub


def test_force_still_trims_old_user_text_as_local_fallback() -> None:
    old = "START" + ("m" * 800) + "ENDMARK"
    messages, report = compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": old},
            {"role": "assistant", "content": "ok"},
            {"role": "user", "content": "now"},
        ],
        force=True,
    )
    assert report.compacted >= 1
    stub = str(messages[1]["content"])
    assert stub.startswith(COMPACT_PREFIX)
    assert "START" in stub
    assert "ENDMARK" in stub
    assert messages[-1]["content"] == "now"


def test_slash_compact_still_runs_below_5000_tokens(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "again"},
    ]
    assert estimate_context_tokens(messages) < 5000
    result = apply_local_command(
        "/compact",
        model=ScriptedModel([]),
        tools=_echo_registry(),
        messages=messages,
        cwd=str(tmp_path),
    )
    assert result.handled is True
    assert result.messages is not None
    assert result.output
    assert "skip" not in result.output.lower()


def test_repl_compact_command_persists(tmp_path: Path) -> None:
    blob = "n" * (SINGLE_RESULT_CHAR_LIMIT + 5)
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), _history_with_old_tool_result(blob))
    store.save(session)
    lines = iter(["/compact", "/exit"])

    messages = run_repl(
        model=ScriptedModel([]),
        tools=_echo_registry(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
        read_line=lambda: next(lines) + "\n",
    )

    stub = str(messages[3]["content"])
    assert stub.startswith(COMPACT_PREFIX)
    relative_dir = Path(".microcode") / "sessions" / session.id / "tool-results"
    assert f"saved {relative_dir.as_posix()}/1.txt" in stub
    loaded = store.load(session.id)
    assert str(loaded.messages[3]["content"]).startswith(COMPACT_PREFIX)
    assert loaded.checkpoint == []
    assert "chars:" in summarize_session(loaded)
    assert context_chars(loaded.messages) < len(blob)
    spilled = tmp_path / relative_dir / "1.txt"
    assert spilled.read_text(encoding="utf-8") == blob


def test_system_prompt_tells_model_to_reread_compacted_files(tmp_path: Path) -> None:
    prompt = build_system_prompt("You are MicroCode.", str(tmp_path))
    assert COMPACT_HINT in prompt
    assert "read_file" in prompt
    assert ".microcode/.../tool-results" in prompt


def test_cleanup_keeps_referenced_spills(tmp_path: Path) -> None:
    folder = tmp_path / RESULTS_DIR
    folder.mkdir(parents=True)
    referenced = folder / "keep.txt"
    stale = folder / "stale.txt"
    referenced.write_text("keep", encoding="utf-8")
    stale.write_text("stale", encoding="utf-8")
    messages = [
        {"role": "system", "content": "sys"},
        {
            "role": "tool_result",
            "toolUseId": "keep",
            "toolName": "read_file",
            "content": "[compacted] read_file (4 chars): saved .microcode/tool-results/keep.txt | keep",
        },
    ]
    removed = cleanup_tool_results(str(tmp_path), messages=messages)
    assert removed == 1
    assert referenced.is_file()
    assert not stale.exists()


def test_compact_messages_cleans_unreferenced_spills(tmp_path: Path) -> None:
    folder = tmp_path / RESULTS_DIR
    folder.mkdir(parents=True)
    stale = folder / "stale.txt"
    stale.write_text("stale", encoding="utf-8")
    _, report = compact_messages(
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}],
        cwd=str(tmp_path),
    )
    assert report.cleaned == 1
    assert report.compacted == 0
    assert not stale.exists()
    assert "removed 1 old tool-result file(s)" in report.summary()
