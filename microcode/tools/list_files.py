from __future__ import annotations

from pathlib import Path

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from microcode.tools.registry import ToolResult, call_tool
from microcode.workspace.paths import resolve_tool_path

SKIP_NAMES = {".git", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".env", ".microcode"}


def _validate(input_data: dict) -> dict:
    if "path" in input_data and not isinstance(input_data["path"], str):
        raise ValueError("path must be a string")
    return {"path": input_data.get("path", ".")}


def _run(input_data: dict, context) -> ToolResult:
    target = resolve_tool_path(context, input_data["path"])
    if not target.exists():
        return ToolResult(ok=False, output=f"Path does not exist: {input_data['path']}")
    if target.is_file():
        return ToolResult(ok=True, output=f"file {Path(input_data['path']).name}")

    entries = sorted(target.iterdir(), key=lambda item: item.name.lower())
    lines = []
    for entry in entries:
        if entry.name in SKIP_NAMES:
            continue
        kind = "dir " if entry.is_dir() else "file"
        lines.append(f"{kind} {entry.name}")
    return ToolResult(ok=True, output="\n".join(lines[:200]) if lines else "(empty)")


@tool
def list_files(runtime: ToolRuntime, path: str = ".") -> str:
    """List files and directories relative to the workspace root."""

    return call_tool("list_files", {"path": path}, _validate, _run, runtime.context)


list_files_tool = list_files
