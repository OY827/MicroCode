from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from microcode.tools.registry import ToolDefinition, ToolRegistry
from microcode.tools.tool_search import make_tool_search
from microcode.workspace.mcp_catalog import McpCatalog
from microcode.workspace.mcp_client import McpClient
from microcode.workspace.mcp_manager import McpManager
from microcode.workspace.mcp_wrapper import mcp_argument_text, wrap_mcp_tool

MCP_CONFIG_NAME = "mcp.json"
_ENV_VAR = re.compile(r"\$\{([^}]+)\}")


class McpConfigError(ValueError):
    """The workspace MCP file exists but cannot be used."""


@dataclass
class McpServerStatus:
    name: str
    command: str
    status: str
    tool_count: int = 0
    error: str | None = None
    protocol: str | None = None


@dataclass
class McpBundle:
    tools: list[ToolDefinition] = field(default_factory=list)
    statuses: list[McpServerStatus] = field(default_factory=list)
    _clients: list[McpClient] = field(default_factory=list)
    _manager: McpManager | None = None
    catalog: McpCatalog | None = None

    def close(self) -> None:
        if self._manager is not None:
            self._manager.close()
        else:
            for client in self._clients:
                client.close()
        self._clients.clear()
        self._manager = None

    def format_status(self) -> str:
        if not self.statuses:
            return "No MCP servers. Add .microcode/mcp.json"
        lines = []
        for item in self.statuses:
            extra = f"  {item.error}" if item.error else ""
            lines.append(
                f"{item.name}  {item.status}  tools={item.tool_count}  "
                f"protocol={item.protocol or '-'}{extra}"
            )
        return "\n".join(lines)


def expand_vars(value: str) -> str:
    """Replace ${VAR} with the current environment value, or keep the original text."""

    def replace(match: re.Match[str]) -> str:
        found = os.environ.get(match.group(1))
        return found if found is not None else match.group(0)

    return _ENV_VAR.sub(replace, value)


def expand_config(config: dict[str, Any]) -> dict[str, Any]:
    expanded = dict(config)
    for field_name in ("env", "headers"):
        raw = config.get(field_name)
        if isinstance(raw, dict):
            expanded[field_name] = {str(key): expand_vars(str(value)) for key, value in raw.items()}
    return expanded


def load_mcp_servers(cwd: str | Path) -> dict[str, dict[str, Any]]:
    path = Path(cwd) / ".microcode" / MCP_CONFIG_NAME
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise McpConfigError(f"Invalid MCP config: {error}") from error
    except json.JSONDecodeError as error:
        raise McpConfigError(f"Invalid MCP config: {error.msg}") from error
    if not isinstance(data, dict):
        raise McpConfigError("Invalid MCP config: root must be an object")
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        raise McpConfigError("Invalid MCP config: mcpServers must be an object")
    loaded: dict[str, dict[str, Any]] = {}
    for name, value in servers.items():
        if not isinstance(value, dict):
            raise McpConfigError(f'Invalid MCP config: server "{name}" must be an object')
        loaded[str(name)] = value
    return loaded


def connect_mcp(cwd: str, servers: dict[str, dict[str, Any]] | None = None) -> McpBundle:
    bundle = McpBundle()
    if servers is None:
        try:
            configured = load_mcp_servers(cwd)
        except McpConfigError as error:
            bundle.statuses.append(
                McpServerStatus(name="mcp.json", command="", status="error", error=str(error))
            )
            return bundle
    else:
        configured = servers
    manager = McpManager(cwd)
    bundle._manager = manager
    for name, raw in configured.items():
        config = expand_config(raw if isinstance(raw, dict) else {})
        command = str(config.get("command") or config.get("url") or "")
        if config.get("enabled") is False:
            bundle.statuses.append(McpServerStatus(name=name, command=command, status="disabled"))
            continue
        if not str(config.get("command") or "").strip() and not str(config.get("url") or "").strip():
            bundle.statuses.append(
                McpServerStatus(
                    name=name,
                    command=command,
                    status="error",
                    error=f'MCP "{name}" has neither command nor url',
                )
            )
            continue
        try:
            client = manager.connect(name, config)
            descriptors = client.list_tools()
            for descriptor in descriptors:
                bundle.tools.append(wrap_mcp_tool(manager, name, descriptor))
            bundle.statuses.append(
                McpServerStatus(
                    name=name,
                    command=command,
                    status="connected",
                    tool_count=len(descriptors),
                    protocol=client.protocol,
                )
            )
        except Exception as error:  # noqa: BLE001
            failed = manager._clients.get(name)
            if failed is not None:
                manager._close_one(failed)
            bundle.statuses.append(
                McpServerStatus(
                    name=name,
                    command=command,
                    status="error",
                    error=str(error),
                )
            )
    bundle._clients = manager.clients
    if bundle.tools:
        bundle.catalog = McpCatalog(bundle.tools)
    return bundle


def attach_mcp_tools(registry: ToolRegistry, bundle: McpBundle) -> None:
    """Add deferred MCP tools and ToolSearch to a registry."""

    catalog = registry.mcp_catalog
    if catalog is None:
        catalog = bundle.catalog if bundle.catalog is not None else McpCatalog()
        registry.mcp_catalog = catalog
        registry.add(make_tool_search(catalog, registry))
    if not bundle.tools:
        return
    bundle.catalog = catalog
    for tool in bundle.tools:
        catalog.add(tool)
        registry.add(tool)
    registry.invalidate()


__all__ = [
    "McpBundle",
    "McpConfigError",
    "McpServerStatus",
    "connect_mcp",
    "expand_config",
    "expand_vars",
    "load_mcp_servers",
    "attach_mcp_tools",
    "mcp_argument_text",
]
