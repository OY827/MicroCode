from __future__ import annotations

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from microcode.tools.registry import ToolResult, call_tool, fields
from microcode.tools.task import run_subagent


def _validate(input_data: dict) -> dict:
    task = input_data.get("task") or input_data.get("prompt")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("task is required")
    return {"task": task.strip()}


def _run(input_data: dict, context) -> ToolResult:
    return run_subagent("explore", input_data["task"], context)


@tool
def explore(runtime: ToolRuntime, task: str = "", prompt: str | None = None) -> str:
    """Spawn a read-only sub-agent to search the workspace. It can list, tree, grep, find Python symbols, and read files, then returns a summary. Prefer task with agent_type=explore for new calls; this name is kept for compatibility."""

    return call_tool("explore", fields(task=task, prompt=prompt), _validate, _run, runtime.context)


explore_tool = explore
