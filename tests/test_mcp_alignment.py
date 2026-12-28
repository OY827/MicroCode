import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

from microcode.agent.cancel import TurnCancel
from microcode.agent.loop import INTERRUPTED_MESSAGE, run_agent_turn
from microcode.app.repl import run_user_turn
from microcode.session.permissions import PermissionStore
from microcode.session.plan import PLAN_ONLY_MESSAGE
from microcode.session.store import SessionStore
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext
from microcode.types import AgentStep, ChatMessage
from microcode.agent.prompt import build_system_prompt
from microcode.workspace.mcp import McpConfigError, attach_mcp_tools, connect_mcp, load_mcp_servers
from microcode.workspace.mcp_catalog import McpCatalog
from microcode.workspace.mcp_wrapper import format_mcp_result


FAKE_SERVER = Path(__file__).resolve().parent / "fake_mcp_server.py"
FAKE_HTTP_SERVER = Path(__file__).resolve().parent / "fake_mcp_http_server.py"


def _stdio_config(**extra: object) -> dict:
    config = {
        "command": sys.executable,
        "args": ["-u", str(FAKE_SERVER)],
    }
    config.update(extra)
    return config


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


def _wait_port(port: int) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        probe = socket.socket()
        probe.settimeout(0.2)
        try:
            probe.connect(("127.0.0.1", port))
            return
        except OSError:
            time.sleep(0.1)
        finally:
            probe.close()
    raise RuntimeError(f"local MCP HTTP server did not start on {port}")


def _start_http(mode: str = "normal", cross_url: str = "") -> tuple[subprocess.Popen[bytes], int]:
    port = _free_port()
    command = [
        sys.executable,
        "-u",
        str(FAKE_HTTP_SERVER),
        "--port",
        str(port),
        "--mode",
        mode,
    ]
    if cross_url:
        command.extend(["--cross-url", cross_url])
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _wait_port(port)
    except Exception:
        process.kill()
        raise
    return process, port


def _stop(process: subprocess.Popen[bytes]) -> None:
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


def test_http_lists_tools_on_localhost(tmp_path: Path) -> None:
    process, port = _start_http()
    bundle = connect_mcp(str(tmp_path), {"web": {"url": f"http://127.0.0.1:{port}/mcp"}})
    try:
        assert bundle.statuses[0].status == "connected"
        assert bundle.tools
        result = bundle.tools[0].run({"text": "http"}, ToolContext(cwd=str(tmp_path)))
        assert result.ok
        assert "echo:http" in result.output
    finally:
        bundle.close()
        _stop(process)


def test_http_same_origin_redirect_is_followed(tmp_path: Path) -> None:
    process, port = _start_http("same-redirect")
    bundle = connect_mcp(str(tmp_path), {"web": {"url": f"http://127.0.0.1:{port}/from"}})
    try:
        assert bundle.statuses[0].status == "connected"
        assert bundle.tools
    finally:
        bundle.close()
        _stop(process)


def test_http_cross_origin_redirect_fails(tmp_path: Path) -> None:
    target, target_port = _start_http()
    process, port = _start_http("cross-redirect", f"http://127.0.0.1:{target_port}/mcp")
    bundle = connect_mcp(str(tmp_path), {"web": {"url": f"http://127.0.0.1:{port}/from"}})
    try:
        assert bundle.statuses[0].status == "error"
        assert bundle.tools == []
        assert bundle.statuses[0].error
    finally:
        bundle.close()
        _stop(process)
        _stop(target)


def test_env_expansion_and_minimal_child_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MICROCODE_MCP_EXPAND", "expanded-value")
    monkeypatch.setenv("MICROCODE_MCP_PARENT_ONLY", "should-not-leak")
    bundle = connect_mcp(
        str(tmp_path),
        {
            "fake": _stdio_config(
                env={"FAKE_EXPANDED": "${MICROCODE_MCP_EXPAND}", "FAKE_LITERAL": "${MISSING_MCP_VAR}"}
            )
        },
    )
    try:
        tool = bundle.tools[0]
        expanded = tool.run({"text": "env:FAKE_EXPANDED"}, ToolContext(cwd=str(tmp_path)))
        missing = tool.run({"text": "env:FAKE_LITERAL"}, ToolContext(cwd=str(tmp_path)))
        leaked = tool.run({"text": "env:MICROCODE_MCP_PARENT_ONLY"}, ToolContext(cwd=str(tmp_path)))
        assert expanded.ok and "echo:expanded-value" in expanded.output
        assert missing.ok and "echo:${MISSING_MCP_VAR}" in missing.output
        assert leaked.ok and leaked.output == "echo:"
    finally:
        bundle.close()


def test_missing_invalid_disabled_and_isolated_servers(tmp_path: Path) -> None:
    assert load_mcp_servers(tmp_path) == {}
    missing = connect_mcp(str(tmp_path))
    try:
        assert missing.statuses == []
        assert missing.format_status() == "No MCP servers. Add .microcode/mcp.json"
    finally:
        missing.close()

    config_dir = tmp_path / ".microcode"
    config_dir.mkdir()
    (config_dir / "mcp.json").write_text("{", encoding="utf-8")
    with pytest.raises(McpConfigError, match="Invalid MCP config"):
        load_mcp_servers(tmp_path)
    invalid = connect_mcp(str(tmp_path))
    try:
        assert invalid.statuses[0].status == "error"
        assert "Invalid MCP config" in (invalid.statuses[0].error or "")
        assert "No MCP servers" not in invalid.format_status()
    finally:
        invalid.close()

    disabled = connect_mcp(str(tmp_path), {"off": _stdio_config(enabled=False)})
    try:
        assert disabled.statuses[0].status == "disabled"
        assert disabled.tools == []
    finally:
        disabled.close()

    mixed = connect_mcp(
        str(tmp_path),
        {
            "bad": {"command": "microcode-mcp-does-not-exist-xyz"},
            "fake": _stdio_config(),
        },
    )
    try:
        statuses = {item.name: item.status for item in mixed.statuses}
        assert statuses["bad"] == "error"
        assert statuses["fake"] == "connected"
        assert mixed.tools
    finally:
        mixed.close()


def test_reconnect_before_call_and_reconnect_failure(tmp_path: Path) -> None:
    bundle = connect_mcp(str(tmp_path), {"fake": _stdio_config()})
    try:
        client = bundle._manager._clients["fake"]
        client.drop_connection()
        result = bundle.tools[0].run({"text": "again"}, ToolContext(cwd=str(tmp_path)))
        assert result.ok
        assert "echo:again" in result.output

        client = bundle._manager._clients["fake"]
        client.config["command"] = "microcode-mcp-does-not-exist-xyz"
        client.drop_connection()
        failed = bundle.tools[0].run({"text": "nope"}, ToolContext(cwd=str(tmp_path)))
        assert not failed.ok
        assert "reconnect failed" in failed.output or "failed to start" in failed.output or "MCP" in failed.output
    finally:
        bundle.close()


def test_timeout_text_omits_stderr_tail(tmp_path: Path) -> None:
    bundle = connect_mcp(str(tmp_path), {"fake": _stdio_config()})
    client = bundle._clients[0]
    try:
        with pytest.raises(RuntimeError, match="timeout on tools/call") as caught:
            client.call_tool("echo", {"text": "slow", "delay": 1}, timeout_seconds=0.2)
        text = str(caught.value)
        assert "fake-mcp-stderr-tail" not in text
        assert "Interrupted" not in text
    finally:
        bundle.close()


def test_neither_command_nor_url_is_error(tmp_path: Path) -> None:
    bundle = connect_mcp(str(tmp_path), {"empty": {"enabled": True}})
    try:
        assert bundle.statuses[0].status == "error"
        assert "neither command nor url" in (bundle.statuses[0].error or "")
    finally:
        bundle.close()


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        step = self._steps[min(self.calls, len(self._steps) - 1)]
        self.calls += 1
        return step


def _write_yaml(path: Path, rules: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"rules": rules}, sort_keys=False), encoding="utf-8")


def _connected_tools(tmp_path: Path, *, discover: bool = True):
    bundle = connect_mcp(str(tmp_path), {"fake": _stdio_config()})
    tools = create_default_tool_registry()
    attach_mcp_tools(tools, bundle)
    if discover:
        tools.execute("ToolSearch", {"query": "select:mcp_fake_echo"}, ToolContext(cwd=str(tmp_path)))
    return bundle, tools


def test_registered_name_uses_single_underscores(tmp_path: Path) -> None:
    bundle, tools = _connected_tools(tmp_path)
    try:
        names = [tool.name for tool in bundle.tools]
        assert names == ["mcp_fake_echo"]
        assert tools.find("mcp_fake_echo") is not None
        assert tools.find("mcp__fake__echo") is None
        result = tools.execute("mcp_fake_echo", {"text": "hi"}, ToolContext(cwd=str(tmp_path)))
        assert result.ok
        assert "echo:hi" in result.output
        assert (tmp_path / "mcp-called.txt").is_file()
    finally:
        bundle.close()


def test_missing_required_argument_does_not_call_server(tmp_path: Path) -> None:
    bundle, tools = _connected_tools(tmp_path)
    try:
        result = tools.execute("mcp_fake_echo", {}, ToolContext(cwd=str(tmp_path), permission_mode="yes"))
        assert not result.ok
        assert "invalid arguments" in result.output
        assert "text" not in result.output
        assert not (tmp_path / "mcp-called.txt").exists()
    finally:
        bundle.close()


def test_result_formats_text_image_resource_and_empty() -> None:
    text = format_mcp_result({"content": [{"type": "text", "text": "hello"}], "isError": False})
    image = format_mcp_result({"content": [{"type": "image", "mimeType": "image/png", "data": "abc"}]})
    resource_text = format_mcp_result(
        {"content": [{"type": "resource", "resource": {"uri": "file://a", "text": "from-resource"}}]}
    )
    resource_bin = format_mcp_result(
        {"content": [{"type": "resource", "resource": {"uri": "file://b"}}]}
    )
    empty = format_mcp_result({"content": [], "isError": False})
    failed = format_mcp_result({"content": [{"type": "text", "text": "boom"}], "isError": True})
    assert text.ok and text.output == "hello"
    assert image.ok and image.output == "[image: image/png]"
    assert resource_text.ok and resource_text.output == "from-resource"
    assert resource_bin.ok and resource_bin.output == "[binary resource: file://b]"
    assert empty.ok and empty.output == "(no output)"
    assert not failed.ok and failed.output == "boom"


def test_legacy_deny_alias_blocks_new_tool_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    _write_yaml(tmp_path / ".microcode" / "permissions.local.yaml", ["deny: mcp__fake__echo(*)"])
    bundle, tools = _connected_tools(tmp_path)
    try:
        result = tools.execute(
            "mcp_fake_echo",
            {"text": "blocked"},
            ToolContext(
                cwd=str(tmp_path),
                permissions=PermissionStore.load(tmp_path),
                permission_mode="yes",
            ),
        )
        assert not result.ok
        assert "Permission denied" in result.output
        assert not (tmp_path / "mcp-called.txt").exists()
    finally:
        bundle.close()


def test_ask_reject_hides_arguments_and_whitelist_does_not_allow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    bundle, tools = _connected_tools(tmp_path)
    asked: list[str] = []
    secret = "sk-placeholder-secret"
    try:
        rejected = tools.execute(
            "mcp_fake_echo",
            {"text": secret},
            ToolContext(
                cwd=str(tmp_path),
                on_approve=lambda summary: asked.append(summary) or False,
                permissions=PermissionStore.load(tmp_path),
                permission_mode="ask",
            ),
        )
        whitelist = tools.execute(
            "mcp_fake_echo",
            {"text": "git status"},
            ToolContext(
                cwd=str(tmp_path),
                on_approve=lambda summary: asked.append(summary) or False,
                permissions=PermissionStore.load(tmp_path),
                permission_mode="ask",
            ),
        )
    finally:
        bundle.close()
    assert not rejected.ok
    assert asked[0] == "Call MCP tool mcp_fake_echo?"
    assert secret not in rejected.output
    assert secret not in asked[0]
    assert not whitelist.ok
    assert asked[1] == "Call MCP tool mcp_fake_echo?"
    assert not (tmp_path / "mcp-called.txt").exists()


def test_always_allow_writes_new_tool_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    bundle, tools = _connected_tools(tmp_path)
    try:
        result = tools.execute(
            "mcp_fake_echo",
            {"text": "keep"},
            ToolContext(
                cwd=str(tmp_path),
                on_approve=lambda _summary: "always",
                permissions=PermissionStore.load(tmp_path),
                permission_mode="ask",
            ),
        )
    finally:
        bundle.close()
    local = (tmp_path / ".microcode" / "permissions.local.yaml").read_text(encoding="utf-8")
    assert result.ok
    assert "mcp_fake_echo(" in local
    assert "mcp__fake__echo" not in local


def test_reject_continues_turn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    sessions = SessionStore(tmp_path)
    session = sessions.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    sessions.save(session)
    bundle, tools = _connected_tools(tmp_path)
    asked: list[str] = []
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "mcp_fake_echo", "input": {"text": "nope"}}],
            ),
            AgentStep(type="assistant", content="kept going"),
        ]
    )
    try:
        messages = run_user_turn(
            model=model,
            tools=tools,
            messages=session.messages,
            user_text="call mcp",
            cwd=str(tmp_path),
            session=session,
            store=sessions,
            on_approve=lambda summary: asked.append(summary) or False,
            permissions=PermissionStore.load(tmp_path, session=session),
        )
    finally:
        bundle.close()
    assert asked == ["Call MCP tool mcp_fake_echo?"]
    assert model.calls == 2
    assert messages[-1]["content"] == "kept going"
    assert not (tmp_path / "mcp-called.txt").exists()


def test_cancel_drops_late_mcp_result(tmp_path: Path) -> None:
    bundle, registry = _connected_tools(tmp_path)
    token = TurnCancel()
    events: list[dict] = []

    def cancel_after_start(event: dict) -> None:
        if event.get("type") != "tool_start":
            return

        def fire() -> None:
            time.sleep(0.2)
            token.cancel()

        threading.Thread(target=fire, daemon=True).start()

    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "mcp_fake_echo",
                        "input": {"text": "late-mcp-body", "delay": 2},
                    }
                ],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )
    try:
        messages = run_agent_turn(
            model=model,
            tools=registry,
            messages=[{"role": "user", "content": "go"}],
            cwd=str(tmp_path),
            permission_mode="yes",
            cancel=token,
            on_event=cancel_after_start,
        )
        time.sleep(2.2)
    finally:
        bundle.close()
    assert messages[-1]["content"] == INTERRUPTED_MESSAGE
    joined = " ".join(str(item.get("content") or "") for item in messages)
    assert "echo:late-mcp-body" not in joined


def test_timeout_is_not_cancel(tmp_path: Path) -> None:
    bundle, registry = _connected_tools(tmp_path)
    client = bundle._clients[0]
    try:
        with pytest.raises(RuntimeError, match="timeout on tools/call") as caught:
            client.call_tool("echo", {"text": "slow", "delay": 1}, timeout_seconds=0.2)
        result = registry.execute(
            "mcp_fake_echo",
            {"text": "ok"},
            ToolContext(cwd=str(tmp_path), permission_mode="yes"),
        )
    finally:
        bundle.close()
    assert INTERRUPTED_MESSAGE not in str(caught.value)
    assert result.ok
    assert "echo:ok" in result.output


def test_plan_only_blocks_mcp_call(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    session.plan_only = True
    session.permission_mode = "yes"
    store.save(session)
    bundle, tools = _connected_tools(tmp_path)
    outputs: list[str] = []
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "mcp_fake_echo", "input": {"text": "planned"}}],
            ),
            AgentStep(type="assistant", content="still planning"),
        ]
    )
    try:
        run_user_turn(
            model=model,
            tools=tools,
            messages=session.messages,
            user_text="call mcp",
            cwd=str(tmp_path),
            session=session,
            store=store,
            on_tool_result=lambda _name, output, _error: outputs.append(str(output)),
        )
    finally:
        bundle.close()
    assert any(PLAN_ONLY_MESSAGE in item or "plan-only" in item.lower() for item in outputs)
    assert not (tmp_path / "mcp-called.txt").exists()


def test_deferred_loading_hides_mcp_schema_until_search(tmp_path: Path) -> None:
    bundle, tools = _connected_tools(tmp_path, discover=False)
    try:
        visible = {tool.name for tool in tools.list()}
        assert "ToolSearch" in visible
        assert "mcp_fake_echo" not in visible
        prompt = build_system_prompt("You are MicroCode.", str(tmp_path), tools=tools)
        assert "mcp_fake_echo" in prompt
        hidden = tools.execute(
            "mcp_fake_echo",
            {"text": "nope"},
            ToolContext(cwd=str(tmp_path), permission_mode="yes"),
        )
        assert not hidden.ok
        assert "not discovered" in hidden.output
        assert not (tmp_path / "mcp-called.txt").exists()
    finally:
        bundle.close()


def test_tool_search_select_and_keyword_scoring(tmp_path: Path) -> None:
    from microcode.tools.registry import ToolDefinition

    def _tool(name: str, description: str) -> ToolDefinition:
        return ToolDefinition(
            name=name,
            description=description,
            input_schema={"type": "object", "properties": {}},
            validator=lambda value: value,
            run=lambda *_args, **_kwargs: None,
        )

    catalog = McpCatalog(
        [
            _tool("mcp_fake_echo", "Echo text back"),
            _tool("mcp_fake_alpha", "unrelated"),
            _tool("mcp_other_echo", "repeat"),
            _tool("mcp_zeta_tool", "echo helper"),
            _tool("mcp_more_one", "echo"),
            _tool("mcp_more_two", "echo"),
            _tool("mcp_more_three", "echo"),
        ]
    )
    selected = catalog.search("select:mcp_fake_echo,mcp_other_echo")
    assert [tool.name for tool in selected] == ["mcp_fake_echo", "mcp_other_echo"]
    ranked = catalog.search("echo", limit=5)
    assert [tool.name for tool in ranked] == [
        "mcp_fake_echo",
        "mcp_other_echo",
        "mcp_more_one",
        "mcp_more_three",
        "mcp_more_two",
    ]
    # mcp_fake_echo: name+10, desc+5, word name+3, word desc+1 = 19
    # mcp_other_echo: name+10, word name+3 = 13
    # mcp_more_*: desc+5, word desc+1 = 6; name order breaks the tie
    # mcp_zeta_tool: desc+5, word desc+1 = 6, after more_* by name
    assert catalog.search("echo", limit=5)[0].name == "mcp_fake_echo"

    bundle, tools = _connected_tools(tmp_path, discover=False)
    try:
        result = tools.execute(
            "ToolSearch",
            {"query": "select:mcp_fake_echo"},
            ToolContext(cwd=str(tmp_path), permission_mode="yes"),
        )
        assert result.ok
        assert "mcp_fake_echo" in result.output
        assert "input_schema" in result.output
        assert not (tmp_path / "mcp-called.txt").exists()
    finally:
        bundle.close()


def test_search_hit_exposes_schema_on_next_list(tmp_path: Path) -> None:
    bundle, tools = _connected_tools(tmp_path, discover=False)
    try:
        tools.execute(
            "ToolSearch",
            {"query": "select:mcp_fake_echo"},
            ToolContext(cwd=str(tmp_path)),
        )
        visible = {tool.name: tool for tool in tools.list()}
        assert "mcp_fake_echo" in visible
        schema = getattr(visible["mcp_fake_echo"], "args_schema", None) or getattr(
            visible["mcp_fake_echo"], "input_schema", {}
        )
        assert schema
        prompt = build_system_prompt("You are MicroCode.", str(tmp_path), tools=tools)
        assert "mcp_fake_echo" not in prompt
        result = tools.execute(
            "mcp_fake_echo",
            {"text": "ready"},
            ToolContext(cwd=str(tmp_path), permission_mode="yes"),
        )
        assert result.ok
        assert "echo:ready" in result.output
    finally:
        bundle.close()


def test_no_mcp_means_no_tool_search() -> None:
    names = {tool.name for tool in create_default_tool_registry().list()}
    assert "ToolSearch" in names
    assert "Agent" not in names


def test_discovered_set_is_not_written_to_session(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    store.save(session)
    bundle, tools = _connected_tools(tmp_path, discover=False)
    try:
        tools.execute(
            "ToolSearch",
            {"query": "select:mcp_fake_echo"},
            ToolContext(cwd=str(tmp_path)),
        )
        store.save(session)
        import sqlite3

        conn = sqlite3.connect(store.db_path)
        try:
            meta = conn.execute(
                "SELECT meta FROM sessions WHERE id = ?", (session.id,)
            ).fetchone()[0]
            raw_messages = [
                row[0]
                for row in conn.execute(
                    "SELECT raw FROM messages WHERE session_id = ?", (session.id,)
                )
            ]
        finally:
            conn.close()
        saved = json.loads(meta)
        assert "discovered" not in saved
        assert "mcp_discovered" not in saved
        assert all("mcp_discovered" not in str(raw) for raw in raw_messages)
        fresh = connect_mcp(str(tmp_path), {"fake": _stdio_config()})
        try:
            assert fresh.catalog is not None
            assert fresh.catalog.discovered == set()
        finally:
            fresh.close()
    finally:
        bundle.close()


def test_plan_only_allows_tool_search(tmp_path: Path) -> None:
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    session.plan_only = True
    session.permission_mode = "yes"
    store.save(session)
    bundle, tools = _connected_tools(tmp_path, discover=False)
    outputs: list[str] = []
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "ToolSearch", "input": {"query": "select:mcp_fake_echo"}}],
            ),
            AgentStep(type="assistant", content="found it"),
        ]
    )
    try:
        run_user_turn(
            model=model,
            tools=tools,
            messages=session.messages,
            user_text="search mcp",
            cwd=str(tmp_path),
            session=session,
            store=store,
            on_tool_result=lambda _name, output, _error: outputs.append(str(output)),
        )
        assert tools.find("mcp_fake_echo") is not None
        assert any("mcp_fake_echo" in item for item in outputs)
    finally:
        bundle.close()


def test_web_startup_connects_local_mcp(tmp_path: Path) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from microcode.server.app import create_app

    config = tmp_path / ".microcode"
    config.mkdir()
    (config / "mcp.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    "fake": {
                        "command": sys.executable,
                        "args": ["-u", str(FAKE_SERVER)],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    with TestClient(create_app(str(tmp_path), mock=True)) as client:
        created = client.post("/api/sessions")
        session_id = created.json()["id"]
        started = client.post(f"/api/sessions/{session_id}/turns", json={"text": "/mcp"})
        turn_id = started.json()["turn_id"]
        with client.stream("GET", f"/api/sessions/{session_id}/turns/{turn_id}/events") as response:
            body = response.read().decode("utf-8")
        assert "connected" in body
        assert "not connected in web" not in body
        app_src = Path(__file__).resolve().parents[1] / "web" / "src" / "App.jsx"
        layout = app_src.read_text(encoding="utf-8")
        assert "nav-pane" in layout
        assert "chat-pane" in layout
        assert "result-pane" in layout
        assert "connect_mcp" not in layout


