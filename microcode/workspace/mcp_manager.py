from __future__ import annotations

import logging
from typing import Any

from microcode.workspace.mcp_client import McpClient, unwrap_error

logger = logging.getLogger(__name__)


class McpManager:
    """Own many MCP clients. Transport details stay in McpClient."""

    def __init__(self, cwd: str) -> None:
        self.cwd = cwd
        self._clients: dict[str, McpClient] = {}
        self._configs: dict[str, dict[str, Any]] = {}

    @property
    def clients(self) -> list[McpClient]:
        return list(self._clients.values())

    def remember(self, name: str, config: dict[str, Any]) -> None:
        self._configs[name] = config

    def connect(self, name: str, config: dict[str, Any]) -> McpClient:
        self.remember(name, config)
        return self.get_client(name)

    def get_client(self, name: str) -> McpClient:
        config = self._configs.get(name)
        if config is None:
            raise RuntimeError(f'MCP "{name}" is not configured')
        current = self._clients.get(name)
        if current is not None and current.is_alive():
            return current
        if current is not None:
            self._close_one(current)
        client = McpClient(name, config, self.cwd)
        client.start()
        self._clients[name] = client
        return client

    def close(self) -> None:
        for client in list(self._clients.values()):
            self._close_one(client)
        self._clients.clear()

    def _close_one(self, client: McpClient) -> None:
        try:
            client.close()
        except Exception as error:  # noqa: BLE001
            logger.info("MCP close failed for %s: %s", client.server_name, unwrap_error(error))
        self._clients.pop(client.server_name, None)
