import time

from microcode.agent.loop import INTERRUPTED_MESSAGE, run_agent_turn
from microcode.tools.registry import ToolContext, ToolDefinition, ToolRegistry, ToolResult
from microcode.types import AgentStep, ChatMessage


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        step = self._steps[self.calls]
        self.calls += 1
        return step


def _tool(name: str, run) -> ToolDefinition:
    return ToolDefinition(
        name=name,
        description=name,
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=run,
    )


def _boom(_input: dict, _context: ToolContext) -> ToolResult:
    raise RuntimeError("boom")


def _interrupt(_input: dict, _context: ToolContext) -> ToolResult:
    raise KeyboardInterrupt()


def _slow(_input: dict, _context: ToolContext) -> ToolResult:
    time.sleep(0.6)
    return ToolResult(ok=True, output="late")


def _continue_after(tool_name: str, engine: str) -> list[ChatMessage]:
    tools = ToolRegistry([_tool(tool_name, _boom if tool_name == "boom" else _slow)])
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": tool_name, "input": {}}],
            ),
            AgentStep(type="assistant", content="continued"),
        ]
    )
    return run_agent_turn(
        model=model,
        tools=tools,
        messages=[{"role": "user", "content": "go"}],
        cwd=".",
        engine=engine,
    )


def test_execute_turns_uncaught_exception_into_failed_result() -> None:
    registry = ToolRegistry([_tool("boom", _boom)])
    result = registry.execute("boom", {}, ToolContext(cwd="."))
    assert not result.ok
    assert result.output == "boom error: boom"
    assert set(ToolResult.__dataclass_fields__) == {"ok", "output"}


def test_graph_and_loop_continue_after_uncaught_exception() -> None:
    for engine in ("graph", "loop"):
        messages = _continue_after("boom", engine)
        results = [item for item in messages if item.get("role") == "tool_result"]
        assert results[0]["content"] == "boom error: boom"
        assert results[0]["isError"] is True
        assert messages[-1] == {"role": "assistant", "content": "continued"}


def test_timeout_failure_lets_the_turn_continue(monkeypatch) -> None:
    monkeypatch.setattr("microcode.tools.registry.DEFAULT_TOOL_TIMEOUT_SECONDS", 0.2)
    for engine in ("graph", "loop"):
        messages = _continue_after("slow_tool", engine)
        results = [item for item in messages if item.get("role") == "tool_result"]
        assert results[0]["content"] == "slow_tool timed out after 0.2 seconds."
        assert results[0]["isError"] is True
        assert messages[-1] == {"role": "assistant", "content": "continued"}


def test_validation_failure_keeps_existing_error_shape() -> None:
    def validate(_value):
        raise ValueError("path is required")

    registry = ToolRegistry(
        [
            ToolDefinition(
                name="needs_path",
                description="needs_path",
                input_schema={"type": "object", "properties": {}},
                validator=validate,
                run=lambda _input, _context: ToolResult(ok=True, output="unused"),
            )
        ]
    )
    result = registry.execute("needs_path", {}, ToolContext(cwd="."))
    assert not result.ok
    assert result.output == "needs_path error: path is required"


def test_ok_false_keeps_original_output() -> None:
    registry = ToolRegistry(
        [_tool("echo", lambda _input, _context: ToolResult(ok=False, output="original failure"))]
    )
    result = registry.execute("echo", {}, ToolContext(cwd="."))
    assert not result.ok
    assert result.output == "original failure"


def test_interrupt_during_tool_ends_the_turn_on_graph_and_loop() -> None:
    tools = ToolRegistry([_tool("echo", _interrupt)])
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "echo", "input": {}}],
            ),
            AgentStep(type="assistant", content="should not run"),
        ]
    )
    for engine in ("graph", "loop"):
        messages = run_agent_turn(
            model=model,
            tools=tools,
            messages=[{"role": "user", "content": "go"}],
            cwd=".",
            engine=engine,
        )
        results = [item for item in messages if item.get("role") == "tool_result"]
        assert results[0]["content"] == INTERRUPTED_MESSAGE
        assert results[0]["isError"] is True
        assert messages[-1] == {"role": "assistant", "content": INTERRUPTED_MESSAGE}
        model.calls = 0


def test_interrupt_is_not_rewritten_as_execute_error() -> None:
    registry = ToolRegistry([_tool("echo", _interrupt)])
    try:
        registry.execute("echo", {}, ToolContext(cwd="."))
    except KeyboardInterrupt:
        return
    raise AssertionError("expected KeyboardInterrupt")
