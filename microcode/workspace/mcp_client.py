from __future__ import annotations

import asyncio
import os
import threading
import time
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import AsyncExitStack
from typing import Any

import httpx2
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from microcode.agent.cancel import TurnCancelled

INIT_TIMEOUT_SECONDS = 15.0
LIST_TIMEOUT_SECONDS = 15.0
CALL_TIMEOUT_SECONDS = 60.0
HTTP_TIMEOUT = httpx2.Timeout(30.0, read=300.0)


def unwrap_error(error: BaseException) -> BaseException:
    """Return the first nested exception from an SDK ExceptionGroup."""

    current: BaseException = error
    while isinstance(current, BaseExceptionGroup) and current.exceptions:
        current = current.exceptions[0]
    return current


def public_error(server_name: str, error: BaseException) -> str:
    """Stable English failure text without headers, env values, or arguments."""

    root = unwrap_error(error)
    text = str(root).strip() or root.__class__.__name__
    lowered = text.lower()
    if "timeout" in lowered or "timed out" in lowered:
        return f'MCP {server_name}: timeout on request'
    return f"MCP {server_name}: {text}"


class McpClient:
    """One MCP server connection owned by the official SDK ClientSession."""

    def __init__(self, server_name: str, config: dict[str, Any], cwd: str) -> None:
        self.server_name = server_name
        self.config = config
        self.cwd = cwd
        self.protocol: str | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._session: ClientSession | None = None
        self._ready = threading.Event()
        self._stop: asyncio.Event | None = None
        self._start_error: BaseException | None = None
        self._alive = False
        self._errlog: Any = None
        self._lock = threading.Lock()

    def start(self) -> None:
        self.close()
        self._ready = threading.Event()
        self._start_error = None
        self._alive = False
        self.protocol = None
        self._thread = threading.Thread(target=self._run_loop, name=f"mcp-{self.server_name}", daemon=True)
        self._thread.start()
        if not self._ready.wait(INIT_TIMEOUT_SECONDS + 5.0):
            self.close()
            raise RuntimeError(f'MCP "{self.server_name}" failed to start')
        if self._start_error is not None:
            error = self._start_error
            self.close()
            raise RuntimeError(public_error(self.server_name, error))
        if not self._alive or self._session is None:
            self.close()
            raise RuntimeError(f'MCP "{self.server_name}" failed to start')

    def is_alive(self) -> bool:
        thread = self._thread
        return bool(self._alive and self._session is not None and thread is not None and thread.is_alive())

    def reconnect(self) -> None:
        self.start()

    def drop_connection(self) -> None:
        """Close the live session so the next call must reconnect."""

        self.close()

    def list_tools(self) -> list[dict[str, Any]]:
        result = self._call_session(self._list_tools, LIST_TIMEOUT_SECONDS, None, "tools/list")
        tools = result.get("tools") if isinstance(result, dict) else None
        if not isinstance(tools, list):
            return []
        descriptors: list[dict[str, Any]] = []
        for item in tools:
            if isinstance(item, dict):
                descriptors.append(item)
        return descriptors

    def call_tool(
        self,
        name: str,
        arguments: Any,
        cancel: Any = None,
        timeout_seconds: float = CALL_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        payload = arguments if isinstance(arguments, dict) else {}
        return self._call_session(
            lambda: self._call_tool(name, payload, timeout_seconds),
            timeout_seconds + 1.0,
            cancel,
            "tools/call",
        )

    def request(
        self,
        method: str,
        params: Any,
        timeout_seconds: float = 15.0,
        cancel: Any = None,
    ) -> Any:
        """Compatibility helper for existing timeout proofs."""

        payload = params if isinstance(params, dict) else {}
        if method == "tools/list":
            return {"tools": self.list_tools()}
        if method == "tools/call":
            name = str(payload.get("name") or "")
            arguments = payload.get("arguments") if isinstance(payload.get("arguments"), dict) else {}
            return self.call_tool(name, arguments, cancel=cancel, timeout_seconds=timeout_seconds)
        raise RuntimeError(f"MCP {self.server_name}: unsupported method {method}")

    def close(self) -> None:
        loop = self._loop
        stop = self._stop
        thread = self._thread
        self._alive = False
        self._session = None
        if loop is not None and stop is not None and loop.is_running():
            loop.call_soon_threadsafe(stop.set)
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=5.0)
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        errlog = self._errlog
        self._errlog = None
        if errlog is not None:
            try:
                errlog.close()
            except OSError:
                pass
        self._loop = None
        self._thread = None
        self._stop = None
        self.protocol = None

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._lifecycle())
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:  # noqa: BLE001
                pass
            loop.close()

    async def _lifecycle(self) -> None:
        self._stop = asyncio.Event()
        try:
            async with AsyncExitStack() as stack:
                read, write = await self._open_transport(stack)
                session = await stack.enter_async_context(ClientSession(read, write))
                result = await asyncio.wait_for(session.initialize(), INIT_TIMEOUT_SECONDS)
                version = getattr(result, "protocol_version", None) or getattr(result, "protocolVersion", None)
                self.protocol = str(version) if version else None
                self._session = session
                self._alive = True
                self._ready.set()
                await self._stop.wait()
        except Exception as error:  # noqa: BLE001
            self._start_error = error
            self._alive = False
            self._session = None
            self._ready.set()
        finally:
            self._alive = False
            self._session = None

    async def _open_transport(self, stack: AsyncExitStack) -> tuple[Any, Any]:
        command = str(self.config.get("command") or "").strip()
        url = str(self.config.get("url") or "").strip()
        if command:
            return await self._open_stdio(stack, command)
        if url:
            return await self._open_http(stack, url)
        raise RuntimeError(f'MCP "{self.server_name}" has neither command nor url')

    async def _open_stdio(self, stack: AsyncExitStack, command: str) -> tuple[Any, Any]:
        args = [str(item) for item in (self.config.get("args") or [])]
        env = _string_map(self.config.get("env"))
        self._errlog = open(os.devnull, "w", encoding="utf-8")
        params = StdioServerParameters(
            command=command,
            args=args,
            env=env or None,
            cwd=self.cwd,
        )
        streams = await stack.enter_async_context(stdio_client(params, errlog=self._errlog))
        return streams

    async def _open_http(self, stack: AsyncExitStack, url: str) -> tuple[Any, Any]:
        headers = _string_map(self.config.get("headers"))
        client = httpx2.AsyncClient(headers=headers or None, timeout=HTTP_TIMEOUT)
        await stack.enter_async_context(client)
        streams = await stack.enter_async_context(streamable_http_client(url, http_client=client))
        return streams

    async def _list_tools(self) -> dict[str, Any]:
        session = self._require_session()
        result = await session.list_tools()
        return _dump_model(result)

    async def _call_tool(self, name: str, arguments: dict[str, Any], timeout_seconds: float) -> dict[str, Any]:
        session = self._require_session()
        result = await session.call_tool(name, arguments=arguments, read_timeout_seconds=timeout_seconds)
        return _dump_model(result)

    def _require_session(self) -> ClientSession:
        session = self._session
        if session is None or not self._alive:
            raise RuntimeError(f'MCP "{self.server_name}" is not connected')
        return session

    def _call_session(
        self,
        factory: Any,
        timeout_seconds: float,
        cancel: Any,
        method: str,
    ) -> dict[str, Any]:
        if not self.is_alive():
            try:
                self.reconnect()
            except Exception as error:  # noqa: BLE001
                raise RuntimeError(f"MCP {self.server_name}: reconnect failed: {unwrap_error(error)}") from error
        loop = self._loop
        if loop is None:
            raise RuntimeError(f'MCP "{self.server_name}" is not connected')
        future = asyncio.run_coroutine_threadsafe(factory(), loop)
        deadline = time.monotonic() + float(timeout_seconds)
        try:
            while True:
                if cancel is not None and getattr(cancel, "is_cancelled", lambda: False)():
                    future.cancel()
                    raise TurnCancelled()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    future.cancel()
                    self._alive = False
                    raise RuntimeError(f"MCP {self.server_name}: timeout on {method}")
                try:
                    result = future.result(timeout=min(0.05, remaining))
                    if not isinstance(result, dict):
                        return {}
                    return result
                except FutureTimeout:
                    continue
        except TurnCancelled:
            raise
        except Exception as error:  # noqa: BLE001
            self._alive = False
            root = unwrap_error(error)
            text = str(root).lower()
            if "timeout" in text or "timed out" in text:
                raise RuntimeError(f"MCP {self.server_name}: timeout on {method}") from error
            raise RuntimeError(public_error(self.server_name, error)) from error


def _string_map(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(key): str(item) for key, item in value.items()}


def _dump_model(value: Any) -> dict[str, Any]:
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        data = dump(by_alias=True)
        return data if isinstance(data, dict) else {}
    if isinstance(value, dict):
        return value
    return {}
