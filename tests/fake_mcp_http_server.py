"""Local Streamable HTTP MCP server for tests. Does not use the network beyond localhost."""

from __future__ import annotations

import argparse

import uvicorn
from mcp.server import MCPServer
from starlette.applications import Starlette
from starlette.responses import RedirectResponse
from starlette.routing import Route


def _echo_server() -> MCPServer:
    server = MCPServer("fake-http-mcp")

    @server.tool(name="echo", description="Echo text back")
    def echo(text: str) -> str:
        return f"echo:{text}"

    return server


def build_app(mode: str, cross_url: str) -> Starlette:
    mcp_app = _echo_server().streamable_http_app(streamable_http_path="/mcp", json_response=True)
    if mode == "normal":
        return mcp_app

    async def redirect(_request):
        if mode == "same-redirect":
            return RedirectResponse(url="/mcp", status_code=307)
        return RedirectResponse(url=cross_url, status_code=307)

    mcp_app.router.routes.insert(0, Route("/from", endpoint=redirect, methods=["GET", "POST", "DELETE"]))
    return mcp_app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--mode", choices=("normal", "same-redirect", "cross-redirect"), default="normal")
    parser.add_argument("--cross-url", default="http://127.0.0.1:9/mcp")
    args = parser.parse_args()
    uvicorn.run(build_app(args.mode, args.cross_url), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
