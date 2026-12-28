from pathlib import Path

from microcode.agent.compact import COMPACT_PREFIX, RESULTS_DIR, compact_messages
from microcode.agent.loop import run_agent_turn
from microcode.agent.prompt import build_system_prompt
from microcode.app.repl import apply_local_command, run_user_turn
from microcode.session.store import SessionStore
from microcode.context.manager import (
    AGGREGATE_CHAR_LIMIT,
    BREAKER_HINT,
    SINGLE_RESULT_CHAR_LIMIT,
    SUMMARY_HEADINGS,
    CompactBreaker,
    ContentReplacementState,
    RecoveryState,
    compact_context,
    persist_tool_result,
)
from microcode.memory.store import ProjectMemory
from microcode.model.config import auto_compact_threshold, manual_compact_threshold
from microcode.model.usage import TokenAnchor, UsageLedger, estimate_context_tokens
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext, ToolDefinition, ToolRegistry, ToolResult
from microcode.types import AgentStep, TokenUsage
from microcode.workspace.init import INIT_RELATIVE


def _tool_result(tool_id: str, content: str, name: str = "read_file") -> dict:
    return {
        "role": "tool_result",
        "toolUseId": tool_id,
        "toolName": name,
        "content": content,
    }


def test_single_result_over_50k_spills_even_when_tokens_are_low(tmp_path: Path) -> None:
    blob = "HEAD" + ("a" * SINGLE_RESULT_CHAR_LIMIT) + "TAIL"
    event = compact_context(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "read it"},
            _tool_result("call-50k", blob),
        ],
        cwd=str(tmp_path),
    )
    stub = str(event.messages[2]["content"])
    saved = tmp_path / RESULTS_DIR / "call-50k.txt"
    assert event.report.compacted >= 1
    assert stub.startswith(COMPACT_PREFIX)
    assert "HEAD" in stub
    assert "TAIL" in stub
    assert "saved .microcode/tool-results/call-50k.txt" in stub
    assert saved.read_text(encoding="utf-8") == blob
    assert event.boundary.layer == "layer1"
    assert "call-50k.txt" in "".join(event.boundary.spilled_paths)


def test_aggregate_over_200k_spills_largest_first(tmp_path: Path) -> None:
    largest = "L" * 49_000
    middle = "M" * 48_000
    smaller = "S" * 47_000
    tiny = "T" * 46_000
    extra = "E" * 45_000
    total = len(largest) + len(middle) + len(smaller) + len(tiny) + len(extra)
    assert total > AGGREGATE_CHAR_LIMIT
    assert max(len(largest), len(middle), len(smaller), len(tiny), len(extra)) < SINGLE_RESULT_CHAR_LIMIT
    messages, report = compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "go"},
            _tool_result("big", largest),
            _tool_result("mid", middle),
            _tool_result("small", smaller),
            _tool_result("tiny", tiny),
            _tool_result("extra", extra),
        ],
        cwd=str(tmp_path),
    )
    assert report.spilled == 1
    assert str(messages[2]["content"]).startswith(COMPACT_PREFIX)
    assert messages[3]["content"] == middle
    assert messages[4]["content"] == smaller
    assert (tmp_path / RESULTS_DIR / "big.txt").read_text(encoding="utf-8") == largest
    assert not (tmp_path / RESULTS_DIR / "mid.txt").exists()


def test_replaced_preview_is_stable_across_turns(tmp_path: Path) -> None:
    blob = "HEADMARK" + ("x" * SINGLE_RESULT_CHAR_LIMIT) + "TAILMARK"
    state = ContentReplacementState()
    first, _ = compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "one"},
            _tool_result("stable", blob),
        ],
        cwd=str(tmp_path),
        state=state,
    )
    preview = str(first[2]["content"])
    second, report = compact_messages(
        first + [{"role": "user", "content": "two"}],
        cwd=str(tmp_path),
        state=state,
    )
    assert report.compacted == 0
    assert second[2]["content"] == preview
    assert state.replacements["stable"] == preview


def test_old_compacted_stub_is_not_rewrapped(tmp_path: Path) -> None:
    folder = tmp_path / RESULTS_DIR
    folder.mkdir(parents=True)
    old = folder / "20240101-read_file-abcd.txt"
    old.write_text("original body", encoding="utf-8")
    stub = (
        "[compacted] read_file (13 chars): saved "
        ".microcode/tool-results/20240101-read_file-abcd.txt | original body"
    )
    messages, report = compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "again"},
            _tool_result("old", stub),
        ],
        cwd=str(tmp_path),
    )
    assert report.compacted == 0
    assert messages[2]["content"] == stub
    assert old.read_text(encoding="utf-8") == "original body"
    assert old.is_file()


def test_cleanup_keeps_files_mentioned_in_messages(tmp_path: Path) -> None:
    blob = "k" * (SINGLE_RESULT_CHAR_LIMIT + 1)
    messages, _ = compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "keep"},
            _tool_result("keep-me", blob),
        ],
        cwd=str(tmp_path),
    )
    orphan = tmp_path / RESULTS_DIR / "orphan.txt"
    orphan.write_text("gone", encoding="utf-8")
    kept = tmp_path / RESULTS_DIR / "keep-me.txt"
    _, report = compact_messages(messages, cwd=str(tmp_path))
    assert kept.is_file()
    assert not orphan.exists()
    assert report.cleaned == 1


def test_exclusive_create_does_not_overwrite(tmp_path: Path) -> None:
    folder = tmp_path / RESULTS_DIR
    folder.mkdir(parents=True)
    existing = folder / "same-id.txt"
    existing.write_text("original-bytes", encoding="utf-8")
    path = persist_tool_result("same-id", "new-bytes-should-not-land", str(tmp_path))
    assert path == ".microcode/tool-results/same-id.txt"
    assert existing.read_text(encoding="utf-8") == "original-bytes"

    blob = "n" * (SINGLE_RESULT_CHAR_LIMIT + 3)
    compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "spill"},
            _tool_result("same-id", blob),
        ],
        cwd=str(tmp_path),
    )
    assert existing.read_text(encoding="utf-8") == "original-bytes"


def test_undecided_small_result_keeps_original() -> None:
    original = "keep-original"
    state = ContentReplacementState()
    messages, report = compact_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hi"},
            _tool_result("small", original),
        ],
        state=state,
    )
    assert report.compacted == 0
    assert messages[2]["content"] == original
    assert "small" in state.seen
    assert "small" not in state.replacements


SUMMARY_TEXT = """<analysis>draft notes</analysis>
<summary>
Primary Request and Intent
Keep the original user request.
Key Technical Concepts
Layer 2 compact.
Files and Code Sections
microcode/context/manager.py
Errors and fixes
None.
Problem Solving
Summarize old turns.
All user messages
please keep port 8080
Pending Tasks
Finish compact.
Current Work
Implement Layer 2.
Optional Next Step
Run tests.
</summary>
"""


class SummaryModel:
    def __init__(self, outputs: list[str] | None = None, error: Exception | None = None) -> None:
        self.outputs = list(outputs or [SUMMARY_TEXT])
        self.error = error
        self.calls = 0
        self.seen: list[list] = []
        self.used_without_tools = False
        self.used_with_tools = False

    def next(self, messages, on_text_delta=None) -> AgentStep:
        self.used_with_tools = True
        return self._reply(messages)

    def next_without_tools(self, messages, on_text_delta=None) -> AgentStep:
        self.used_without_tools = True
        return self._reply(messages)

    def _reply(self, messages) -> AgentStep:
        self.calls += 1
        self.seen.append(list(messages))
        if self.error is not None:
            raise self.error
        text = self.outputs[min(self.calls - 1, len(self.outputs) - 1)]
        return AgentStep(type="assistant", content=text)


def _echo_tools() -> ToolRegistry:
    return ToolRegistry(
        [
            ToolDefinition(
                name="echo",
                description="echo",
                input_schema={"type": "object"},
                validator=lambda value: value,
                run=lambda input_data, _context: ToolResult(ok=True, output=input_data["text"]),
            ),
            ToolDefinition(
                name="read_file",
                description="read",
                input_schema={"type": "object"},
                validator=lambda value: value,
                run=lambda input_data, _context: ToolResult(ok=True, output="ok"),
            ),
        ]
    )


def _long_history(*, extra_tail: bool = True) -> list[dict]:
    messages: list[dict] = [{"role": "system", "content": "sys"}]
    for index in range(8):
        messages.append({"role": "user", "content": f"old task {index} please keep port 8080"})
        messages.append({"role": "assistant", "content": ("x" * 90_000) + f"-{index}"})
    if extra_tail:
        messages.extend(
            [
                {"role": "user", "content": "read the file"},
                {
                    "role": "assistant_tool_call",
                    "toolUseId": "tail-1",
                    "toolName": "read_file",
                    "input": {"path": "src/app.py"},
                },
                {
                    "role": "tool_result",
                    "toolUseId": "tail-1",
                    "toolName": "read_file",
                    "content": "print('hi')",
                },
                {"role": "assistant", "content": "recent answer"},
                {"role": "user", "content": "continue"},
            ]
        )
    return messages


def test_default_window_lines() -> None:
    assert auto_compact_threshold(200_000) == 167_000
    assert manual_compact_threshold(200_000) == 177_000


def test_below_auto_line_does_not_call_summary_model(monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    model = SummaryModel()
    event = compact_context(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "world"},
        ],
        model=model,
    )
    assert model.calls == 0
    assert event.boundary.layer == "layer1"
    assert event.messages[1]["content"] == "hello"


def test_token_estimate_uses_anchor_increment_or_chars() -> None:
    messages = [
        {"role": "user", "content": "abcd"},
        {"role": "assistant", "content": "efgh"},
        {"role": "user", "content": "ijkl"},
    ]
    assert estimate_context_tokens(messages) == 12 // 4
    anchor = TokenAnchor()
    anchor.record(100, 2)
    assert estimate_context_tokens(messages, anchor) == 100 + (4 // 4)
    ledger = UsageLedger()
    ledger.record(
        model="mock",
        usage=TokenUsage(input_tokens=50, output_tokens=2),
        messages=messages[:2],
        step=AgentStep(type="assistant", content="efgh"),
    )
    assert ledger.estimate_context_tokens(messages) == 50 + 1
    ledger.clear_anchor()
    assert ledger.anchor.active is False
    assert ledger.estimate_context_tokens(messages) == 3


def test_layer2_rebuilds_summary_and_keeps_tool_pairs(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    model = SummaryModel()
    recovery = RecoveryState()
    history = _long_history()
    event = compact_context(
        history
        + [
            {
                "role": "assistant_tool_call",
                "toolUseId": "skill-1",
                "toolName": "load_skill",
                "input": {"name": "demo"},
            },
            {
                "role": "tool_result",
                "toolUseId": "skill-1",
                "toolName": "load_skill",
                "content": "SKILL: demo\nPATH: skills/demo\n\nDo the demo.",
            },
        ],
        model=model,
        tools=_echo_tools(),
        recovery=recovery,
        cwd=str(tmp_path),
        transcript_path=".microcode/turns.jsonl",
    )
    assert model.calls == 1
    assert model.used_without_tools is True
    assert model.used_with_tools is False
    assert event.boundary.layer == "layer2"
    assert event.messages[0]["role"] == "system"
    assert event.messages[1]["role"] == "user"
    rebuilt = str(event.messages[1]["content"])
    for heading in SUMMARY_HEADINGS:
        assert heading in rebuilt
    assert "All user messages" in rebuilt
    assert "最近读过的文件" in rebuilt
    assert "已激活的技能" in rebuilt
    assert "可用工具" in rebuilt
    assert "src/app.py" in rebuilt
    assert "demo" in rebuilt
    assert "echo" in rebuilt
    roles = [message.get("role") for message in event.messages]
    if "tool_result" in roles:
        result_at = roles.index("tool_result")
        assert event.messages[result_at - 1]["role"] == "assistant_tool_call"
        assert event.messages[result_at]["toolUseId"] == event.messages[result_at - 1]["toolUseId"]
    request = model.seen[0]
    joined = "\n".join(str(item.get("content", "")) for item in request)
    assert "Do NOT call any tools" in joined
    for heading in SUMMARY_HEADINGS:
        assert heading in joined


def test_recovery_includes_skill_loaded_by_load_skill(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    skill_dir = tmp_path / ".microcode" / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: demo\n---\nDo the demo skill from disk.\n",
        encoding="utf-8",
    )
    loaded = create_default_tool_registry().execute(
        "load_skill",
        {"name": "demo"},
        ToolContext(cwd=str(tmp_path)),
    )
    assert loaded.ok
    model = SummaryModel()
    event = compact_context(
        _long_history()
        + [
            {
                "role": "assistant_tool_call",
                "toolUseId": "skill-live",
                "toolName": "load_skill",
                "input": {"name": "demo"},
            },
            {
                "role": "tool_result",
                "toolUseId": "skill-live",
                "toolName": "load_skill",
                "content": loaded.output,
            },
        ],
        model=model,
        tools=_echo_tools(),
        cwd=str(tmp_path),
        transcript_path=".microcode/turns.jsonl",
    )
    rebuilt = str(event.messages[1]["content"])
    assert "已激活的技能" in rebuilt
    assert "demo" in rebuilt
    assert "Do the demo skill from disk." in rebuilt


def test_missing_summary_tag_uses_whole_output(monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    raw = "Primary Request and Intent\nplain summary without tags"
    model = SummaryModel(outputs=[raw])
    event = compact_context(_long_history(), model=model)
    assert event.boundary.layer == "layer2"
    assert "plain summary without tags" in str(event.messages[1]["content"])


def test_short_prefix_skips_summary_without_failure(monkeypatch) -> None:
    # Default 200k window keeps at most 40k tail tokens, so a short prefix
    # cannot also sit above the 167k auto line. Use a smaller window here.
    monkeypatch.setenv("MICROCODE_CONTEXT_WINDOW", "40000")
    model = SummaryModel()
    breaker = CompactBreaker()
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "tiny"},
        {"role": "assistant", "content": "a" * 8_000},
        {"role": "user", "content": "b" * 8_000},
        {"role": "assistant", "content": "c" * 8_000},
        {"role": "user", "content": "d" * 8_000},
        {"role": "assistant", "content": "e" * 8_000},
    ]
    event = compact_context(messages, model=model, breaker=breaker)
    assert model.calls == 0
    assert breaker.failures == 0
    assert event.boundary.layer == "layer1"


def test_successful_layer2_clears_token_anchor(monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    ledger = UsageLedger()
    history = _long_history()
    ledger.record(
        model="mock",
        usage=TokenUsage(input_tokens=180_000, output_tokens=10),
        messages=history,
        step=AgentStep(type="assistant", content="ok"),
    )
    assert ledger.anchor.active is True
    event = compact_context(history, model=SummaryModel(), usage=ledger)
    assert event.boundary.layer == "layer2"
    assert ledger.anchor.active is False


def test_summary_overflow_drops_oldest_groups_and_retries(monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)

    class OverflowThenOk(SummaryModel):
        def _reply(self, messages) -> AgentStep:
            self.calls += 1
            self.seen.append(list(messages))
            if self.calls == 1:
                raise RuntimeError("prompt too long")
            return AgentStep(type="assistant", content=SUMMARY_TEXT)

    model = OverflowThenOk()
    event = compact_context(_long_history(), model=model)
    assert model.calls == 2
    assert event.boundary.layer == "layer2"
    first = str(model.seen[0][1]["content"])
    second = str(model.seen[1][1]["content"])
    assert len(second) < len(first)


def test_circuit_breaker_stops_after_three_failures(monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    model = SummaryModel(error=RuntimeError("summary backend down"))
    breaker = CompactBreaker()
    history = _long_history()
    for _ in range(3):
        compact_context(history, model=model, breaker=breaker)
    assert model.calls == 3
    assert breaker.is_open() is True
    event = compact_context(history, model=model, breaker=breaker)
    assert model.calls == 3
    assert BREAKER_HINT in event.report.summary()
    assert "/compact" in event.report.notice


def test_recovery_marks_truncated_file_content() -> None:
    recovery = RecoveryState(files={"big.py": "z" * 30_000}, skills={"demo": "skill-body"})
    text = recovery.attachment_text(_echo_tools())
    assert "最近读过的文件" in text
    assert "已激活的技能" in text
    assert "可用工具" in text
    assert "内容已截断" in text
    assert "big.py" in text
    assert "demo" in text


def test_prompt_still_injects_memory_init_skills_and_mcp(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    memory = ProjectMemory(tmp_path)
    memory.create_note(
        "project",
        "project_knowledge",
        "Use pytest",
        "Run unit tests with pytest",
        "Use pytest.",
    )
    init_path = tmp_path / INIT_RELATIVE
    init_path.parent.mkdir(parents=True, exist_ok=True)
    init_path.write_text("# Project conventions\n\nHow to test\npytest\n", encoding="utf-8")
    skill_dir = tmp_path / ".microcode" / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: demo\n---\n# Demo\n\nDo the demo skill.\n",
        encoding="utf-8",
    )

    class Tools:
        def undiscovered_mcp_names(self) -> list[str]:
            return ["mcp_fake_echo"]

    prompt = build_system_prompt("You are MicroCode.", str(tmp_path), memory=memory, tools=Tools())
    assert "Use pytest" in prompt
    assert "Workspace init" in prompt
    assert "demo" in prompt
    assert "mcp_fake_echo" in prompt
    assert "read_file" in prompt


def _medium_history() -> list[dict]:
    messages: list[dict] = [{"role": "system", "content": "sys"}]
    for index in range(8):
        messages.append({"role": "user", "content": f"old task {index} please keep port 8080"})
        messages.append({"role": "assistant", "content": ("m" * 12_000) + f"-{index}"})
    messages.extend(
        [
            {"role": "user", "content": "recent"},
            {"role": "assistant", "content": "ok"},
            {"role": "user", "content": "continue"},
        ]
    )
    return messages


def test_slash_compact_tries_layer2_below_auto_line(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    model = SummaryModel()
    result = apply_local_command(
        "/compact",
        model=model,
        tools=_echo_tools(),
        messages=_medium_history(),
        cwd=str(tmp_path),
    )
    assert model.calls == 1
    assert result.handled is True
    assert result.messages is not None
    assert result.messages[1]["role"] == "user"
    assert "summarized conversation" in result.output
    assert "Primary Request and Intent" in str(result.messages[1]["content"])


def test_slash_compact_summary_writes_session_snapshot(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), _long_history())
    store.save(session)
    model = SummaryModel()
    result = apply_local_command(
        "/compact",
        model=model,
        tools=_echo_tools(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    loaded = store.load(session.id)
    assert result.messages is not None
    assert loaded.messages[1]["role"] == "user"
    assert "This conversation was compacted" in str(loaded.messages[1]["content"])
    assert "summarized conversation" in result.output
    assert "old task 0" not in str(loaded.messages)


def test_slash_compact_falls_back_without_summary_tags(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    blob = "z" * (SINGLE_RESULT_CHAR_LIMIT + 8)
    history = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "read"},
        {
            "role": "assistant_tool_call",
            "toolUseId": "1",
            "toolName": "read_file",
            "input": {"path": "big.txt"},
        },
        _tool_result("1", blob),
        {"role": "assistant", "content": "done"},
        {"role": "user", "content": "next"},
    ]
    session = store.create(str(tmp_path), history)
    store.save(session)
    model = SummaryModel(outputs=["no tags here"])
    result = apply_local_command(
        "/compact",
        model=model,
        tools=_echo_tools(),
        messages=session.messages,
        cwd=str(tmp_path),
        session=session,
        store=store,
    )
    loaded = store.load(session.id)
    assert result.messages is not None
    assert str(loaded.messages[3]["content"]).startswith(COMPACT_PREFIX)
    assert "local trim" in result.output
    follow = apply_local_command(
        "/status",
        model=model,
        tools=_echo_tools(),
        messages=loaded.messages,
        cwd=str(tmp_path),
        session=loaded,
        store=store,
    )
    assert follow.handled is True
    assert follow.output


class OverflowThenAnswer:
    def __init__(self) -> None:
        self.turn_calls = 0
        self.summary_calls = 0
        self.retry_messages: list | None = None

    def next_without_tools(self, messages, on_text_delta=None) -> AgentStep:
        self.summary_calls += 1
        return AgentStep(type="assistant", content=SUMMARY_TEXT)

    def next(self, messages, on_text_delta=None) -> AgentStep:
        self.turn_calls += 1
        if self.turn_calls == 1:
            raise RuntimeError("prompt too long")
        self.retry_messages = list(messages)
        return AgentStep(type="assistant", content="recovered")


def test_graph_overflow_compacts_and_retries(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    model = OverflowThenAnswer()
    messages = run_user_turn(
        model=model,
        tools=_echo_tools(),
        messages=_long_history(),
        user_text="keep going",
        cwd=str(tmp_path),
    )
    assert model.turn_calls == 2
    assert model.summary_calls >= 1
    assert model.retry_messages is not None
    assert any("This conversation was compacted" in str(item.get("content", "")) for item in model.retry_messages)
    assert messages[-1]["content"] == "recovered"


def test_loop_overflow_compacts_and_retries(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    model = OverflowThenAnswer()
    history = _long_history() + [{"role": "user", "content": "keep going"}]
    messages = run_agent_turn(
        model=model,
        tools=_echo_tools(),
        messages=history,
        cwd=str(tmp_path),
        engine="loop",
    )
    assert model.turn_calls == 2
    assert model.summary_calls >= 1
    assert model.retry_messages is not None
    assert any("This conversation was compacted" in str(item.get("content", "")) for item in model.retry_messages)
    assert messages[-1]["content"] == "recovered"


def test_graph_and_loop_spill_oversized_tool_results(tmp_path: Path) -> None:
    blob = "HEAD" + ("a" * SINGLE_RESULT_CHAR_LIMIT) + "TAIL"

    class SpillModel:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None) -> AgentStep:
            self.calls += 1
            if self.calls == 1:
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "spill-turn", "toolName": "read_file", "input": {"path": "big.txt"}}],
                )
            return AgentStep(type="assistant", content="done")

    tools = ToolRegistry(
        [
            ToolDefinition(
                name="read_file",
                description="read",
                input_schema={"type": "object"},
                validator=lambda value: value,
                run=lambda _input, _context: ToolResult(ok=True, output=blob),
            )
        ]
    )
    for engine in ("graph", "loop"):
        cwd = tmp_path / engine
        cwd.mkdir()
        messages = run_agent_turn(
            model=SpillModel(),
            tools=tools,
            messages=[{"role": "user", "content": "read big.txt"}],
            cwd=str(cwd),
            engine=engine,
        )
        stub = next(item for item in messages if item.get("role") == "tool_result")
        assert str(stub["content"]).startswith(COMPACT_PREFIX)
        saved = cwd / ".microcode" / "tool-results" / "spill-turn.txt"
        assert saved.is_file()
        assert saved.read_text(encoding="utf-8") == blob
