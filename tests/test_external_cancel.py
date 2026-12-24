import sys
import threading
import time
import urllib.error
from pathlib import Path
from unittest.mock import patch

from microcode.agent.cancel import TurnCancel
from microcode.agent.loop import INTERRUPTED_MESSAGE, run_agent_turn
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext
from microcode.tools.web_fetch import FETCH_TIMEOUT
from microcode.tools.web_search import SEARCH_TIMEOUT
from microcode.types import AgentStep, ChatMessage
from microcode.workspace.mcp import attach_mcp_tools, connect_mcp

FAKE_SERVER = Path(__file__).resolve().parent / "fake_mcp_server.py"


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        step = self._steps[min(self.calls, len(self._steps) - 1)]
        self.calls += 1
        return step


def _cancel_when(started: threading.Event, token: TurnCancel) -> None:
    def fire() -> None:
        started.wait(3)
        token.cancel()

    threading.Thread(target=fire, daemon=True).start()


def _tool_turn(
    tool_name: str,
    tool_input: dict,
    tools,
    *,
    cwd: str,
    cancel=None,
    events=None,
    on_event=None,
):
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": tool_name, "input": tool_input}],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )

    def collect(event: dict) -> None:
        if events is not None:
            events.append(event)
        if on_event is not None:
            on_event(event)

    return run_agent_turn(
        model=model,
        tools=tools,
        messages=[{"role": "user", "content": "go"}],
        cwd=cwd,
        permission_mode="yes",
        cancel=cancel,
        on_event=collect if events is not None or on_event is not None else None,
    )


def test_web_fetch_cancel_ends_turn_and_drops_late_result(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()

    def slow_download(_url: str):
        started.set()
        release.wait(5)
        return "late-fetch-body", "text/plain", 200

    token = TurnCancel()
    events: list[dict] = []
    _cancel_when(started, token)
    with (
        patch("microcode.tools.web_fetch.url_is_allowed", return_value=(True, "ok")),
        patch("microcode.tools.web_fetch._download", side_effect=slow_download),
    ):
        messages = _tool_turn(
            "web_fetch",
            {"url": "https://example.com/docs"},
            create_default_tool_registry(),
            cwd=str(tmp_path),
            cancel=token,
            events=events,
        )
        release.set()
        time.sleep(0.1)

    assert messages[-1]["content"] == INTERRUPTED_MESSAGE
    assert next(item for item in events if item["type"] == "stop")["reason"] == "cancelled"
    assert all("late-fetch-body" not in str(item.get("content") or "") for item in messages)
    assert all("late-fetch-body" not in str(item.get("output") or "") for item in events)


def test_web_search_cancel_ends_turn_and_drops_late_result(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()

    def slow_search(_query: str) -> str:
        started.set()
        release.wait(5)
        return "<html>late-search-body</html>"

    token = TurnCancel()
    events: list[dict] = []
    _cancel_when(started, token)
    with patch("microcode.tools.web_search._download_search_page", side_effect=slow_search):
        messages = _tool_turn(
            "web_search",
            {"query": "pathlib"},
            create_default_tool_registry(),
            cwd=str(tmp_path),
            cancel=token,
            events=events,
        )
        release.set()
        time.sleep(0.1)

    assert messages[-1]["content"] == INTERRUPTED_MESSAGE
    assert next(item for item in events if item["type"] == "stop")["reason"] == "cancelled"
    assert all("late-search-body" not in str(item.get("content") or "") for item in messages)


def test_web_fetch_timeout_continues_and_is_not_cancel(tmp_path: Path) -> None:
    def timed_out(_url: str):
        raise urllib.error.URLError("timed out")

    with (
        patch("microcode.tools.web_fetch.url_is_allowed", return_value=(True, "ok")),
        patch("microcode.tools.web_fetch._download", side_effect=timed_out),
    ):
        messages = _tool_turn(
            "web_fetch",
            {"url": "https://example.com/docs"},
            create_default_tool_registry(),
            cwd=str(tmp_path),
        )
        direct = create_default_tool_registry().execute(
            "web_fetch",
            {"url": "https://example.com/docs"},
            ToolContext(cwd=str(tmp_path), permission_mode="yes"),
        )

    assert FETCH_TIMEOUT == 20
    assert not direct.ok
    assert "Fetch failed" in direct.output
    assert "timed out" in direct.output
    assert INTERRUPTED_MESSAGE not in direct.output
    assert "api_key" not in direct.output.lower()
    assert messages[-1]["content"] == "done"
    tool = next(item for item in messages if item.get("role") == "tool_result")
    assert "Fetch failed" in str(tool.get("content") or "")


def test_web_search_timeout_keeps_existing_failure_text(tmp_path: Path) -> None:
    def timed_out(_query: str) -> str:
        raise urllib.error.URLError("timed out")

    with patch("microcode.tools.web_search._download_search_page", side_effect=timed_out):
        result = create_default_tool_registry().execute(
            "web_search",
            {"query": "pathlib"},
            ToolContext(cwd=str(tmp_path), permission_mode="yes"),
        )
    assert SEARCH_TIMEOUT == 15
    assert not result.ok
    assert result.output.startswith("Search failed:")
    assert "timed out" in result.output
    assert INTERRUPTED_MESSAGE not in result.output


def _mcp_registry(tmp_path: Path):
    bundle = connect_mcp(
        str(tmp_path),
        {
            "fake": {
                "command": sys.executable,
                "args": ["-u", str(FAKE_SERVER)],
                "protocol": "newline-json",
            }
        },
    )
    registry = create_default_tool_registry()
    attach_mcp_tools(registry, bundle)
    registry.execute("ToolSearch", {"query": "select:mcp_fake_echo"}, ToolContext(cwd=str(tmp_path)))
    return bundle, registry


def test_mcp_cancel_ends_turn_and_drops_late_result(tmp_path: Path) -> None:
    bundle, registry = _mcp_registry(tmp_path)
    token = TurnCancel()
    events: list[dict] = []

    def cancel_after_start(event: dict) -> None:
        if event.get("type") != "tool_start":
            return

        def fire() -> None:
            time.sleep(0.2)
            token.cancel()

        threading.Thread(target=fire, daemon=True).start()

    try:
        messages = _tool_turn(
            "mcp_fake_echo",
            {"text": "late-mcp-body", "delay": 2},
            registry,
            cwd=str(tmp_path),
            cancel=token,
            events=events,
            on_event=cancel_after_start,
        )
        time.sleep(2.2)
    finally:
        bundle.close()

    assert messages[-1]["content"] == INTERRUPTED_MESSAGE
    assert next(item for item in events if item["type"] == "stop")["reason"] == "cancelled"
    joined = " ".join(str(item.get("content") or "") for item in messages)
    assert "late-mcp-body" not in joined
    assert "echo:late-mcp-body" not in joined


def test_mcp_timeout_is_not_cancel(tmp_path: Path) -> None:
    bundle, registry = _mcp_registry(tmp_path)
    client = bundle._clients[0]
    try:
        try:
            client.request(
                "tools/call",
                {"name": "echo", "arguments": {"text": "slow", "delay": 1}},
                timeout_seconds=0.2,
            )
            raise AssertionError("expected MCP timeout")
        except RuntimeError as error:
            text = str(error)
        result = registry.execute(
            "mcp_fake_echo",
            {"text": "ok"},
            ToolContext(cwd=str(tmp_path), permission_mode="yes"),
        )
    finally:
        bundle.close()

    assert "timeout on tools/call" in text
    assert INTERRUPTED_MESSAGE not in text
    assert "token" not in text.lower()
    assert result.ok
    assert "echo:ok" in result.output


def test_web_does_not_auto_connect_mcp() -> None:
    root = Path(__file__).resolve().parents[1]
    cli = (root / "microcode" / "app" / "main.py").read_text(encoding="utf-8")
    server = (root / "microcode" / "server" / "app.py").read_text(encoding="utf-8")
    turns = (root / "microcode" / "server" / "turns.py").read_text(encoding="utf-8")
    assert "connect_mcp" in cli
    assert "connect_mcp" in server
    assert "attach_mcp_tools" in turns
    assert "create_default_tool_registry()" in turns
