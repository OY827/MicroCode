from __future__ import annotations

import queue
import sys
import threading
from dataclasses import dataclass
from typing import Any, Callable

from microcode.agent.loop import INTERRUPTED_MESSAGE, arun_agent_turn, run_agent_turn
from microcode.session.checkpoint import (
    WriteCheckpoint,
    format_checkpoints,
    parse_rewind_target,
    preview_rewind,
    redo_writes,
    remember_write_group,
    rewind_writes,
    undo_last_writes,
)
from microcode.agent.compact import CompactReport, compact_messages
from microcode.agent.fixture import export_fixture
from microcode.session.jobs import JobStore
from microcode.memory.store import ProjectMemory, apply_system_message, parse_memory_command
from microcode.session.permissions import (
    PermissionStore,
    format_permission_mode,
    parse_mode_command,
    parse_permissions_command,
)
from microcode.model.factory import apply_model_switch, describe_model, model_label
from microcode.workspace.init import run_init
from microcode.agent.prompt import build_system_prompt
from microcode.app.readiness import build_readiness_report
from microcode.session.store import Session, SessionStore, format_replay, summarize_session, summarize_session_list
from microcode.session.resume import resume_session
from microcode.memory.updater import after_turn as after_memory_turn
from microcode.app.status import format_status
from microcode.app.shortcuts import execute_tool_shortcut, parse_tool_shortcut
from microcode.commands import (
    UNKNOWN_COMMAND,
    CommandType,
    expand_prompt_command,
    format_command_list,
    format_help,
    local_command_name,
    parse_command,
    resolve_command,
    unknown_slash_command,
)
from microcode.session.switch import (
    SESSION_DELETE_USAGE,
    create_fresh_session,
    format_session_candidates,
    recent_sessions,
    resolve_session_ref,
)
from microcode.skills.activation import activated_names, bind_session_activation
from microcode.workspace.skills import discover_skills, format_skill_list, load_skill
from microcode.session.todos import TodoStore
from microcode.tools.registry import ToolRegistry
from microcode.agent.tape import format_tape, open_turn_tape, parse_tape_args, tape_path
from microcode.types import ChatMessage, ModelAdapter
from microcode.model.usage import UsageLedger

_ACTIVE_CLI_HUB: "_CliStdinHub | None" = None


def read_cli_line() -> str:
    hub = _ACTIVE_CLI_HUB
    if hub is not None:
        return hub.readline()
    return sys.stdin.readline()


class _CliStdinHub:
    """Own CLI stdin so /bg can be typed while a turn is running."""

    def __init__(self, cwd: str) -> None:
        self.cwd = cwd
        self.turn_active = False
        self._lines: queue.Queue[str] = queue.Queue()
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def readline(self) -> str:
        return self._lines.get()

    def _read_loop(self) -> None:
        while True:
            line = sys.stdin.readline()
            if line == "":
                self._lines.put(line)
                return
            if self.turn_active and line.strip() == "/bg":
                from microcode.agents.tasks import get_task_manager

                moved = get_task_manager(self.cwd).request_background()
                print(
                    "Moved the foreground sub-agent to the background."
                    if moved
                    else "No foreground sub-agent is running.",
                    file=sys.stderr,
                )
                continue
            self._lines.put(line)


def _handle_replay(
    text: str,
    *,
    session: Session | None,
    store: SessionStore | None,
    messages: list[ChatMessage],
) -> str:
    arg = text[len("/replay") :].strip()
    if not arg:
        return format_replay(messages=messages, session=session)
    if store is None:
        return "No session store.\n"
    target = None if arg.lower() == "latest" else arg
    try:
        loaded = store.load(target)
    except FileNotFoundError as error:
        return f"{error}\n"
    return format_replay(messages=loaded.messages, session=loaded)


PERMISSIONS_USAGE = (
    "Usage: /permissions  |  /permissions clear  |  "
    "/permissions remove write <path>  |  /permissions remove command <cmd>"
)
MODE_USAGE = "Usage: /mode  |  /mode ask  |  /mode yes  |  /mode read"


def _handle_plan_command(text: str, session: Session | None, store: SessionStore | None) -> str:
    from microcode.session.plan import apply_plan_action, parse_plan_command

    if session is None:
        return "No active session."
    action = parse_plan_command(text)
    output = apply_plan_action(session, action)
    if store is not None:
        store.save(session)
    return output


def _save_current_session(
    session: Session | None,
    store: SessionStore | None,
    messages: list[ChatMessage],
) -> None:
    if session is None:
        return
    session.messages = list(messages)
    if store is not None:
        store.save(session)


def _switch_result(session: Session, output: str) -> LocalCommandResult:
    return LocalCommandResult(
        handled=True,
        output=output,
        messages=list(session.messages),
        session=session,
    )


def _turn_persistence(
    store: SessionStore | None,
    session: Session | None,
) -> tuple[Callable[[list[ChatMessage]], None] | None, Callable[[list[ChatMessage]], None] | None]:
    """Callbacks that append/replace turn messages in the SQLite writer."""

    if store is None or session is None:
        return None, None

    def append(messages: list[ChatMessage]) -> None:
        if messages:
            store.append_messages(session.id, list(messages))

    def replace(messages: list[ChatMessage]) -> None:
        store.replace_messages(session, list(messages))

    return append, replace


def _handle_clear_command(
    *,
    session: Session | None,
    store: SessionStore | None,
    messages: list[ChatMessage],
    cwd: str,
    system_prompt: str | None,
    model_name: str,
) -> LocalCommandResult:
    if store is None:
        return LocalCommandResult(handled=True, output="No session store.")
    from microcode.hooks.runtime import end_session_hooks, start_session_hooks

    end_session_hooks(session)
    _save_current_session(session, store, messages)
    fresh = create_fresh_session(
        store,
        cwd=cwd,
        messages=messages,
        system_prompt=system_prompt,
        model_name=model_name,
    )
    start_session_hooks(fresh)
    previous = session.id if session is not None else "(none)"
    return _switch_result(fresh, f"session: {fresh.id}\nprevious: {previous}")


def _handle_resume_command(
    text: str,
    *,
    session: Session | None,
    store: SessionStore | None,
    messages: list[ChatMessage],
    cwd: str,
    model: ModelAdapter | None = None,
    tools: ToolRegistry | None = None,
    usage: UsageLedger | None = None,
) -> LocalCommandResult:
    if store is None:
        return LocalCommandResult(handled=True, output="No session store.")
    parts = text.strip().split(None, 1)
    token = parts[1].strip() if len(parts) > 1 else ""
    target: Session | None
    if token:
        target = resolve_session_ref(store, token)
        if target is None:
            return LocalCommandResult(handled=True, output=f"Session not found: {token}")
        target_arg: Session | str = target
    else:
        target_arg = ""
    from microcode.hooks.runtime import end_session_hooks, start_session_hooks

    try:
        end_session_hooks(session)
        _save_current_session(session, store, messages)
        result = resume_session(
            store,
            target_arg,
            cwd=cwd,
            model=model,
            tools=tools,
            usage=usage,
        )
    except FileNotFoundError:
        return LocalCommandResult(handled=True, output="No saved sessions.")
    except Exception as error:  # noqa: BLE001
        return LocalCommandResult(handled=True, output=f"Could not resume session: {error}")
    resumed = result.session
    start_session_hooks(resumed)
    output = result.resumed_notice
    if result.pause_notice:
        output = f"{output}\n{result.pause_notice}"
    return _switch_result(resumed, output)


def _handle_session_command(
    text: str,
    *,
    session: Session | None,
    store: SessionStore | None,
    messages: list[ChatMessage],
    cwd: str,
    system_prompt: str | None,
    model_name: str,
    model: ModelAdapter | None = None,
    tools: ToolRegistry | None = None,
    usage: UsageLedger | None = None,
) -> LocalCommandResult:
    from microcode.session.store import summarize_session

    if store is None:
        return LocalCommandResult(handled=True, output="No session store.")
    _name, args, _is_command = parse_command(text)
    parts = args.split(None, 1)
    if not parts:
        if session is None:
            return LocalCommandResult(handled=True, output="No active session.")
        return LocalCommandResult(handled=True, output=summarize_session(session))
    action = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""
    if action == "list":
        return LocalCommandResult(handled=True, output=format_session_candidates(recent_sessions(store)))
    if action == "new":
        return _handle_clear_command(
            session=session,
            store=store,
            messages=messages,
            cwd=cwd,
            system_prompt=system_prompt,
            model_name=model_name,
        )
    if action == "resume":
        if not rest:
            listing = format_session_candidates(recent_sessions(store))
            return LocalCommandResult(
                handled=True,
                output=listing + "\nResume with /session resume <index|id>.",
            )
        target = resolve_session_ref(store, rest)
        if target is None:
            return LocalCommandResult(handled=True, output=f"Session not found: {rest}")
        from microcode.hooks.runtime import end_session_hooks, start_session_hooks

        end_session_hooks(session)
        _save_current_session(session, store, messages)
        result = resume_session(
            store,
            target,
            cwd=cwd,
            model=model,
            tools=tools,
            usage=usage,
        )
        target = result.session
        start_session_hooks(target)
        output = f"session: resumed {target.id}\n{result.resumed_notice}"
        if result.pause_notice:
            output = f"{output}\n{result.pause_notice}"
        return _switch_result(target, output)
    if action == "delete":
        if not rest:
            return LocalCommandResult(handled=True, output=SESSION_DELETE_USAGE)
        target = resolve_session_ref(store, rest)
        if target is None:
            return LocalCommandResult(handled=True, output=f"Session not found: {rest}")
        deleting_current = session is not None and target.id == session.id
        if deleting_current:
            from microcode.hooks.runtime import end_session_hooks

            end_session_hooks(session)
        if not deleting_current:
            _save_current_session(session, store, messages)
        if not store.delete(target.id):
            return LocalCommandResult(handled=True, output=f"Session not found: {rest}")
        if not deleting_current:
            return LocalCommandResult(handled=True, output=f"deleted: {target.id}")
        fresh = create_fresh_session(
            store,
            cwd=cwd,
            messages=messages,
            system_prompt=system_prompt,
            model_name=model_name,
            avoid_id=target.id,
        )
        from microcode.hooks.runtime import start_session_hooks

        start_session_hooks(fresh)
        return _switch_result(fresh, f"deleted: {target.id}\nsession: {fresh.id}")
    return LocalCommandResult(
        handled=True,
        output="Usage: /session  |  /session list  |  /session resume [index|id]  |  /session new  |  /session delete <index|id>",
    )


def _handle_permissions_command(text: str, permissions: PermissionStore | None) -> str:
    if permissions is None:
        return "No permission store."
    action, kind, key = parse_permissions_command(text)
    if action == "show":
        return permissions.format()
    if action == "clear":
        permissions.clear()
        return "Cleared session and local permission rules."
    if action == "remove":
        removed = False
        if kind == "write":
            removed = permissions.remove("write", key)
        elif kind == "command":
            removed = permissions.remove("command", key)
        if removed:
            return f"Removed {kind} {key}"
        return f"Not found: {kind} {key}"
    return PERMISSIONS_USAGE


def _handle_mode_command(text: str, session: Session | None, store: SessionStore | None) -> str:
    if session is None:
        return "No active session."
    action, mode = parse_mode_command(text)
    if action == "show":
        return format_permission_mode(session.permission_mode)
    if action == "set":
        session.permission_mode = mode
        if store is not None:
            store.save(session)
        return format_permission_mode(session.permission_mode)
    return MODE_USAGE


def _handle_skills_command(
    text: str,
    cwd: str,
    messages: list[ChatMessage] | None = None,
) -> str:
    _name, args, _is_command = parse_command(text)
    parts = args.split(None, 1)
    if not parts:
        return _format_skills_listing(cwd, messages)
    action = parts[0].lower()
    rest = parts[1].strip() if len(parts) > 1 else ""
    if action == "info":
        if not rest:
            return "Usage: /skills info <name>"
        skill = load_skill(cwd, rest)
        if skill is None:
            return f"Unknown skill: {rest}"
        return "\n".join(
            [
                f"name: {skill.name}",
                f"description: {skill.description}",
                f"path: {skill.path}",
            ]
        )
    if action == "reload":
        from microcode.commands.catalog import command_load_warnings, reload_skill_commands

        skills = discover_skills(cwd)
        reload_skill_commands(cwd)
        lines = [f"Reloaded {len(skills)} skill(s).", format_skill_list(skills)]
        warnings = [item for item in command_load_warnings() if "skill" in item.lower()]
        lines.extend(warnings)
        return "\n".join(lines)
    return "Usage: /skills  |  /skills info <name>  |  /skills reload"


def _format_skills_listing(cwd: str, messages: list[ChatMessage] | None = None) -> str:
    listing = format_skill_list(discover_skills(cwd))
    active = activated_names(cwd, messages)
    if not active:
        return listing
    lines = [listing, "", "已激活"]
    lines.extend(active)
    return "\n".join(lines)


def handle_local_command(text: str) -> str | None:
    """Return a local command name, or None if the line should go to shortcuts or the model."""

    return local_command_name(text)


@dataclass
class LocalCommandResult:
    handled: bool
    exit: bool = False
    output: str = ""
    messages: list[ChatMessage] | None = None
    model: ModelAdapter | None = None
    session: Session | None = None
    prompt: str | None = None
    expand_prompt: bool = True


def apply_local_command(
    text: str,
    *,
    model: ModelAdapter,
    tools: ToolRegistry,
    messages: list[ChatMessage],
    cwd: str,
    session: Session | None = None,
    store: SessionStore | None = None,
    memory: ProjectMemory | None = None,
    system_prompt: str | None = None,
    mcp_status: str | None = None,
    permissions: PermissionStore | None = None,
    todos: TodoStore | None = None,
    jobs: JobStore | None = None,
    usage: UsageLedger | None = None,
) -> LocalCommandResult:
    """Run a local slash command without leaking turn bindings to later calls."""

    from microcode.agents.runtime import turn_scope

    values: dict[str, object] = {}
    if session is not None:
        values["session_id"] = session.id
    with turn_scope(**values):
        return _apply_local_command(
            text,
            model=model,
            tools=tools,
            messages=messages,
            cwd=cwd,
            session=session,
            store=store,
            memory=memory,
            system_prompt=system_prompt,
            mcp_status=mcp_status,
            permissions=permissions,
            todos=todos,
            jobs=jobs,
            usage=usage,
        )


def _apply_local_command(
    text: str,
    *,
    model: ModelAdapter,
    tools: ToolRegistry,
    messages: list[ChatMessage],
    cwd: str,
    session: Session | None = None,
    store: SessionStore | None = None,
    memory: ProjectMemory | None = None,
    system_prompt: str | None = None,
    mcp_status: str | None = None,
    permissions: PermissionStore | None = None,
    todos: TodoStore | None = None,
    jobs: JobStore | None = None,
    usage: UsageLedger | None = None,
) -> LocalCommandResult:
    """Run a local slash command. `/compact` may call the current model to summarize."""

    from microcode.commands.catalog import ensure_commands

    bind_session_activation(session)
    if session is not None:
        from microcode.agents.runtime import bind_turn

        bind_turn(session_id=session.id)
        from microcode.hooks.runtime import bind_session_hooks

        bind_session_hooks(session)
    ensure_commands(cwd)
    command = resolve_command(text)
    if command is not None and command.type == CommandType.PROMPT:
        return LocalCommandResult(handled=False, prompt=text)
    local = handle_local_command(text)
    if local is None:
        if unknown_slash_command(text) is not None:
            return LocalCommandResult(handled=True, output=UNKNOWN_COMMAND)
        return LocalCommandResult(handled=False)
    if command is not None:
        _name, args, _is_command = parse_command(text)
        text = command.slash_name + (f" {args}" if args else "")
    if permissions is not None and session is not None:
        permissions.bind_session(session, store)
    from microcode.hooks.runtime import fire

    fire("command_execute", cwd=cwd, command_name=local, message=text)
    if local == "exit":
        from microcode.hooks.runtime import end_session_hooks

        end_session_hooks(session)
        return LocalCommandResult(handled=True, exit=True, output="bye")
    current = list(messages)
    current_model = model
    ledger = usage
    if ledger is None:
        ledger = UsageLedger.from_dict(session.usage if session is not None else None)

    if local == "list":
        from microcode.commands.catalog import with_file_command_warnings

        return LocalCommandResult(
            handled=True,
            output=with_file_command_warnings(format_command_list()),
        )
    if local == "help":
        from microcode.commands.catalog import with_file_command_warnings

        _name, help_args, _is_command = parse_command(text)
        return LocalCommandResult(
            handled=True,
            output=with_file_command_warnings(format_help(help_args)),
        )
    if local == "collapse":
        return LocalCommandResult(
            handled=True,
            output="Collapse is available in the TUI and web view.",
        )
    if local == "status":
        return LocalCommandResult(
            handled=True,
            output=format_status(
                cwd=cwd,
                messages=current,
                session=session,
                memory=memory,
                permissions=permissions,
                model=current_model,
                usage=ledger,
                tools=tools,
            ),
        )
    if local == "replay":
        return LocalCommandResult(
            handled=True,
            output=_handle_replay(text, session=session, store=store, messages=current),
        )
    if local == "tape":
        action, limit = parse_tape_args(text)
        if action == "path":
            return LocalCommandResult(handled=True, output=str(tape_path(cwd)))
        if action == "show":
            return LocalCommandResult(handled=True, output=format_tape(cwd, limit=limit))
        return LocalCommandResult(handled=True, output="Usage: /tape  |  /tape <n>  |  /tape path")
    if local == "fixture":
        return LocalCommandResult(
            handled=True,
            output=export_fixture(
                cwd,
                current,
                session_id=session.id if session is not None else "",
            ),
        )
    if local == "model":
        arg = text[len("/model") :].strip()
        if not arg:
            return LocalCommandResult(handled=True, output=describe_model(current_model))
        current_model, message = apply_model_switch(current_model, tools, arg)
        if session is not None:
            session.model_name = model_label(current_model)
            if store is not None:
                store.save(session)
        return LocalCommandResult(handled=True, output=message, model=current_model)
    if local == "cost":
        return LocalCommandResult(
            handled=True,
            output=ledger.format(model_name=model_label(current_model), messages=current),
        )
    if local == "clear":
        return _handle_clear_command(
            session=session,
            store=store,
            messages=current,
            cwd=cwd,
            system_prompt=system_prompt,
            model_name=model_label(current_model),
        )
    if local == "session":
        return _handle_session_command(
            text,
            session=session,
            store=store,
            messages=current,
            cwd=cwd,
            system_prompt=system_prompt,
            model_name=model_label(current_model),
            model=current_model,
            tools=tools,
            usage=ledger,
        )
    if local == "resume":
        return _handle_resume_command(
            text,
            session=session,
            store=store,
            messages=current,
            cwd=cwd,
            model=current_model,
            tools=tools,
            usage=ledger,
        )
    if local == "sessions":
        if store is None:
            return LocalCommandResult(handled=True, output="No session store.")
        return LocalCommandResult(handled=True, output=summarize_session_list(store.list_sessions()))
    if local == "undo":
        if session is None:
            return LocalCommandResult(handled=True, output="No active session.")
        return LocalCommandResult(
            handled=True, output=undo_last_writes(session=session, store=store, cwd=cwd)
        )
    if local == "redo":
        if session is None:
            return LocalCommandResult(handled=True, output="No active session.")
        return LocalCommandResult(handled=True, output=redo_writes(session=session, store=store, cwd=cwd))
    if local == "mode":
        return LocalCommandResult(handled=True, output=_handle_mode_command(text, session, store))
    if local == "plan":
        from microcode.session.plan import parse_plan_command, plan_task_text

        if parse_plan_command(text) == "task":
            if session is None:
                return LocalCommandResult(handled=True, output="No active session.")
            session.plan_only = True
            if store is not None:
                store.save(session)
            return LocalCommandResult(
                handled=False,
                output="plan-only: on",
                prompt=plan_task_text(text),
                expand_prompt=False,
            )
        return LocalCommandResult(handled=True, output=_handle_plan_command(text, session, store))
    if local == "do":
        return LocalCommandResult(handled=True, output=_handle_plan_command("/plan off", session, store))
    if local == "checkpoints":
        if session is None:
            return LocalCommandResult(handled=True, output="No active session.")
        return LocalCommandResult(handled=True, output=format_checkpoints(session))
    if local == "rewind-preview":
        if session is None:
            return LocalCommandResult(handled=True, output="No active session.")
        return LocalCommandResult(
            handled=True,
            output=preview_rewind(session=session, target_id=parse_rewind_target(text)),
        )
    if local == "rewind":
        if session is None:
            return LocalCommandResult(handled=True, output="No active session.")
        return LocalCommandResult(
            handled=True,
            output=rewind_writes(
                session=session,
                store=store,
                cwd=cwd,
                target_id=parse_rewind_target(text),
            ),
        )
    if local == "compact":
        current, report = compact_messages(
            current,
            force=True,
            cwd=cwd,
            model=current_model,
            usage=ledger,
            tools=tools,
            transcript_path=str(tape_path(cwd)),
        )
        if session is not None:
            if store is not None:
                store.save_snapshot(session, current)
            else:
                session.messages = current
        if report.compacted:
            fire("compact", cwd=cwd, message=report.summary())
        return LocalCommandResult(handled=True, output=report.summary(), messages=current)
    if local == "memory":
        if memory is None:
            return LocalCommandResult(handled=True, output="No project memory store.")
        action, _note = parse_memory_command(text)
        if action == "show":
            return LocalCommandResult(handled=True, output=memory.display())
        return LocalCommandResult(
            handled=True,
            output="Usage: /memory (shows the project and user MEMORY.md indexes)",
        )
    if local == "skills":
        return LocalCommandResult(
            handled=True,
            output=_handle_skills_command(text, cwd, current),
        )
    if local == "hooks":
        from microcode.hooks.runtime import handle_hooks_command

        return LocalCommandResult(handled=True, output=handle_hooks_command(text, cwd))
    if local == "mcp":
        return LocalCommandResult(
            handled=True,
            output=mcp_status or "No MCP servers. Add .microcode/mcp.json",
        )
    if local == "permissions":
        return LocalCommandResult(handled=True, output=_handle_permissions_command(text, permissions))
    if local == "todos":
        return LocalCommandResult(
            handled=True,
            output=todos.format() if todos is not None else "No todo list.",
        )
    if local == "jobs":
        return LocalCommandResult(
            handled=True,
            output=jobs.format() if jobs is not None else "No job list.",
        )
    if local == "bg":
        from microcode.agents.tasks import get_task_manager

        moved = get_task_manager(cwd).request_background()
        return LocalCommandResult(
            handled=True,
            output="Moved the foreground sub-agent to the background." if moved else "No foreground sub-agent is running.",
        )
    if local == "readiness":
        return LocalCommandResult(handled=True, output=build_readiness_report().format())
    if local == "init":
        report = run_init(cwd, memory)
        if system_prompt is not None:
            current = apply_system_message(
                current,
                build_system_prompt(
                    system_prompt,
                    cwd,
                    memory=memory.index_text() if memory is not None else None,
                    tools=tools,
                    plan_only=bool(session.plan_only) if session is not None else False,
                ),
            )
            if session is not None:
                session.messages = current
                if store is not None:
                    store.save(session)
            return LocalCommandResult(handled=True, output=report, messages=current)
        return LocalCommandResult(handled=True, output=report)
    return LocalCommandResult(handled=True, output="Unknown command. Type /help.")


def _print_local(text: str) -> None:
    if not text:
        return
    if text.endswith("\n"):
        print(text, end="", file=sys.stderr)
    else:
        print(text, file=sys.stderr)


def run_user_turn(
    *,
    model: ModelAdapter,
    tools: ToolRegistry,
    messages: list[ChatMessage],
    user_text: str,
    cwd: str,
    on_tool_start: Callable[[str, dict], None] | None = None,
    on_tool_result: Callable[[str, str, bool], None] | None = None,
    on_assistant_message: Callable[[str], None] | None = None,
    on_text_delta: Callable[[str], None] | None = None,
    on_event: Callable[..., None] | None = None,
    on_write_preview: Callable[[str, str], None] | None = None,
    on_approve: Callable[[str], Any] | None = None,
    on_revise_write: Callable[[str, str, str], Any] | None = None,
    on_ask_user: Callable[[str], str] | None = None,
    session: Session | None = None,
    store: SessionStore | None = None,
    compact_max_chars: int | None = None,
    on_compact: Callable[[CompactReport], None] | None = None,
    permissions: PermissionStore | None = None,
    todos: TodoStore | None = None,
    jobs: JobStore | None = None,
    system_prompt: str | None = None,
    memory: ProjectMemory | None = None,
    usage: UsageLedger | None = None,
    max_steps: int = 20,
    turn_id: str = "",
    cancel=None,
    expand_prompt: bool = True,
) -> list[ChatMessage]:
    """Append one user message and run the agent loop on the shared history."""

    if permissions is not None and session is not None:
        permissions.bind_session(session, store)
    bind_session_activation(session)
    if session is not None:
        from microcode.hooks.runtime import start_session_hooks

        start_session_hooks(session, on_event=on_event)
    append_message, replace_messages = _turn_persistence(store, session)
    next_messages, turn_start, tape, current_checkpoint = _prepare_user_turn(
        model=model,
        messages=messages,
        user_text=user_text,
        cwd=cwd,
        session=session,
        store=store,
        system_prompt=system_prompt,
        memory=memory,
        turn_id=turn_id,
        tools=tools,
        expand_prompt=expand_prompt,
    )
    fork = _fork_skill_request(user_text, cwd) if expand_prompt else None
    if fork is not None:
        skill, arguments = fork
        from microcode.skills.executor import run_fork_skill

        reply = run_fork_skill(
            skill=skill,
            arguments=arguments,
            history=list(messages),
            model=model,
            tools=tools,
            cwd=cwd,
            plan_only=bool(session.plan_only) if session is not None else False,
            permission_mode=session.permission_mode if session is not None else "ask",
            on_tool_start=on_tool_start,
            on_tool_result=on_tool_result,
            on_write_preview=on_write_preview,
            on_approve=on_approve,
            on_revise_write=on_revise_write,
            checkpoint=current_checkpoint,
            permissions=permissions,
            todos=todos,
            jobs=jobs,
            tape=tape,
            cancel=cancel,
        )
        reply_message: ChatMessage = {"role": "assistant", "content": reply}
        next_messages.append(reply_message)
        if append_message is not None:
            append_message([reply_message])
        if on_assistant_message:
            on_assistant_message(reply)
    else:
        if session is not None:
            from microcode.agents.runtime import bind_turn

            bind_turn(session_id=session.id)
        next_messages = run_agent_turn(
            model=model,
            tools=tools,
            messages=next_messages,
            cwd=cwd,
            on_tool_start=on_tool_start,
            on_tool_result=on_tool_result,
            on_assistant_message=on_assistant_message,
            on_text_delta=on_text_delta,
            on_event=on_event,
            on_write_preview=on_write_preview,
            on_approve=on_approve,
            on_revise_write=on_revise_write,
            on_ask_user=on_ask_user,
            checkpoint=current_checkpoint,
            compact_max_chars=compact_max_chars,
            on_compact=on_compact,
            permissions=permissions,
            todos=todos,
            jobs=jobs,
            usage=usage,
            permission_mode=session.permission_mode if session is not None else "ask",
            plan_only=bool(session.plan_only) if session is not None else False,
            cancel=cancel,
            tape=tape,
            thread_id=session.id if session is not None else None,
            max_steps=max_steps,
            on_message_append=append_message,
            on_message_replace=replace_messages,
        )
    return _finish_user_turn(
        next_messages,
        model=model,
        session=session,
        store=store,
        usage=usage,
        checkpoint=current_checkpoint,
        turn_start=turn_start,
        memory=memory,
        user_text=user_text,
        cwd=cwd,
        cancel=cancel,
        async_mode=False,
    )


async def arun_user_turn(
    *,
    model: ModelAdapter,
    tools: ToolRegistry,
    messages: list[ChatMessage],
    user_text: str,
    cwd: str,
    on_tool_start: Callable[[str, dict], None] | None = None,
    on_tool_result: Callable[[str, str, bool], None] | None = None,
    on_assistant_message: Callable[[str], None] | None = None,
    on_text_delta: Callable[[str], None] | None = None,
    on_event: Callable[..., None] | None = None,
    on_write_preview: Callable[[str, str], None] | None = None,
    on_approve: Callable[[str], Any] | None = None,
    on_revise_write: Callable[[str, str, str], Any] | None = None,
    on_ask_user: Callable[[str], str] | None = None,
    session: Session | None = None,
    store: SessionStore | None = None,
    compact_max_chars: int | None = None,
    on_compact: Callable[[CompactReport], None] | None = None,
    permissions: PermissionStore | None = None,
    todos: TodoStore | None = None,
    jobs: JobStore | None = None,
    system_prompt: str | None = None,
    memory: ProjectMemory | None = None,
    usage: UsageLedger | None = None,
    max_steps: int = 20,
    turn_id: str = "",
    cancel=None,
    expand_prompt: bool = True,
) -> list[ChatMessage]:
    """Async counterpart of run_user_turn for the web event loop."""

    bind_session_activation(session)
    if session is not None:
        from microcode.hooks.runtime import start_session_hooks

        start_session_hooks(session, on_event=on_event)
    append_message, replace_messages = _turn_persistence(store, session)
    next_messages, turn_start, tape, current_checkpoint = _prepare_user_turn(
        model=model,
        messages=messages,
        user_text=user_text,
        cwd=cwd,
        session=session,
        store=store,
        system_prompt=system_prompt,
        memory=memory,
        turn_id=turn_id,
        tools=tools,
        expand_prompt=expand_prompt,
    )
    fork = _fork_skill_request(user_text, cwd) if expand_prompt else None
    if fork is not None:
        skill, arguments = fork
        from microcode.skills.executor import arun_fork_skill

        reply = await arun_fork_skill(
            skill=skill,
            arguments=arguments,
            history=list(messages),
            model=model,
            tools=tools,
            cwd=cwd,
            plan_only=bool(session.plan_only) if session is not None else False,
            permission_mode=session.permission_mode if session is not None else "ask",
            on_tool_start=on_tool_start,
            on_tool_result=on_tool_result,
            on_write_preview=on_write_preview,
            on_approve=on_approve,
            on_revise_write=on_revise_write,
            checkpoint=current_checkpoint,
            permissions=permissions,
            todos=todos,
            jobs=jobs,
            tape=tape,
            cancel=cancel,
        )
        reply_message: ChatMessage = {"role": "assistant", "content": reply}
        next_messages.append(reply_message)
        if append_message is not None:
            append_message([reply_message])
        if on_assistant_message:
            on_assistant_message(reply)
    else:
        if session is not None:
            from microcode.agents.runtime import bind_turn

            bind_turn(session_id=session.id)
        next_messages = await arun_agent_turn(
            model=model,
            tools=tools,
            messages=next_messages,
            cwd=cwd,
            on_tool_start=on_tool_start,
            on_tool_result=on_tool_result,
            on_assistant_message=on_assistant_message,
            on_text_delta=on_text_delta,
            on_event=on_event,
            on_write_preview=on_write_preview,
            on_approve=on_approve,
            on_revise_write=on_revise_write,
            on_ask_user=on_ask_user,
            checkpoint=current_checkpoint,
            compact_max_chars=compact_max_chars,
            on_compact=on_compact,
            permissions=permissions,
            todos=todos,
            jobs=jobs,
            usage=usage,
            permission_mode=session.permission_mode if session is not None else "ask",
            plan_only=bool(session.plan_only) if session is not None else False,
            cancel=cancel,
            tape=tape,
            thread_id=session.id if session is not None else None,
            max_steps=max_steps,
            on_message_append=append_message,
            on_message_replace=replace_messages,
        )
    return _finish_user_turn(
        next_messages,
        model=model,
        session=session,
        store=store,
        usage=usage,
        checkpoint=current_checkpoint,
        turn_start=turn_start,
        memory=memory,
        user_text=user_text,
        cwd=cwd,
        cancel=cancel,
        async_mode=True,
    )


def _prepare_user_turn(
    *,
    model: ModelAdapter,
    messages: list[ChatMessage],
    user_text: str,
    cwd: str,
    session: Session | None,
    store: SessionStore | None = None,
    system_prompt: str | None,
    memory: ProjectMemory | None,
    turn_id: str,
    tools: ToolRegistry | None = None,
    expand_prompt: bool = True,
) -> tuple[list[ChatMessage], int, Any, WriteCheckpoint]:
    original_text = user_text
    skill_messages = _inline_skill_messages(original_text, cwd, messages) if expand_prompt else None
    if expand_prompt and skill_messages is None:
        user_text = expand_prompt_command(user_text)
    next_messages = list(messages)
    had_system = bool(next_messages) and next_messages[0].get("role") == "system"
    if system_prompt is not None:
        next_messages = apply_system_message(
            next_messages,
            build_system_prompt(
                system_prompt,
                cwd,
                query=original_text,
                memory=memory.index_text() if memory is not None else None,
                tools=tools,
                plan_only=bool(session.plan_only) if session is not None else False,
            ),
        )
    added: list[ChatMessage] = []
    if system_prompt is not None and not had_system and next_messages:
        added.append(dict(next_messages[0]))
    if skill_messages is not None:
        next_messages.extend(skill_messages)
        turn_start = len(next_messages) - len(skill_messages)
        added.extend(skill_messages)
    else:
        user_message: ChatMessage = {"role": "user", "content": user_text}
        next_messages.append(user_message)
        turn_start = len(next_messages) - 1
        added.append(user_message)
    if store is not None and session is not None and added:
        store.append_messages(session.id, added)
    tape = open_turn_tape(cwd, session.id if session is not None else "", turn_id=turn_id)
    if tape is not None:
        tape.record_user(original_text)
    return next_messages, turn_start, tape, WriteCheckpoint()


def _inline_skill_messages(
    user_text: str,
    cwd: str,
    messages: list[ChatMessage],
) -> list[ChatMessage] | None:
    from microcode.commands.catalog import ensure_commands
    from microcode.commands.parser import parse_command
    from microcode.skills.executor import build_inline_messages, load_skill_for_command

    ensure_commands(cwd)
    command = resolve_command(user_text)
    if command is None or command.source != "skill":
        return None
    skill = load_skill_for_command(cwd, command.name)
    if skill is None or skill.mode != "inline":
        return None
    _name, args, _is_command = parse_command(user_text)
    return build_inline_messages(
        cwd=cwd,
        user_text=user_text,
        skill=skill,
        arguments=args,
        messages=messages,
    )


def _fork_skill_request(user_text: str, cwd: str):
    from microcode.commands.catalog import ensure_commands
    from microcode.commands.parser import parse_command
    from microcode.skills.executor import load_skill_for_command

    ensure_commands(cwd)
    command = resolve_command(user_text)
    if command is None or command.source != "skill":
        return None
    skill = load_skill_for_command(cwd, command.name)
    if skill is None or skill.mode != "fork":
        return None
    _name, args, _is_command = parse_command(user_text)
    return skill, args


def _finish_user_turn(
    next_messages: list[ChatMessage],
    *,
    model: ModelAdapter,
    session: Session | None,
    store: SessionStore | None,
    usage: UsageLedger | None,
    checkpoint: WriteCheckpoint,
    turn_start: int,
    memory: ProjectMemory | None = None,
    user_text: str = "",
    cwd: str = "",
    cancel: Any = None,
    async_mode: bool = False,
) -> list[ChatMessage]:
    if session is not None:
        session.messages = next_messages
        session.model_name = model_label(model)
        if usage is not None:
            session.usage = usage.to_dict()
        if checkpoint:
            remember_write_group(session, checkpoint)
        if session.plan_only:
            from microcode.session.plan import build_plan

            session.plan = build_plan(next_messages[turn_start:])
            session.plan_decision = ""
        from microcode.hooks.runtime import persist_once_hooks

        persist_once_hooks(session)
        if store is not None:
            store.save(session)
    if memory is not None:
        cancelled = bool(getattr(cancel, "is_cancelled", lambda: False)())
        last = next_messages[-1] if next_messages else {}
        content = str(last.get("content") or "")
        failed = (
            cancelled
            or (last.get("role") == "assistant" and content == INTERRUPTED_MESSAGE)
            or content.startswith("Model API error")
        )
        after_memory_turn(
            memory,
            model,
            next_messages,
            session_id=session.id if session is not None else "",
            user_text=user_text,
            success=not failed,
            async_mode=async_mode,
            cwd=cwd or None,
        )
    return next_messages


def _run_repl_turn(*, hub: _CliStdinHub | None, **kwargs: Any) -> list[ChatMessage]:
    if hub is None:
        return run_user_turn(**kwargs)
    from microcode.agent.cancel import TurnCancel

    token = TurnCancel()
    box: dict[str, Any] = {}

    def worker() -> None:
        try:
            box["value"] = run_user_turn(cancel=token, **kwargs)
        except BaseException as error:  # noqa: BLE001
            box["error"] = error

    hub.turn_active = True
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    try:
        while thread.is_alive():
            thread.join(0.05)
    except KeyboardInterrupt:
        token.cancel()
        thread.join()
        raise
    finally:
        hub.turn_active = False
    if "error" in box:
        raise box["error"]
    return box["value"]


def run_repl(
    *,
    model: ModelAdapter,
    tools: ToolRegistry,
    messages: list[ChatMessage],
    cwd: str,
    on_tool_start: Callable[[str, dict], None] | None = None,
    on_tool_result: Callable[[str, str, bool], None] | None = None,
    on_assistant_message: Callable[[str], None] | None = None,
    on_text_delta: Callable[[str], None] | None = None,
    on_event: Callable[..., None] | None = None,
    on_write_preview: Callable[[str, str], None] | None = None,
    on_approve: Callable[[str], Any] | None = None,
    on_revise_write: Callable[[str, str, str], Any] | None = None,
    on_ask_user: Callable[[str], str] | None = None,
    read_line: Callable[[], str] | None = None,
    session: Session | None = None,
    store: SessionStore | None = None,
    compact_max_chars: int | None = None,
    on_compact: Callable[[CompactReport], None] | None = None,
    memory: ProjectMemory | None = None,
    system_prompt: str | None = None,
    mcp_status: str | None = None,
    permissions: PermissionStore | None = None,
    todos: TodoStore | None = None,
    jobs: JobStore | None = None,
    usage: UsageLedger | None = None,
) -> list[ChatMessage]:
    """Keep asking for user input until /exit. Reuses the same messages list."""

    global _ACTIVE_CLI_HUB
    hub = None
    if read_line is None:
        hub = _CliStdinHub(cwd)
        _ACTIVE_CLI_HUB = hub
        read = hub.readline
    else:
        read = read_line
    current = list(messages)
    current_model = model
    ledger = usage
    if ledger is None:
        ledger = UsageLedger.from_dict(session.usage if session is not None else None)
    print("Interactive session. Type /help or /exit.", file=sys.stderr)
    if session is not None:
        print(f"session: {session.id}", file=sys.stderr)

    try:
        while True:
            print("you> ", end="", file=sys.stderr, flush=True)
            try:
                raw = read()
            except KeyboardInterrupt:
                print(file=sys.stderr)
                continue
            if raw == "":
                print(file=sys.stderr)
                break

            text = raw.strip()
            if not text:
                continue

            local = apply_local_command(
                text,
                model=current_model,
                tools=tools,
                messages=current,
                cwd=cwd,
                session=session,
                store=store,
                memory=memory,
                system_prompt=system_prompt,
                mcp_status=mcp_status,
                permissions=permissions,
                todos=todos,
                jobs=jobs,
                usage=ledger,
            )
            if local.session is not None:
                session = local.session
                if permissions is not None:
                    permissions.bind_session(session, store)
            if local.handled:
                if local.messages is not None:
                    current = local.messages
                elif local.session is not None:
                    current = list(local.session.messages)
                if local.model is not None:
                    current_model = local.model
                if local.exit:
                    _print_local(local.output)
                    break
                _print_local(local.output)
                continue
            if local.output:
                _print_local(local.output)
            expand_prompt = True
            if local.prompt:
                text = local.prompt
                expand_prompt = local.expand_prompt
            else:
                shortcut = parse_tool_shortcut(text)
                if isinstance(shortcut, str):
                    print(shortcut, file=sys.stderr)
                    continue
                if shortcut is not None:
                    result = execute_tool_shortcut(
                        shortcut,
                        tools=tools,
                        cwd=cwd,
                        on_write_preview=on_write_preview,
                        on_approve=on_approve,
                        on_revise_write=on_revise_write,
                        session=session,
                        store=store,
                        permissions=permissions,
                        jobs=jobs,
                    )
                    flag = "ok" if result.ok else "error"
                    print(f"{shortcut.tool_name} [{flag}]\n{result.output}", file=sys.stderr)
                    continue

            current = _run_repl_turn(
                hub=hub,
                model=current_model,
                tools=tools,
                messages=current,
                user_text=text,
                cwd=cwd,
                on_tool_start=on_tool_start,
                on_tool_result=on_tool_result,
                on_assistant_message=on_assistant_message,
                on_text_delta=on_text_delta,
                on_event=on_event,
                on_write_preview=on_write_preview,
                on_approve=on_approve,
                on_revise_write=on_revise_write,
                on_ask_user=on_ask_user,
                session=session,
                store=store,
                compact_max_chars=compact_max_chars,
                on_compact=on_compact,
                permissions=permissions,
                todos=todos,
                jobs=jobs,
                system_prompt=system_prompt,
                memory=memory,
                usage=ledger,
                expand_prompt=expand_prompt,
            )
        return current
    finally:
        _ACTIVE_CLI_HUB = None
        if jobs is not None:
            report = jobs.kill_all()
            if report != "No running jobs.":
                print(report, file=sys.stderr)
