import time
from pathlib import Path

from microcode.agent.loop import run_agent_turn
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import (
    DEFAULT_TOOL_TIMEOUT_SECONDS,
    INTERNAL_TIMEOUT_LIMITS,
    MCP_INTERNAL_TIMEOUT_SECONDS,
    SUBAGENT_TIMEOUT_SECONDS,
    TIMEOUT_GRACE_SECONDS,
    ToolContext,
    ToolDefinition,
    ToolRegistry,
    ToolResult,
    execution_timeout_seconds,
    timeout_message,
)
from microcode.types import AgentStep, ChatMessage


class ScriptedModel:
    def __init__(self, steps: list[AgentStep], delay: float = 0.0) -> None:
        self._steps = steps
        self.calls = 0
        self.delay = delay

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        if self.delay:
            time.sleep(self.delay)
        step = self._steps[self.calls]
        self.calls += 1
        return step


def _slow_tool(name: str, delay: float) -> ToolDefinition:
    def run(_input: dict, _context: ToolContext) -> ToolResult:
        time.sleep(delay)
        return ToolResult(ok=True, output=f"{name}:done")

    return ToolDefinition(
        name=name,
        description=name,
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=run,
    )


def test_default_timeout_production_value_is_30_seconds() -> None:
    assert DEFAULT_TOOL_TIMEOUT_SECONDS == 30
    assert execution_timeout_seconds("slow_tool") == 30
    assert execution_timeout_seconds("read_file") == 30
    assert timeout_message("slow_tool", 30) == "slow_tool timed out after 30 seconds."


def test_default_timeout_returns_stable_failure(monkeypatch) -> None:
    monkeypatch.setattr("microcode.tools.registry.DEFAULT_TOOL_TIMEOUT_SECONDS", 0.2)
    registry = ToolRegistry([_slow_tool("slow_tool", 1.0)])
    result = registry.execute("slow_tool", {}, ToolContext(cwd="."))
    assert not result.ok
    assert result.output == "slow_tool timed out after 0.2 seconds."


def test_default_timeout_applies_on_loop_and_graph(monkeypatch) -> None:
    monkeypatch.setattr("microcode.tools.registry.DEFAULT_TOOL_TIMEOUT_SECONDS", 0.2)
    tools = ToolRegistry([_slow_tool("slow_tool", 1.0)])

    def run(engine: str) -> str:
        model = ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[{"id": "1", "toolName": "slow_tool", "input": {}}],
                ),
                AgentStep(type="assistant", content="done"),
            ]
        )
        messages = run_agent_turn(
            model=model,
            tools=tools,
            messages=[{"role": "user", "content": "go"}],
            cwd=".",
            engine=engine,
        )
        results = [item for item in messages if item.get("role") == "tool_result"]
        assert results
        return str(results[0]["content"])

    assert run("loop") == "slow_tool timed out after 0.2 seconds."
    assert run("graph") == "slow_tool timed out after 0.2 seconds."


def test_ask_or_approval_wait_is_excluded_from_timeout(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("microcode.tools.registry.DEFAULT_TOOL_TIMEOUT_SECONDS", 0.2)

    def slow_answer(_question: str) -> str:
        time.sleep(0.45)
        return "Python"

    asked = create_default_tool_registry().execute(
        "ask_user",
        {"question": "Language?"},
        ToolContext(cwd=str(tmp_path), on_ask_user=slow_answer),
    )
    assert asked.ok
    assert asked.output == "Python"

    def slow_approve(_summary: str) -> bool:
        time.sleep(0.45)
        return True

    written = create_default_tool_registry().execute(
        "write_file",
        {"path": "note.txt", "content": "ok\n"},
        ToolContext(cwd=str(tmp_path), on_approve=slow_approve),
    )
    assert written.ok
    assert (tmp_path / "note.txt").read_text(encoding="utf-8") == "ok\n"


def test_ask_or_approval_nested_wait_is_excluded_from_subagent_timeout(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr("microcode.tools.registry.SUBAGENT_TIMEOUT_SECONDS", 0.3)

    def slow_approve(_summary: str) -> bool:
        time.sleep(0.5)
        return True

    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "g1",
                        "toolName": "write_file",
                        "input": {"path": "notes.txt", "content": "hello\n"},
                    }
                ],
            ),
            AgentStep(type="assistant", content="Created notes.txt."),
        ]
    )
    result = create_default_tool_registry().execute(
        "task",
        {"description": "add note", "prompt": "create notes.txt", "agent_type": "general"},
        ToolContext(cwd=str(tmp_path), model=model, on_approve=slow_approve),
    )
    assert result.ok
    assert result.output == "Created notes.txt."
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "hello\n"


def test_subagent_production_timeout_is_120_seconds() -> None:
    assert SUBAGENT_TIMEOUT_SECONDS == 120
    assert execution_timeout_seconds("task") == 120
    assert execution_timeout_seconds("explore") == 120
    assert timeout_message("task", 120) == "task timed out after 120 seconds."


def test_subagent_timeout_returns_failure(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("microcode.tools.registry.SUBAGENT_TIMEOUT_SECONDS", 0.2)
    model = ScriptedModel(
        [AgentStep(type="assistant", content="too late")],
        delay=0.6,
    )
    task_result = create_default_tool_registry().execute(
        "task",
        {"description": "slow", "prompt": "wait", "agent_type": "plan"},
        ToolContext(cwd=str(tmp_path), model=model),
    )
    assert not task_result.ok
    assert task_result.output == "task timed out after 0.2 seconds."

    explore_model = ScriptedModel(
        [AgentStep(type="assistant", content="too late")],
        delay=0.6,
    )
    explore_result = create_default_tool_registry().execute(
        "explore",
        {"task": "wait"},
        ToolContext(cwd=str(tmp_path), model=explore_model),
    )
    assert not explore_result.ok
    assert explore_result.output == "explore timed out after 0.2 seconds."


def test_fallback_timeout_is_max_internal_plus_grace() -> None:
    assert TIMEOUT_GRACE_SECONDS == 5
    assert INTERNAL_TIMEOUT_LIMITS["run_command"] == 120
    assert INTERNAL_TIMEOUT_LIMITS["test_runner"] == 180
    assert INTERNAL_TIMEOUT_LIMITS["await_job"] == 120
    assert INTERNAL_TIMEOUT_LIMITS["git"] == 30
    assert INTERNAL_TIMEOUT_LIMITS["web_fetch"] == 20
    assert INTERNAL_TIMEOUT_LIMITS["web_search"] == 15
    assert MCP_INTERNAL_TIMEOUT_SECONDS == 60
    assert execution_timeout_seconds("run_command") == 125
    assert execution_timeout_seconds("test_runner") == 185
    assert execution_timeout_seconds("await_job") == 125
    assert execution_timeout_seconds("git") == 35
    assert execution_timeout_seconds("web_fetch") == 25
    assert execution_timeout_seconds("web_search") == 20
    assert execution_timeout_seconds("mcp_fake_echo") == 65
    assert execution_timeout_seconds("mcp__fake__echo") == 65


def test_fallback_timeout_cuts_off_after_grace(monkeypatch) -> None:
    monkeypatch.setattr(
        "microcode.tools.registry.INTERNAL_TIMEOUT_LIMITS",
        {**INTERNAL_TIMEOUT_LIMITS, "git": 0.2},
    )
    monkeypatch.setattr("microcode.tools.registry.TIMEOUT_GRACE_SECONDS", 0.1)
    registry = ToolRegistry([_slow_tool("git", 1.0)])
    result = registry.execute("git", {}, ToolContext(cwd="."))
    assert not result.ok
    assert result.output == "git timed out after 0.3 seconds."


def test_nested_cap_fails_parent_task_while_inner_tool_is_within_limit(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr("microcode.tools.registry.SUBAGENT_TIMEOUT_SECONDS", 0.3)
    monkeypatch.setattr("microcode.tools.registry.DEFAULT_TOOL_TIMEOUT_SECONDS", 5)

    original = create_default_tool_registry().find("list_files")
    assert original is not None

    def slow_list(_input: dict, _context: ToolContext) -> ToolResult:
        time.sleep(0.8)
        return ToolResult(ok=True, output="listed")

    from microcode.tools import list_files as list_files_module

    monkeypatch.setattr(
        list_files_module,
        "list_files_tool",
        ToolDefinition(
            name="list_files",
            description="list",
            input_schema={"type": "object", "properties": {}},
            validator=lambda value: value,
            run=slow_list,
        ),
    )
    monkeypatch.setattr(
        "microcode.tools.list_files_tool",
        list_files_module.list_files_tool,
    )

    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "p1", "toolName": "list_files", "input": {}}],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )
    result = create_default_tool_registry().execute(
        "task",
        {"description": "list", "prompt": "list files", "agent_type": "plan"},
        ToolContext(cwd=str(tmp_path), model=model),
    )
    assert not result.ok
    assert result.output == "task timed out after 0.3 seconds."
