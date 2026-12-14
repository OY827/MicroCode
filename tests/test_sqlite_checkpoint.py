import pytest
from langgraph.errors import GraphRecursionError

from microcode.agent.graph import compile_turn_graph
from microcode.agent.loop import run_agent_turn
from microcode.model.messages import to_langchain_messages
from microcode.session.graph_store import checkpoint_path, load_thread_messages, open_graph_saver
from microcode.tools.registry import ToolRegistry
from microcode.types import AgentStep


class CountingModel:
    def __init__(self) -> None:
        self.seen: list[int] = []

    def next(self, messages, on_text_delta=None) -> AgentStep:
        self.seen.append(len(messages))
        return AgentStep(type="assistant", content=f"n={len(messages)}")


def test_sqlite_thread_keeps_the_transcript(tmp_path) -> None:
    model = CountingModel()
    first = run_agent_turn(
        model=model,
        tools=ToolRegistry([]),
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "one"},
        ],
        cwd=str(tmp_path),
        thread_id="session-1",
    )
    assert model.seen == [2]
    assert first[-1]["content"] == "n=2"
    assert checkpoint_path(str(tmp_path)).is_file()
    assert load_thread_messages(str(tmp_path), "session-1") == first

    second = run_agent_turn(
        model=model,
        tools=ToolRegistry([]),
        messages=[{"role": "user", "content": "two"}],
        cwd=str(tmp_path),
        thread_id="session-1",
    )
    assert model.seen == [2, 4]
    assert second[-1]["content"] == "n=4"
    assert load_thread_messages(str(tmp_path), "session-1") == second

    third = run_agent_turn(
        model=model,
        tools=ToolRegistry([]),
        messages=[*second, {"role": "user", "content": "three"}],
        cwd=str(tmp_path),
        thread_id="session-1",
    )
    assert model.seen == [2, 4, 6]
    assert third[-1]["content"] == "n=6"


class ToolThenAnswer:
    def __init__(self) -> None:
        self.calls = 0

    def next(self, messages, on_text_delta=None) -> AgentStep:
        self.calls += 1
        if self.calls == 1:
            return AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "list_files", "input": {}}],
            )
        return AgentStep(type="assistant", content=f"calls={self.calls}")


def test_paused_turn_resumes_from_the_pending_node(tmp_path) -> None:
    model = ToolThenAnswer()
    messages = [{"role": "user", "content": "go"}]
    with open_graph_saver(str(tmp_path)) as saver:
        app = compile_turn_graph(
            model=model,
            tools=ToolRegistry([]),
            cwd=str(tmp_path),
            checkpointer=saver,
        )
        config = {"configurable": {"thread_id": "session-1"}, "recursion_limit": 1}
        with pytest.raises(GraphRecursionError):
            app.invoke(
                {
                    "messages": to_langchain_messages(messages),
                    "step": 0,
                    "pending": [],
                    "route": "model",
                    "outputs": None,
                },
                config=config,
            )
        paused = app.get_state(config)
    assert paused.next == ("tools",)
    assert paused.values["step"] == 1
    assert paused.values["route"] == "tools"

    result = run_agent_turn(
        model=model,
        tools=ToolRegistry([]),
        messages=messages,
        cwd=str(tmp_path),
        thread_id="session-1",
    )
    assert model.calls == 2
    assert any(item.get("content") == "Unknown tool: list_files" for item in result)
    assert result[-1]["content"] == "calls=2"


def test_new_message_runs_after_the_paused_turn_finishes(tmp_path) -> None:
    model = ToolThenAnswer()
    started = [{"role": "user", "content": "go"}]
    with open_graph_saver(str(tmp_path)) as saver:
        app = compile_turn_graph(
            model=model,
            tools=ToolRegistry([]),
            cwd=str(tmp_path),
            checkpointer=saver,
        )
        config = {"configurable": {"thread_id": "session-1"}, "recursion_limit": 1}
        with pytest.raises(GraphRecursionError):
            app.invoke(
                {
                    "messages": to_langchain_messages(started),
                    "step": 0,
                    "pending": [],
                    "route": "model",
                    "outputs": None,
                },
                config=config,
            )

    result = run_agent_turn(
        model=model,
        tools=ToolRegistry([]),
        messages=[*started, {"role": "user", "content": "next"}],
        cwd=str(tmp_path),
        thread_id="session-1",
    )
    tool_at = next(i for i, item in enumerate(result) if item.get("content") == "Unknown tool: list_files")
    next_user = next(
        i for i, item in enumerate(result) if item.get("role") == "user" and item.get("content") == "next"
    )
    assert tool_at < next_user
    assert model.calls == 3
    assert result[-1]["content"] == "calls=3"


def test_rewritten_system_prompt_keeps_the_message_after_a_pause(tmp_path) -> None:
    model = ToolThenAnswer()
    started = [{"role": "system", "content": "old prompt"}, {"role": "user", "content": "go"}]
    with open_graph_saver(str(tmp_path)) as saver:
        app = compile_turn_graph(
            model=model,
            tools=ToolRegistry([]),
            cwd=str(tmp_path),
            checkpointer=saver,
        )
        config = {"configurable": {"thread_id": "session-1"}, "recursion_limit": 1}
        with pytest.raises(GraphRecursionError):
            app.invoke(
                {
                    "messages": to_langchain_messages(started),
                    "step": 0,
                    "pending": [],
                    "route": "model",
                    "outputs": None,
                },
                config=config,
            )

    result = run_agent_turn(
        model=model,
        tools=ToolRegistry([]),
        messages=[
            {"role": "system", "content": "new prompt for the next question"},
            {"role": "user", "content": "go"},
            {"role": "user", "content": "next"},
        ],
        cwd=str(tmp_path),
        thread_id="session-1",
    )
    tool_at = next(i for i, item in enumerate(result) if item.get("content") == "Unknown tool: list_files")
    next_user = next(
        i for i, item in enumerate(result) if item.get("role") == "user" and item.get("content") == "next"
    )
    assert tool_at < next_user
    assert result[0] == {"role": "system", "content": "new prompt for the next question"}
    assert model.calls == 3
    assert result[-1]["content"] == "calls=3"


class TwoWrites:
    def __init__(self) -> None:
        self.calls = 0

    def next(self, messages, on_text_delta=None) -> AgentStep:
        self.calls += 1
        if self.calls == 1:
            return AgentStep(
                type="tool_calls",
                calls=[
                    {"id": "1", "toolName": "echo", "input": {"text": "first"}},
                    {"id": "2", "toolName": "echo", "input": {"text": "second"}},
                ],
            )
        return AgentStep(type="assistant", content="done")


def test_serial_resume_skips_calls_that_already_returned(tmp_path) -> None:
    from microcode.tools.registry import ToolDefinition, ToolResult

    ran: list[str] = []

    def run_echo(input_data: dict, _context) -> ToolResult:
        ran.append(str(input_data["text"]))
        return ToolResult(ok=True, output=str(input_data["text"]))

    tools = ToolRegistry(
        [
            ToolDefinition(
                name="echo",
                description="echo",
                input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
                validator=lambda value: value,
                run=run_echo,
            )
        ]
    )
    model = TwoWrites()
    messages = [{"role": "user", "content": "write both"}]
    with open_graph_saver(str(tmp_path)) as saver:
        app = compile_turn_graph(model=model, tools=tools, cwd=str(tmp_path), checkpointer=saver)
        config = {"configurable": {"thread_id": "session-1"}, "recursion_limit": 2}
        with pytest.raises(GraphRecursionError):
            app.invoke(
                {
                    "messages": to_langchain_messages(messages),
                    "step": 0,
                    "pending": [],
                    "route": "model",
                    "outputs": None,
                },
                config=config,
            )
        paused = app.get_state(config)
    assert paused.next == ("tools",)
    assert [call["id"] for call in paused.values["pending"]] == ["2"]
    assert ran == ["first"]

    result = run_agent_turn(
        model=model,
        tools=tools,
        messages=messages,
        cwd=str(tmp_path),
        thread_id="session-1",
    )
    assert ran == ["first", "second"]
    assert result[-1]["content"] == "done"
    assert model.calls == 2


def test_a_different_thread_starts_empty(tmp_path) -> None:
    model = CountingModel()
    run_agent_turn(
        model=model,
        tools=ToolRegistry([]),
        messages=[{"role": "user", "content": "one"}],
        cwd=str(tmp_path),
        thread_id="session-1",
    )
    run_agent_turn(
        model=model,
        tools=ToolRegistry([]),
        messages=[{"role": "user", "content": "other"}],
        cwd=str(tmp_path),
        thread_id="session-2",
    )
    assert model.seen == [1, 1]
    assert load_thread_messages(str(tmp_path), "missing") is None
