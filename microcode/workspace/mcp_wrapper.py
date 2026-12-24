from __future__ import annotations

import json
from typing import Any

import jsonschema

from microcode.agent.cancel import TurnCancelled
from microcode.tools.registry import ToolDefinition, ToolResult
from microcode.workspace.mcp_manager import McpManager

LOOSE_OBJECT_SCHEMA = {"type": "object", "additionalProperties": True}


def safe_segment(value: str) -> str:
    chars = [char.lower() if char.isalnum() else "_" for char in value]
    cleaned = "".join(chars).strip("_")
    return cleaned or "tool"


def wrapped_tool_name(server_name: str, remote_name: str) -> str:
    return f"mcp_{safe_segment(server_name)}_{safe_segment(remote_name)}"


def canonical_mcp_rule_tool(name: str) -> str:
    """Map legacy mcp__server__tool rule names onto mcp_server_tool."""

    if not name.startswith("mcp__"):
        return name
    rest = name[5:]
    server, separator, tool = rest.partition("__")
    if not separator:
        return f"mcp_{server}" if server else name
    return f"mcp_{server}_{tool}"


def mcp_argument_text(arguments: Any) -> str:
    """Stable single-line text used to match MCP permission rules."""

    payload = arguments if isinstance(arguments, dict) else {}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def tool_schema(descriptor: dict[str, Any]) -> dict[str, Any]:
    schema = descriptor.get("inputSchema") or descriptor.get("input_schema")
    if isinstance(schema, dict):
        return schema
    return dict(LOOSE_OBJECT_SCHEMA)


def validate_mcp_arguments(schema: dict[str, Any], arguments: Any) -> dict[str, Any] | None:
    """Return arguments when they match the schema. None means validation failed."""

    payload = arguments if isinstance(arguments, dict) else None
    if payload is None:
        return None
    try:
        jsonschema.validate(instance=payload, schema=schema)
    except jsonschema.exceptions.ValidationError:
        return None
    except jsonschema.exceptions.SchemaError:
        return payload
    return payload


def format_mcp_result(result: Any) -> ToolResult:
    if not isinstance(result, dict):
        return ToolResult(ok=True, output=json.dumps(result, ensure_ascii=False))
    parts: list[str] = []
    content = result.get("content")
    if isinstance(content, list):
        for block in content:
            rendered = _format_block(block)
            if rendered:
                parts.append(rendered)
    output = "\n".join(parts).strip() if parts else "(no output)"
    failed = bool(result.get("isError") or result.get("is_error"))
    return ToolResult(ok=not failed, output=output or "(no output)")


def wrap_mcp_tool(manager: McpManager, server_name: str, descriptor: dict[str, Any]) -> ToolDefinition:
    remote_name = str(descriptor.get("name") or "tool")
    wrapped = wrapped_tool_name(server_name, remote_name)
    schema = tool_schema(descriptor)

    def _run(
        input_data: Any,
        context: Any,
        *,
        _manager=manager,
        _server=server_name,
        _name=remote_name,
        _tool=wrapped,
        _schema=schema,
    ) -> ToolResult:
        payload = validate_mcp_arguments(_schema, input_data)
        if payload is None:
            return ToolResult(ok=False, output=f"MCP tool {_tool}: invalid arguments")
        subject = mcp_argument_text(payload)
        approve = getattr(context, "approve", None)
        if callable(approve) and not approve(
            f"Call MCP tool {_tool}?",
            kind="command",
            key=subject,
            tool=_tool,
        ):
            reject = getattr(context, "reject_text", None)
            message = reject(f"MCP tool {_tool}") if callable(reject) else f"User rejected MCP tool {_tool}"
            return ToolResult(ok=False, output=message)
        try:
            client = _manager.get_client(_server)
            result = client.call_tool(_name, payload, cancel=getattr(context, "cancel", None))
            return format_mcp_result(result)
        except TurnCancelled:
            raise
        except Exception as error:  # noqa: BLE001
            return ToolResult(ok=False, output=str(error))

    return ToolDefinition(
        name=wrapped,
        description=str(descriptor.get("description") or f"MCP tool {remote_name} from {server_name}"),
        input_schema=schema,
        validator=lambda value: value if isinstance(value, dict) else {},
        run=_run,
    )


def _format_block(block: Any) -> str:
    if not isinstance(block, dict):
        return json.dumps(block, ensure_ascii=False)
    kind = str(block.get("type") or "")
    if kind == "text":
        return str(block.get("text") or "")
    if kind == "image":
        mime = str(block.get("mimeType") or block.get("mime_type") or "image")
        return f"[image: {mime}]"
    if kind == "resource":
        resource = block.get("resource") if isinstance(block.get("resource"), dict) else block
        text = resource.get("text") if isinstance(resource, dict) else None
        if text:
            return str(text)
        uri = ""
        if isinstance(resource, dict):
            uri = str(resource.get("uri") or "")
        return f"[binary resource: {uri}]"
    return json.dumps(block, ensure_ascii=False)
