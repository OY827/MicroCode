from __future__ import annotations

from microcode.workspace.edit import apply_file_change
from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from microcode.tools.registry import ToolResult, call_tool


def _validate(input_data: dict) -> dict:
    path = input_data.get("path")
    content = input_data.get("content")
    if not isinstance(path, str) or not path:
        raise ValueError("path is required")
    if not isinstance(content, str):
        raise ValueError("content must be a string")
    return {"path": path, "content": content}


def _run(input_data: dict, context) -> ToolResult:
    return apply_file_change(context, input_data["path"], input_data["content"])


@tool
def write_file(path: str, content: str, runtime: ToolRuntime) -> str:
    """Create or overwrite a UTF-8 text file relative to the workspace root."""

    return call_tool("write_file", {"path": path, "content": content}, _validate, _run, runtime.context)


write_file_tool = write_file
