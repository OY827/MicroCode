import time

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatResult

from microcode.agent.graph import compile_turn_graph
from microcode.agent.loop import INTERRUPTED_MESSAGE, run_agent_turn
from microcode.model.langchain import LangChainModelAdapter
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
from tests.test_lc_model import ScriptedChatModel


def _echo_registry() -> ToolRegistry:
    def run_echo(input_data: dict, _context) -> ToolResult:
        return ToolResult(ok=True, output=f"echo:{input_data['text']}")

    return ToolRegistry(
        [
            ToolDefinition(
                name="echo",
                description="echo tool",
                input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
                validator=lambda value: value,
                run=run_echo,
            )
        ]
    )


def _adapter(replies: list, tools: ToolRegistry) -> LangChainModelAdapter:
    return LangChainModelAdapter(ScriptedChatModel(replies=list(replies)), tools, stream=False)


def _both(replies: list, tools: ToolRegistry, messages: list, **kwargs):
    shared = dict(tools=tools, messages=list(messages), cwd=".", **kwargs)
    loop = run_agent_turn(model=_adapter(replies, tools), engine="loop", **shared)
    graph = run_agent_turn(model=_adapter(replies, tools), engine="graph", **shared)
    assert graph == loop
    return loop


def test_graph_matches_loop_on_tool_then_answer() -> None:
    replies = [
        AIMessage(
            content="",
            tool_calls=[{"name": "echo", "args": {"text": "hi"}, "id": "1", "type": "tool_call"}],
        ),
        AIMessage(content="done"),
    ]
    messages = _both(replies, _echo_registry(), [{"role": "user", "content": "say hi"}])
    assert messages[-1]["content"] == "done"
    assert any(item["role"] == "tool_result" and item["content"] == "echo:hi" for item in messages)


def test_graph_matches_loop_on_unknown_tool() -> None:
    replies = [
        AIMessage(
            content="",
            tool_calls=[{"name": "missing", "args": {}, "id": "1", "type": "tool_call"}],
        ),
        AIMessage(content="could not find it"),
    ]
    messages = _both(replies, _echo_registry(), [{"role": "user", "content": "do a thing"}])
    result = next(item for item in messages if item["role"] == "tool_result")
    assert result["isError"] is True
    assert "Unknown tool" in result["content"]


def test_graph_matches_loop_on_model_error() -> None:
    class Exploding(BaseChatModel):
        @property
        def _llm_type(self) -> str:
            return "exploding"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
            raise RuntimeError("401 unauthorized")

    def run(engine: str):
        return run_agent_turn(
            model=LangChainModelAdapter(Exploding(), _echo_registry(), stream=False),
            tools=_echo_registry(),
            messages=[{"role": "user", "content": "hello"}],
            cwd=".",
            engine=engine,
        )

    loop = run("loop")
    graph = run("graph")
    assert graph == loop
    assert "401 unauthorized" in graph[-1]["content"]


def test_graph_matches_loop_on_max_steps() -> None:
    replies = [
        AIMessage(
            content="",
            tool_calls=[{"name": "echo", "args": {"text": "hi"}, "id": "1", "type": "tool_call"}],
        ),
        AIMessage(content="should not run"),
    ]
    messages = _both(replies, _echo_registry(), [{"role": "user", "content": "say hi"}], max_steps=1)
    assert messages[-1]["content"] == "Reached the maximum tool step limit for this turn."
    assert any(item["role"] == "tool_result" for item in messages)


def test_graph_matches_loop_on_interrupt() -> None:
    class InterruptChat(BaseChatModel):
        @property
        def _llm_type(self) -> str:
            return "interrupt"

        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
            raise KeyboardInterrupt()

    def run(engine: str):
        return run_agent_turn(
            model=LangChainModelAdapter(InterruptChat(), _echo_registry(), stream=False),
            tools=_echo_registry(),
            messages=[{"role": "user", "content": "hello"}],
            cwd=".",
            engine=engine,
        )

    assert run("graph") == run("loop")
    assert run("graph")[-1]["content"] == INTERRUPTED_MESSAGE


def test_graph_streams_like_the_loop() -> None:
    replies = [AIMessage(content="Hello")]

    def run(engine: str):
        deltas: list[str] = []
        printed: list[str] = []
        messages = run_agent_turn(
            model=LangChainModelAdapter(ScriptedChatModel(replies=list(replies)), _echo_registry(), stream=True),
            tools=_echo_registry(),
            messages=[{"role": "user", "content": "hi"}],
            cwd=".",
            engine=engine,
            on_text_delta=deltas.append,
            on_assistant_message=printed.append,
        )
        return messages, deltas, printed

    loop_messages, loop_deltas, loop_printed = run("loop")
    graph_messages, graph_deltas, graph_printed = run("graph")
    assert graph_messages == loop_messages
    assert graph_deltas == loop_deltas == ["Hello", "\n"]
    assert graph_printed == loop_printed == []


def _timed_tool(name: str, marks: dict, *, concurrency_safe: bool = False) -> ToolDefinition:
    def run(_input, _context) -> ToolResult:
        marks.setdefault(name, {})["start"] = time.perf_counter()
        time.sleep(0.15)
        marks[name]["end"] = time.perf_counter()
        return ToolResult(ok=True, output=name)

    return ToolDefinition(
        name=name,
        description=name,
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=run,
        is_concurrency_safe=(lambda _input: True) if concurrency_safe else (lambda _input: False),
    )


def test_read_only_tools_run_in_parallel_and_keep_call_order() -> None:
    marks: dict = {}
    tools = ToolRegistry(
        [_timed_tool("list_files", marks, concurrency_safe=True), _timed_tool("read_file", marks, concurrency_safe=True)]
    )
    model = ScriptedChatModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "list_files", "args": {}, "id": "1", "type": "tool_call"},
                    {"name": "read_file", "args": {}, "id": "2", "type": "tool_call"},
                ],
            ),
            AIMessage(content="done"),
        ]
    )
    messages = run_agent_turn(
        model=LangChainModelAdapter(model, tools, stream=False),
        tools=tools,
        messages=[{"role": "user", "content": "look"}],
        cwd=".",
        engine="graph",
    )
    names = [item["toolName"] for item in messages if item["role"] == "tool_result"]
    assert names == ["list_files", "read_file"]
    assert marks["read_file"]["start"] < marks["list_files"]["end"]


def test_parallel_interrupt_keeps_the_sibling_and_ends_the_turn() -> None:
    def listed(_input, _context) -> ToolResult:
        return ToolResult(ok=True, output="listed")

    def stopped(_input, _context) -> ToolResult:
        raise KeyboardInterrupt()

    tools = ToolRegistry(
        [
            ToolDefinition(
                name="list_files",
                description="list",
                input_schema={"type": "object", "properties": {}},
                validator=lambda value: value,
                run=listed,
                is_concurrency_safe=lambda _input: True,
            ),
            ToolDefinition(
                name="read_file",
                description="read",
                input_schema={"type": "object", "properties": {}},
                validator=lambda value: value,
                run=stopped,
                is_concurrency_safe=lambda _input: True,
            ),
        ]
    )
    model = ScriptedChatModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "list_files", "args": {}, "id": "1", "type": "tool_call"},
                    {"name": "read_file", "args": {}, "id": "2", "type": "tool_call"},
                ],
            ),
            AIMessage(content="should not run"),
        ]
    )
    messages = run_agent_turn(
        model=LangChainModelAdapter(model, tools, stream=False),
        tools=tools,
        messages=[{"role": "user", "content": "look"}],
        cwd=".",
        engine="graph",
    )
    results = [item for item in messages if item["role"] == "tool_result"]
    assert [item["toolName"] for item in results] == ["list_files", "read_file"]
    assert results[0]["content"] == "listed"
    assert results[0]["isError"] is False
    assert results[1]["content"] == INTERRUPTED_MESSAGE
    assert results[1]["isError"] is True
    assert messages[-1] == {"role": "assistant", "content": INTERRUPTED_MESSAGE}
    assert model.cursor == 1


def test_a_tool_round_keeps_thinking_for_the_next_model_call() -> None:
    from microcode.model.messages import to_langchain_messages
    from microcode.types import AgentStep

    thinking = [{"type": "thinking", "thinking": "look around", "signature": "sig-1"}]
    seen: list[list] = []

    class ThinkThenAnswer:
        def next(self, messages, on_text_delta=None) -> AgentStep:
            seen.append(list(messages))
            if len(seen) == 1:
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "1", "toolName": "echo", "input": {"text": "hi"}}],
                    thinking=thinking,
                )
            return AgentStep(type="assistant", content="done")

    messages = run_agent_turn(
        model=ThinkThenAnswer(),
        tools=_echo_registry(),
        messages=[{"role": "user", "content": "say hi"}],
        cwd=".",
        engine="graph",
    )
    call = next(item for item in seen[1] if item["role"] == "assistant_tool_call")
    assert call["thinking"] == thinking
    outbound = to_langchain_messages(seen[1])
    assistant = next(item for item in outbound if getattr(item, "tool_calls", None))
    assert assistant.content == thinking
    assert messages[-1]["content"] == "done"


def test_a_write_keeps_the_batch_serial() -> None:
    marks: dict = {}
    tools = ToolRegistry([_timed_tool("list_files", marks, concurrency_safe=True), _timed_tool("echo", marks)])
    model = ScriptedChatModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "list_files", "args": {}, "id": "1", "type": "tool_call"},
                    {"name": "echo", "args": {}, "id": "2", "type": "tool_call"},
                ],
            ),
            AIMessage(content="done"),
        ]
    )
    run_agent_turn(
        model=LangChainModelAdapter(model, tools, stream=False),
        tools=tools,
        messages=[{"role": "user", "content": "look"}],
        cwd=".",
        engine="graph",
    )
    assert marks["echo"]["start"] >= marks["list_files"]["end"]


def test_each_subagent_compiles_its_own_graph() -> None:
    from microcode.model.mock import MockModelAdapter
    from microcode.tools import create_subagent_tool_registry
    from microcode.agents.loader import get_loader

    compiled = []
    for agent_type in ("explore", "plan", "general"):
        spec = get_loader(".").get(agent_type)
        app = compile_turn_graph(
            model=MockModelAdapter(),
            tools=create_subagent_tool_registry(None if agent_type == "general" else None),
            cwd=".",
            max_steps=spec.max_turns if spec is not None else 15,
            permission_mode="ask",
        )
        compiled.append(app)
    assert len({id(app) for app in compiled}) == 3
