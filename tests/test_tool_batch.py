import time

from langchain_core.messages import AIMessage

from microcode.agent.loop import run_agent_turn
from microcode.model.langchain import LangChainModelAdapter
from microcode.tools.registry import ToolDefinition, ToolRegistry, ToolResult
from tests.test_lc_model import ScriptedChatModel


def _timed_tool(name: str, marks: dict, delay: float = 0.15) -> ToolDefinition:
    def run(_input, _context) -> ToolResult:
        marks.setdefault(name, {})
        marks[name]["start"] = time.perf_counter()
        time.sleep(delay)
        marks[name]["end"] = time.perf_counter()
        marks.setdefault("order", []).append(name)
        return ToolResult(ok=True, output=name)

    return ToolDefinition(
        name=name,
        description=name,
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=run,
    )


def _run(tools: ToolRegistry, calls: list[dict]) -> list:
    model = ScriptedChatModel(
        replies=[
            AIMessage(content="", tool_calls=calls),
            AIMessage(content="done"),
        ]
    )
    return run_agent_turn(
        model=LangChainModelAdapter(model, tools, stream=False),
        tools=tools,
        messages=[{"role": "user", "content": "go"}],
        cwd=".",
        engine="graph",
    )


def _result_names(messages: list) -> list[str]:
    return [item["toolName"] for item in messages if item["role"] == "tool_result"]


def test_read_parallel_overlaps_and_keeps_call_order() -> None:
    marks: dict = {}
    tools = ToolRegistry([_timed_tool("list_files", marks), _timed_tool("read_file", marks)])
    messages = _run(
        tools,
        [
            {"name": "list_files", "args": {}, "id": "1", "type": "tool_call"},
            {"name": "read_file", "args": {}, "id": "2", "type": "tool_call"},
        ],
    )
    assert _result_names(messages) == ["list_files", "read_file"]
    assert marks["read_file"]["start"] < marks["list_files"]["end"]
    assert marks["list_files"]["start"] < marks["read_file"]["end"]


def test_mixed_batch_reads_first_then_writes_and_keeps_call_order() -> None:
    marks: dict = {}
    tools = ToolRegistry(
        [
            _timed_tool("echo", marks, delay=0.05),
            _timed_tool("list_files", marks),
            _timed_tool("read_file", marks),
        ]
    )
    messages = _run(
        tools,
        [
            {"name": "echo", "args": {}, "id": "1", "type": "tool_call"},
            {"name": "list_files", "args": {}, "id": "2", "type": "tool_call"},
            {"name": "read_file", "args": {}, "id": "3", "type": "tool_call"},
        ],
    )
    assert _result_names(messages) == ["echo", "list_files", "read_file"]
    assert marks["read_file"]["start"] < marks["list_files"]["end"]
    assert marks["echo"]["start"] >= marks["list_files"]["end"]
    assert marks["echo"]["start"] >= marks["read_file"]["end"]


def test_write_class_tools_stay_serial_and_are_not_reads() -> None:
    marks: dict = {}
    tools = ToolRegistry(
        [
            _timed_tool("code_review", marks, delay=0.08),
            _timed_tool("git", marks, delay=0.08),
            _timed_tool("load_skill", marks, delay=0.08),
        ]
    )
    messages = _run(
        tools,
        [
            {"name": "code_review", "args": {}, "id": "1", "type": "tool_call"},
            {"name": "git", "args": {}, "id": "2", "type": "tool_call"},
            {"name": "load_skill", "args": {}, "id": "3", "type": "tool_call"},
        ],
    )
    assert _result_names(messages) == ["code_review", "git", "load_skill"]
    assert marks["git"]["start"] >= marks["code_review"]["end"]
    assert marks["load_skill"]["start"] >= marks["git"]["end"]


def test_single_tool_and_single_read_keep_serial_execution() -> None:
    marks: dict = {}
    tools = ToolRegistry([_timed_tool("list_files", marks), _timed_tool("echo", marks, delay=0.05)])
    single = _run(tools, [{"name": "list_files", "args": {}, "id": "1", "type": "tool_call"}])
    assert _result_names(single) == ["list_files"]

    marks.clear()
    mixed = _run(
        tools,
        [
            {"name": "list_files", "args": {}, "id": "1", "type": "tool_call"},
            {"name": "echo", "args": {}, "id": "2", "type": "tool_call"},
        ],
    )
    assert _result_names(mixed) == ["list_files", "echo"]
    assert marks["echo"]["start"] >= marks["list_files"]["end"]
