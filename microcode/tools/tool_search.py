from __future__ import annotations

import json
from typing import Any

from microcode.tools.registry import ToolContext, ToolResult, make_tool
from microcode.workspace.mcp_catalog import McpCatalog

DEFAULT_MAX_RESULTS = 5


def _validate(input_data: dict) -> dict:
    query = input_data.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query is required")
    raw = input_data.get("max_results", DEFAULT_MAX_RESULTS)
    if isinstance(raw, bool):
        raise ValueError("max_results must be an integer")
    if isinstance(raw, float) and raw.is_integer():
        raw = int(raw)
    if not isinstance(raw, int) or raw < 1:
        raise ValueError("max_results must be a positive integer")
    return {"query": query.strip(), "max_results": raw}


def make_tool_search(catalog: McpCatalog, registry: Any):
    def _run(input_data: dict, context: ToolContext) -> ToolResult:
        from microcode.tools.agent_tool import refresh_agent_tool

        control = ""
        if hasattr(context, "control_root"):
            control = context.control_root()
        refresh_agent_tool(
            registry,
            control or getattr(context, "cwd", None) or getattr(registry, "cwd", None),
        )
        hits = catalog.search(input_data["query"], limit=int(input_data["max_results"]))
        catalog.mark_discovered([str(tool.name) for tool in hits])
        invalidate = getattr(registry, "invalidate", None)
        if callable(invalidate):
            invalidate()
        payload = [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
            }
            for tool in hits
        ]
        if not payload:
            return ToolResult(ok=True, output="No tools matched.")
        return ToolResult(ok=True, output=json.dumps(payload, ensure_ascii=False))

    return make_tool(
        name="ToolSearch",
        description=(
            "Search deferred tools by name or description, including MCP tools and Agent. "
            "Use select:name1,name2 for exact names. "
            "Matched tools become available on the next model call."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Keyword query, or select:tool_name for exact lookup.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum matches to return. Default 5.",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        validator=_validate,
        run=_run,
        is_concurrency_safe=lambda _input: True,
    )
