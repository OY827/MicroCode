from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from microcode.hooks.engine import HookEngine
from microcode.hooks.loader import LoadedHooks, configs_changed, load_hooks
from microcode.hooks.models import HookContext

_LOCK = threading.RLock()
_ENGINES: dict[str, "HookRuntime"] = {}
_STACK: list["HookRuntime"] = []
_STARTED_SESSIONS: set[str] = set()
_ENDED_SESSIONS: set[str] = set()
_STARTUP_DONE: set[str] = set()


@dataclass
class HookRuntime:
    cwd: str
    engine: HookEngine
    loaded: LoadedHooks
    session: Any = None
    model: Any = None
    tools: Any = None
    permissions: Any = None
    permission_mode: str = "ask"
    plan_only: bool = False
    tape: Any = None
    on_event: Callable[..., None] | None = None
    on_approve: Any = None
    on_revise_write: Any = None
    on_ask_user: Any = None
    on_write_preview: Any = None
    stderr: bool = True
    once_hooks: set[str] = field(default_factory=set)
    nested_agent: bool = False


def reset_hooks() -> None:
    with _LOCK:
        _ENGINES.clear()
        _STACK.clear()
        _STARTED_SESSIONS.clear()
        _ENDED_SESSIONS.clear()
        _STARTUP_DONE.clear()


def current_runtime() -> HookRuntime | None:
    with _LOCK:
        return _STACK[-1] if _STACK else None


def get_runtime(cwd: str) -> HookRuntime:
    key = str(cwd)
    with _LOCK:
        runtime = _ENGINES.get(key)
        if runtime is None:
            loaded = load_hooks(cwd)
            engine = HookEngine(loaded.hooks)
            runtime = HookRuntime(cwd=cwd, engine=engine, loaded=loaded)
            _ENGINES[key] = runtime
        elif configs_changed(cwd, runtime.loaded.mtimes):
            _reload_unlocked(runtime)
        return runtime


def reload_hooks(cwd: str) -> HookRuntime:
    runtime = get_runtime(cwd)
    with _LOCK:
        _reload_unlocked(runtime)
    return runtime


def push_runtime(runtime: HookRuntime) -> None:
    with _LOCK:
        _STACK.append(runtime)


def pop_runtime() -> None:
    with _LOCK:
        if _STACK:
            _STACK.pop()


def bind_session_hooks(session: Any) -> HookRuntime:
    runtime = get_runtime(session.cwd)
    runtime.session = session
    ids = {str(item) for item in (session.once_hooks or []) if str(item).strip()}
    runtime.once_hooks = ids
    runtime.engine.executed_ids = set(ids)
    return runtime


def persist_once_hooks(session: Any, runtime: HookRuntime | None = None) -> None:
    current = runtime or get_runtime(session.cwd)
    session.once_hooks = sorted(current.engine.executed_ids)


def start_process_hooks(cwd: str, *, on_event=None) -> None:
    runtime = get_runtime(cwd)
    runtime.on_event = on_event
    key = str(cwd)
    with _LOCK:
        if key in _STARTUP_DONE:
            return
        _STARTUP_DONE.add(key)
    fire("startup", cwd=cwd, runtime=runtime)


def shutdown_hooks(cwd: str) -> None:
    end_open_session_hooks(cwd)
    fire("shutdown", cwd=cwd)


def start_session_hooks(session: Any, *, on_event=None) -> None:
    runtime = bind_session_hooks(session)
    if on_event is not None:
        runtime.on_event = on_event
    marker = f"{session.cwd}:{session.id}"
    with _LOCK:
        if marker in _STARTED_SESSIONS:
            return
        _STARTED_SESSIONS.add(marker)
        _ENDED_SESSIONS.discard(marker)
    fire("session_start", cwd=session.cwd, runtime=runtime, message=session.id)
    persist_once_hooks(session, runtime)


def end_session_hooks(session: Any) -> None:
    if session is None:
        return
    marker = f"{session.cwd}:{session.id}"
    with _LOCK:
        if marker in _ENDED_SESSIONS:
            return
        _ENDED_SESSIONS.add(marker)
    fire("session_end", cwd=session.cwd, message=session.id)
    persist_once_hooks(session)


def end_open_session_hooks(cwd: str) -> None:
    prefix = f"{cwd}:"
    with _LOCK:
        markers = [
            marker
            for marker in _STARTED_SESSIONS
            if marker.startswith(prefix) and marker not in _ENDED_SESSIONS
        ]
        runtime = _ENGINES.get(str(cwd))
        current = runtime.session if runtime is not None else None
    seen: set[str] = set()
    if current is not None:
        end_session_hooks(current)
        seen.add(str(current.id))
    if not markers:
        return
    from microcode.session.store import SessionStore

    store = SessionStore(cwd)
    for marker in markers:
        session_id = marker[len(prefix) :]
        if session_id in seen:
            continue
        try:
            session = store.load(session_id)
        except (FileNotFoundError, ValueError, OSError):
            session = type("EndedSession", (), {"id": session_id, "cwd": cwd, "once_hooks": []})()
        end_session_hooks(session)


def fire(
    event: str,
    *,
    cwd: str,
    runtime: HookRuntime | None = None,
    tool_name: str = "",
    tool_args: dict | None = None,
    file_path: str = "",
    message: str = "",
    error: str = "",
    command_name: str = "",
) -> None:
    current = runtime or current_runtime() or get_runtime(cwd)
    current = _refresh(current)
    if current.nested_agent and event not in {
        "pre_tool_use",
        "post_tool_use",
        "file_change",
        "permission_request",
    }:
        return
    args = dict(tool_args or {})
    ctx = HookContext(
        event_name=event,
        tool_name=tool_name,
        tool_args=args,
        file_path=file_path or str(args.get("path") or ""),
        message=message,
        error=error,
        command_name=command_name,
        cwd=cwd,
    )
    current.engine.run_hooks(event, ctx, current)
    if current.session is not None:
        persist_once_hooks(current.session, current)


def reject_tool(tool_name: str, tool_args: dict, runtime: HookRuntime) -> str | None:
    current = _refresh(runtime)
    ctx = HookContext(
        event_name="pre_tool_use",
        tool_name=tool_name,
        tool_args=dict(tool_args or {}),
        file_path=str((tool_args or {}).get("path") or ""),
        cwd=runtime.cwd,
    )
    rejected = current.engine.run_pre_tool_hooks(ctx, current)
    if current.session is not None:
        persist_once_hooks(current.session, current)
    if rejected is None:
        return None
    return str(rejected)


def take_prompt_messages(cwd: str) -> list[str]:
    runtime = current_runtime() or get_runtime(cwd)
    return runtime.engine.take_prompt_messages()


def messages_with_hook_prompts(messages: list, cwd: str) -> list:
    notes = take_prompt_messages(cwd)
    if not notes:
        return messages
    block = "<hook-notification>\n" + "\n".join(notes) + "\n</hook-notification>"
    next_messages = [dict(item) for item in messages]
    if next_messages and next_messages[0].get("role") == "system":
        content = str(next_messages[0].get("content") or "")
        next_messages[0]["content"] = f"{content.rstrip()}\n\n{block}"
        return next_messages
    return [{"role": "system", "content": block}, *next_messages]


def format_hooks_listing(cwd: str) -> str:
    runtime = reload_hooks(cwd)
    if not runtime.loaded.hooks and not runtime.loaded.skipped:
        return "No hooks. Add .microcode/hooks.yaml"
    lines = ["Hooks:"]
    if runtime.loaded.hooks:
        for hook in runtime.loaded.hooks:
            lines.append(f"  {hook.id}  {hook.event}  {hook.source}  {hook.path}")
    else:
        lines.append("  (none)")
    if runtime.loaded.skipped:
        lines.append("")
        lines.append("Skipped:")
        for item in runtime.loaded.skipped:
            lines.append(f"  {item}")
    return "\n".join(lines)


def handle_hooks_command(text: str, cwd: str) -> str:
    from microcode.commands.parser import parse_command

    _name, args, _is_command = parse_command(text)
    action = args.strip().lower()
    if not action:
        return format_hooks_listing(cwd)
    if action == "reload":
        runtime = reload_hooks(cwd)
        return f"hooks: reloaded {len(runtime.loaded.hooks)} rules, skipped {len(runtime.loaded.skipped)}"
    return "Usage: /hooks  |  /hooks reload"


def _refresh(runtime: HookRuntime) -> HookRuntime:
    with _LOCK:
        if configs_changed(runtime.cwd, runtime.loaded.mtimes):
            _reload_unlocked(runtime)
    return runtime


def _reload_unlocked(runtime: HookRuntime) -> None:
    loaded = load_hooks(runtime.cwd)
    runtime.loaded = loaded
    runtime.engine.replace_hooks(loaded.hooks)
    runtime.engine.executed_ids = set(runtime.once_hooks)
