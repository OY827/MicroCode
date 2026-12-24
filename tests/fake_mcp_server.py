"""Minimal newline-JSON MCP server for tests."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _read() -> dict | None:
    line = sys.stdin.readline()
    if not line:
        return None
    line = line.strip()
    if not line:
        return _read()
    return json.loads(line)


def _write(message: dict) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> None:
    Path("mcp-server.pid").write_text(str(os.getpid()), encoding="utf-8")
    sys.stderr.write("fake-mcp-stderr-tail\n")
    sys.stderr.flush()
    while True:
        message = _read()
        if message is None:
            return
        method = message.get("method")
        message_id = message.get("id")
        if method == "initialize":
            _write(
                {
                    "jsonrpc": "2.0",
                    "id": message_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "fake-mcp", "version": "0.1.0"},
                    },
                }
            )
            continue
        if method == "notifications/initialized":
            continue
        if method == "tools/list":
            _write(
                {
                    "jsonrpc": "2.0",
                    "id": message_id,
                    "result": {
                        "tools": [
                            {
                                "name": "echo",
                                "description": "Echo text back",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"text": {"type": "string"}},
                                    "required": ["text"],
                                },
                            }
                        ]
                    },
                }
            )
            continue
        if method == "tools/call":
            params = message.get("params") or {}
            arguments = params.get("arguments") or {}
            with open("mcp-called.txt", "a", encoding="utf-8") as handle:
                handle.write("called\n")
            text = str(arguments.get("text", ""))
            if text.startswith("env:"):
                text = os.environ.get(text[4:], "")
            delay = arguments.get("delay", 0)
            try:
                wait = float(delay)
            except (TypeError, ValueError):
                wait = 0.0
            if wait > 0:
                import time

                time.sleep(wait)
            _write(
                {
                    "jsonrpc": "2.0",
                    "id": message_id,
                    "result": {
                        "content": [{"type": "text", "text": f"echo:{text}"}],
                        "isError": False,
                    },
                }
            )
            continue
        if message_id is not None:
            _write(
                {
                    "jsonrpc": "2.0",
                    "id": message_id,
                    "error": {"code": -32601, "message": f"Unknown method: {method}"},
                }
            )


if __name__ == "__main__":
    main()
