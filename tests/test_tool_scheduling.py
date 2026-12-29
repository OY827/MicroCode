from __future__ import annotations

import pytest

from microcode.agent.scheduling import (
    call_is_concurrency_safe,
    plan_tool_batches,
    tool_call_predicate,
)
from microcode.tools import create_default_tool_registry
from microcode.tools.agent_tool import make_agent_tool
from microcode.tools.registry import (
    ToolDefinition,
    ToolRegistry,
    ToolResult,
    make_tool,
    tool_to_langchain,
)
from microcode.workspace.mcp_wrapper import wrap_mcp_tool


def _call(name: str, call_id: str, input_data: dict | None = None) -> dict:
    return {"id": call_id, "toolName": name, "input": input_data or {}}


def _ids(batches: list[list[dict]]) -> list[list[str]]:
    return [[str(call["id"]) for call in batch] for batch in batches]


def test_plan_tool_batches_groups_adjacent_safe_calls_in_model_order() -> None:
    calls = [
        _call("read_file", "1"),
        _call("read_file", "2"),
        _call("edit_file", "3"),
        _call("read_file", "4"),
        _call("read_file", "5"),
    ]
    batches = plan_tool_batches(calls, lambda call: call["toolName"] == "read_file")
    assert _ids(batches) == [["1", "2"], ["3"], ["4", "5"]]
    assert [call["id"] for batch in batches for call in batch] == ["1", "2", "3", "4", "5"]


def test_plan_tool_batches_keeps_read_edit_read_strict_order() -> None:
    calls = [_call("read_file", "A"), _call("edit_file", "B"), _call("read_file", "C")]
    batches = plan_tool_batches(calls, lambda call: call["toolName"] == "read_file")
    assert _ids(batches) == [["A"], ["B"], ["C"]]


def test_plan_tool_batches_handles_empty_single_safe_and_unsafe_lists() -> None:
    assert plan_tool_batches([], lambda _call: True) == []
    assert _ids(plan_tool_batches([_call("read_file", "1")], lambda _call: True)) == [["1"]]
    assert _ids(plan_tool_batches([_call("edit_file", "1")], lambda _call: False)) == [["1"]]
    assert _ids(
        plan_tool_batches(
            [_call("read_file", "1"), _call("read_file", "2")],
            lambda _call: True,
        )
    ) == [["1", "2"]]
    assert _ids(
        plan_tool_batches(
            [_call("edit_file", "1"), _call("edit_file", "2")],
            lambda _call: False,
        )
    ) == [["1"], ["2"]]


def test_plan_tool_batches_treats_a_broken_predicate_as_unsafe() -> None:
    calls = [_call("read_file", "1"), _call("read_file", "2")]

    def broken(_call: dict) -> bool:
        raise RuntimeError("bad declaration")

    assert _ids(plan_tool_batches(calls, broken)) == [["1"], ["2"]]


def test_builtin_read_only_tools_declare_concurrency_safe() -> None:
    tools = create_default_tool_registry()
    for name in (
        "list_files",
        "file_tree",
        "read_file",
        "grep_files",
        "find_symbols",
        "find_references",
        "ToolSearch",
    ):
        assert tools.is_concurrency_safe(name, {}) is True, name


def test_unsafe_builtin_unknown_and_mcp_tools_default_to_serial() -> None:
    tools = create_default_tool_registry()
    assert tools.is_concurrency_safe("Bash", {"command": "dir"}) is False
    assert tools.is_concurrency_safe("git", {"action": "status"}) is False
    assert tools.is_concurrency_safe("write_file", {"path": "a.txt"}) is False
    assert tools.is_concurrency_safe("missing_tool", {}) is False
    assert tools.is_concurrency_safe("run_command", {}) is False

    mcp_tool = wrap_mcp_tool(
        None,
        "demo",
        {
            "name": "search",
            "description": "MCP search",
            "inputSchema": {"type": "object", "properties": {}},
        },
    )
    assert mcp_tool.name == "mcp_demo_search"
    mcp_registry = ToolRegistry([mcp_tool])
    assert mcp_registry.is_concurrency_safe("mcp_demo_search", {}) is False


def test_tool_definition_and_make_tool_default_to_not_concurrency_safe() -> None:
    default_definition = ToolDefinition(
        name="echo",
        description="echo",
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=lambda _input, _context: ToolResult(ok=True, output="ok"),
    )
    assert default_definition.is_concurrency_safe({}) is False
    assert ToolRegistry([default_definition]).is_concurrency_safe("echo", {}) is False

    default_made = make_tool(
        name="echo_made",
        description="echo",
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=lambda _input, _context: ToolResult(ok=True, output="ok"),
    )
    assert default_made.is_concurrency_safe({}) is False

    safe_made = make_tool(
        name="safe_read",
        description="safe read",
        input_schema={"type": "object", "properties": {}},
        validator=lambda value: value,
        run=lambda _input, _context: ToolResult(ok=True, output="ok"),
        is_concurrency_safe=lambda input_data: input_data.get("mode") != "unsafe",
    )
    registry = ToolRegistry([safe_made])
    assert registry.is_concurrency_safe("safe_read", {"mode": "read"}) is True
    assert registry.is_concurrency_safe("safe_read", {"mode": "unsafe"}) is False
    assert call_is_concurrency_safe(registry, _call("safe_read", "1", {"mode": "read"})) is True
    assert tool_call_predicate(registry)(_call("safe_read", "1", {"mode": "unsafe"})) is False

    wrapped = tool_to_langchain(safe_made)
    predicate = getattr(wrapped, "_microcode_is_concurrency_safe", None)
    assert callable(predicate)
    assert predicate({"mode": "read"}) is True


@pytest.mark.parametrize(
    ("input_data", "expected"),
    [
        ({"subagent_type": "explore"}, True),
        ({"subagent_type": "plan"}, True),
        ({"subagent_type": "general"}, False),
        ({"subagent_type": "general-purpose"}, False),
        ({"subagent_type": ""}, False),
        ({}, False),
        ({"subagent_type": "explore", "run_in_background": True}, False),
        ({"subagent_type": "explore", "run_in_background": False}, True),
        ({"subagent_type": "plan", "run_in_background": "false"}, False),
    ],
)
def test_agent_tool_declares_conditional_concurrency_safety(
    tmp_path, input_data: dict, expected: bool
) -> None:
    registry = ToolRegistry([make_agent_tool(str(tmp_path))])
    assert registry.is_concurrency_safe("Agent", input_data) is expected


def test_agent_concurrency_safety_works_in_default_registry_before_discovery(tmp_path) -> None:
    registry = create_default_tool_registry(str(tmp_path))
    assert registry.is_concurrency_safe("Agent", {"subagent_type": "explore"}) is True
    assert registry.is_concurrency_safe("Agent", {"subagent_type": "general"}) is False
    assert registry.is_concurrency_safe(
        "Agent", {"subagent_type": "explore", "run_in_background": True}
    ) is False


def test_plan_tool_batches_with_agent_predicate(tmp_path) -> None:
    registry = ToolRegistry([make_agent_tool(str(tmp_path))])
    calls = [
        _call("Agent", "1", {"subagent_type": "explore"}),
        _call("Agent", "2", {"subagent_type": "plan"}),
        _call("Agent", "3", {"subagent_type": "general"}),
        _call("Agent", "4", {"subagent_type": "explore", "run_in_background": True}),
    ]
    batches = plan_tool_batches(calls, tool_call_predicate(registry))
    assert _ids(batches) == [["1", "2"], ["3"], ["4"]]
