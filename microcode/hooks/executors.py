from __future__ import annotations

import asyncio
import os
import shlex
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from microcode.hooks.models import Action, ActionResult, HookContext

AGENT_MAX_STEPS = 15
HttpFn = Callable[..., ActionResult]
_HTTP_IMPL: HttpFn | None = None


def quote_shell(value: str) -> str:
    if os.name == "nt":
        return '"' + str(value).replace('"', '\\"') + '"'
    return shlex.quote(str(value))


def set_http_impl(impl: HttpFn | None) -> None:
    global _HTTP_IMPL
    _HTTP_IMPL = impl


def execute_action(action: Action, ctx: HookContext, runtime: Any = None) -> ActionResult:
    if action.type == "command":
        return execute_command(action, ctx, runtime)
    if action.type == "prompt":
        return execute_prompt(action, ctx)
    if action.type == "http":
        return execute_http(action, ctx)
    if action.type == "agent":
        return execute_agent(action, ctx, runtime)
    return ActionResult(output=f"Unknown action type: {action.type}", success=False)


def execute_command(action: Action, ctx: HookContext, runtime: Any = None) -> ActionResult:
    command = ctx.expand(action.command, quote=True)
    cwd = getattr(runtime, "cwd", None) or ctx.cwd or None
    try:
        proc = subprocess.Popen(
            command,
            shell=True,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError as error:
        return ActionResult(output=str(error), success=False)
    try:
        stdout, stderr = proc.communicate(timeout=action.timeout)
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc)
        stdout, stderr = proc.communicate()
        return ActionResult(output=f"Command timed out after {action.timeout}s", success=False)
    output = ((stdout or "") + (stderr or "")).strip()
    return ActionResult(output=output, success=proc.returncode == 0)


def execute_prompt(action: Action, ctx: HookContext) -> ActionResult:
    return ActionResult(output=ctx.expand(action.message), success=True)


def execute_http(action: Action, ctx: HookContext) -> ActionResult:
    if _HTTP_IMPL is not None:
        return _HTTP_IMPL(action, ctx)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _http_request(action, ctx)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_http_request, action, ctx).result()


def _http_request(action: Action, ctx: HookContext) -> ActionResult:
    url = ctx.expand(action.url)
    body = ctx.expand(action.body) if action.body else ""
    headers = {key: ctx.expand(value) for key, value in action.headers.items()}
    if body and "Content-Type" not in headers and "content-type" not in {key.lower() for key in headers}:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=body.encode("utf-8") if body else None, headers=headers, method=action.method or "POST")
    try:
        with urlopen(request, timeout=action.timeout) as response:
            payload = response.read().decode("utf-8", errors="replace")[:500]
            status = int(getattr(response, "status", 200) or 200)
            return ActionResult(output=f"HTTP {status}: {payload}", success=200 <= status < 300)
    except HTTPError as error:
        payload = error.read().decode("utf-8", errors="replace")[:500]
        return ActionResult(output=f"HTTP {error.code}: {payload}", success=False)
    except (URLError, TimeoutError, OSError) as error:
        return ActionResult(output=str(error), success=False)


def execute_agent(action: Action, ctx: HookContext, runtime: Any = None) -> ActionResult:
    if runtime is None or runtime.model is None:
        return ActionResult(output="agent executor missing model", success=False)
    from microcode.agent.loop import run_agent_turn
    from microcode.tools import create_fork_tool_registry

    prompt = ctx.expand(action.prompt)
    tools = runtime.tools
    if tools is None:
        return ActionResult(output="agent executor missing tools", success=False)
    child_tools = create_fork_tool_registry(tools, plan_only=runtime.plan_only)
    messages = [{"role": "user", "content": prompt}]
    previous_nested = bool(getattr(runtime, "nested_agent", False))
    runtime.nested_agent = True
    try:
        result = run_agent_turn(
            model=runtime.model,
            tools=child_tools,
            messages=messages,
            cwd=runtime.cwd,
            max_steps=AGENT_MAX_STEPS,
            permissions=None if runtime.plan_only else runtime.permissions,
            permission_mode="read" if runtime.plan_only else runtime.permission_mode,
            plan_only=runtime.plan_only,
            tape=runtime.tape.spawn() if runtime.tape is not None else None,
            on_approve=None if runtime.plan_only else runtime.on_approve,
            on_revise_write=None if runtime.plan_only else runtime.on_revise_write,
            on_ask_user=runtime.on_ask_user,
            on_write_preview=runtime.on_write_preview,
            on_event=runtime.on_event,
        )
    except Exception as error:  # noqa: BLE001
        return ActionResult(output=str(error), success=False)
    finally:
        runtime.nested_agent = previous_nested
    text = ""
    for item in reversed(result):
        if item.get("role") == "assistant" and str(item.get("content") or "").strip():
            text = str(item.get("content") or "")
            break
    return ActionResult(output=text, success=True)


def _kill_process_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            text=True,
        )
        return
    proc.kill()


def run_in_thread(target: Callable[[], None]) -> None:
    thread = threading.Thread(target=target, daemon=True)
    thread.start()
