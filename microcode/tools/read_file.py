from __future__ import annotations

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from microcode.tools.registry import ToolResult, call_tool
from microcode.workspace.paths import resolve_tool_path

DEFAULT_READ_LIMIT = 8000


def _validate(input_data: dict) -> dict:
    path = input_data.get("path")
    if not isinstance(path, str) or not path:
        raise ValueError("path is required")
    offset = int(input_data.get("offset", 0))
    limit = int(input_data.get("limit", DEFAULT_READ_LIMIT))
    if offset < 0:
        raise ValueError("offset must be >= 0")
    if limit < 1:
        raise ValueError("limit must be >= 1")
    return {"path": path, "offset": offset, "limit": limit}


def _run(input_data: dict, context) -> ToolResult:
    target = resolve_tool_path(context, input_data["path"])
    try:
        content = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return ToolResult(
            ok=False,
            output=f"File {input_data['path']} appears to be binary. Cannot read as text.",
        )
    except OSError as error:
        return ToolResult(ok=False, output=str(error))

    offset = input_data["offset"]
    limit = input_data["limit"]
    end = min(len(content), offset + limit)
    chunk = content[offset:end]
    truncated = end < len(content)
    header = "\n".join(
        [
            f"FILE: {input_data['path']}",
            f"OFFSET: {offset}",
            f"END: {end}",
            f"TOTAL_CHARS: {len(content)}",
            f"TRUNCATED: {'yes' if truncated else 'no'}",
            "",
        ]
    )
    return ToolResult(ok=True, output=header + chunk)


@tool
def read_file(
    path: str,
    runtime: ToolRuntime,
    offset: int = 0,
    limit: int = DEFAULT_READ_LIMIT,
) -> str:
    """Read a UTF-8 text file relative to the workspace root."""

    return call_tool(
        "read_file",
        {"path": path, "offset": offset, "limit": limit},
        _validate,
        _run,
        runtime.context,
    )


read_file_tool = read_file
