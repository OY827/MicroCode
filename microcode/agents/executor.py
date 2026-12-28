from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Callable

from microcode.agent.cancel import TurnCancel, TurnCancelled
from microcode.agents.filter import build_child_registry
from microcode.agents.fork import build_fork_messages, history_has_fork_boilerplate
from microcode.agents.loader import get_loader
from microcode.agents.models import PLAN_ONLY_AGENT_TYPES, WRITE_TOOLS, AgentDef, normalize_agent_type
from microcode.agents.runtime import bind_turn, current_turn
from microcode.agents.tasks import get_task_manager
from microcode.context.manager import CompactBreaker, ContentReplacementState, RecoveryState
from microcode.model.usage import UsageLedger
from microcode.session.permissions import PermissionStore
from microcode.tools.registry import ToolContext, ToolRegistry, ToolResult, execution_timeout_seconds

FOREGROUND_TIMEOUT_ATTR = "SUBAGENT_TIMEOUT_SECONDS"


def run_agent_tool(input_data: dict, context: ToolContext) -> ToolResult:
    prompt = str(input_data.get("prompt") or "").strip()
    description = str(input_data.get("description") or "").strip()
    raw_type = str(input_data.get("subagent_type") or "").strip()
    agent_type = normalize_agent_type(raw_type)
    isolation = str(input_data.get("isolation") or "").strip()
    team_result = _maybe_spawn_teammate(input_data, context)
    if team_result is not None:
        return team_result
    turn = current_turn()
    plan_only = bool(turn.get("plan_only") or getattr(context, "plan_only", False))
    parent_messages = list(turn.get("messages") or getattr(context, "parent_messages", None) or [])
    if history_has_fork_boilerplate(parent_messages) or turn.get("nested"):
        return ToolResult(ok=False, output="This sub-agent cannot call Agent again.")
    if not agent_type:
        if plan_only:
            return ToolResult(ok=False, output="plan-only cannot start a Fork sub-agent.")
        return _start_fork(
            prompt=prompt,
            description=description,
            context=context,
            parent_messages=parent_messages,
            plan_only=plan_only,
            model_name=str(input_data.get("model") or "").strip(),
            name=str(input_data.get("name") or "fork").strip() or "fork",
            isolate=isolation == "worktree",
        )
    definition = get_loader(_control_cwd(context)).get(agent_type)
    if definition is None:
        known = ", ".join(get_loader(_control_cwd(context)).names()) or "(none)"
        return ToolResult(ok=False, output=f"Unknown subagent_type: {agent_type}. Available: {known}")
    background = bool(input_data.get("run_in_background")) or definition.background
    if plan_only and (background or agent_type not in PLAN_ONLY_AGENT_TYPES):
        return ToolResult(
            ok=False,
            output="plan-only allows only read-only explore or plan sub-agents.",
        )
    return _start_defined(
        definition=definition,
        prompt=prompt,
        description=description,
        context=context,
        background=background,
        plan_only=plan_only,
        model_name=str(input_data.get("model") or "").strip(),
        name=str(input_data.get("name") or definition.agent_type).strip() or definition.agent_type,
        isolate=_should_isolate(isolation, definition.isolation),
    )


def _maybe_spawn_teammate(input_data: dict, context: ToolContext) -> ToolResult | None:
    from microcode.teams.manager import get_team_manager
    from microcode.teams.spawn import spawn_teammate

    requested_team = str(input_data.get("team_name") or "").strip()
    name = str(input_data.get("name") or "").strip()
    manager = get_team_manager(_control_cwd(context))
    if requested_team and not manager.has_active_team():
        return ToolResult(
            ok=False,
            output="No active team. Create one with TeamCreate first.",
        )
    if manager.has_active_team() and name:
        return spawn_teammate(input_data, context)
    if manager.has_active_team() and requested_team and not name:
        return ToolResult(ok=False, output="Teammate spawn requires a non-empty name.")
    return None


def run_isolated_agent(
    *,
    messages: list[dict[str, Any]],
    context: ToolContext,
    tools: ToolRegistry,
    max_steps: int,
    plan_only: bool,
    permission_mode: str,
    prefix: str,
    model: Any | None = None,
    usage: UsageLedger | None = None,
    cancel: Any = None,
    prefix_tools: bool = True,
    on_ask_user: Any = None,
    on_event: Any = None,
    record_nested_user: bool = True,
) -> tuple[str, UsageLedger]:
    from microcode.agent.graph import run_graph_turn

    kwargs, child_usage = _isolated_turn_kwargs(
        messages=messages,
        context=context,
        tools=tools,
        max_steps=max_steps,
        plan_only=plan_only,
        permission_mode=permission_mode,
        prefix=prefix,
        model=model,
        usage=usage,
        cancel=cancel,
        prefix_tools=prefix_tools,
        on_ask_user=on_ask_user,
        on_event=on_event,
        record_nested_user=record_nested_user,
    )
    nested = run_graph_turn(**kwargs)
    bind_turn(nested=False)
    return _last_assistant(nested), child_usage


async def arun_isolated_agent(
    *,
    messages: list[dict[str, Any]],
    context: ToolContext,
    tools: ToolRegistry,
    max_steps: int,
    plan_only: bool,
    permission_mode: str,
    prefix: str,
    model: Any | None = None,
    usage: UsageLedger | None = None,
    cancel: Any = None,
    prefix_tools: bool = True,
    on_ask_user: Any = None,
    on_event: Any = None,
    record_nested_user: bool = True,
) -> tuple[str, UsageLedger]:
    from microcode.agent.graph import arun_graph_turn

    kwargs, child_usage = _isolated_turn_kwargs(
        messages=messages,
        context=context,
        tools=tools,
        max_steps=max_steps,
        plan_only=plan_only,
        permission_mode=permission_mode,
        prefix=prefix,
        model=model,
        usage=usage,
        cancel=cancel,
        prefix_tools=prefix_tools,
        on_ask_user=on_ask_user,
        on_event=on_event,
        record_nested_user=record_nested_user,
    )
    nested = await arun_graph_turn(**kwargs)
    bind_turn(nested=False)
    return _last_assistant(nested), child_usage


def _isolated_turn_kwargs(
    *,
    messages: list[dict[str, Any]],
    context: ToolContext,
    tools: ToolRegistry,
    max_steps: int,
    plan_only: bool,
    permission_mode: str,
    prefix: str,
    model: Any | None,
    usage: UsageLedger | None,
    cancel: Any,
    prefix_tools: bool,
    on_ask_user: Any,
    on_event: Any,
    record_nested_user: bool,
) -> tuple[dict[str, Any], UsageLedger]:
    child_usage = usage if usage is not None else UsageLedger()
    prefix_label = prefix or "subagent"

    def on_tool_start(name: str, args: dict) -> None:
        if context.on_tool_start:
            label = f"{prefix_label}/{name}" if prefix_tools else name
            context.on_tool_start(label, args)

    def on_tool_result(name: str, output: str, is_error: bool) -> None:
        if context.on_tool_result:
            label = f"{prefix_label}/{name}" if prefix_tools else name
            context.on_tool_result(label, output, is_error)

    nested_tape = context.tape.spawn() if context.tape is not None else None
    if nested_tape is not None and record_nested_user:
        user_text = ""
        for message in reversed(messages):
            if message.get("role") == "user" and str(message.get("content") or "").strip():
                user_text = str(message.get("content") or "")
                break
        nested_tape.record_user(user_text)
    bind_turn(nested=True, messages=messages, plan_only=plan_only, tools=tools, agent_type=prefix)
    control = _control_cwd(context)
    tool_cwd = context.cwd
    isolated = _is_isolated_cwd(tool_cwd, control)
    kwargs = dict(
        model=model or context.model,
        tools=tools,
        messages=messages,
        cwd=control,
        tool_cwd=tool_cwd,
        max_steps=max_steps,
        on_tool_start=on_tool_start if context.on_tool_start else None,
        on_tool_result=on_tool_result if context.on_tool_result else None,
        on_write_preview=None if plan_only else context.on_write_preview,
        on_approve=None if plan_only else context.on_approve,
        on_revise_write=None if plan_only else context.on_revise_write,
        on_ask_user=None if plan_only else on_ask_user,
        checkpoint=None if plan_only or isolated else context.checkpoint,
        permissions=None if plan_only else context.permissions,
        todos=None if plan_only else context.todos,
        jobs=None if plan_only else context.jobs,
        usage=child_usage,
        permission_mode="read" if plan_only else permission_mode,
        tape=nested_tape,
        timeout_scope=getattr(context, "timeout_scope", None),
        plan_only=plan_only,
        cancel=cancel if cancel is not None else context.cancel,
        replacement_state=ContentReplacementState(),
        recovery_state=RecoveryState(),
        compact_breaker=CompactBreaker(),
        nested=True,
        on_event=on_event,
    )
    return kwargs, child_usage


def _nested_context(
    *,
    cwd: str,
    model: Any,
    permission_mode: str,
    plan_only: bool,
    on_tool_start=None,
    on_tool_result=None,
    on_write_preview=None,
    on_approve=None,
    on_revise_write=None,
    checkpoint=None,
    permissions=None,
    todos=None,
    jobs=None,
    tape=None,
    cancel=None,
) -> ToolContext:
    return ToolContext(
        cwd=cwd,
        control_cwd=cwd,
        on_tool_start=on_tool_start,
        on_tool_result=on_tool_result,
        on_write_preview=None if plan_only else on_write_preview,
        on_approve=None if plan_only else on_approve,
        on_revise_write=None if plan_only else on_revise_write,
        checkpoint=None if plan_only else checkpoint,
        permissions=None if plan_only else permissions,
        todos=None if plan_only else todos,
        jobs=None if plan_only else jobs,
        model=model,
        permission_mode="read" if plan_only else permission_mode,
        tape=tape,
        cancel=cancel,
    )


def run_skill_or_hook_agent(
    *,
    messages: list[dict[str, Any]],
    context: ToolContext,
    parent_tools: ToolRegistry,
    max_steps: int,
    plan_only: bool,
    permission_mode: str,
    prefix: str,
    on_ask_user: Any = None,
    on_event: Any = None,
) -> str:
    from microcode.agents.filter import build_skill_hook_registry

    child_tools = build_skill_hook_registry(parent_tools, plan_only=plan_only)
    summary, _usage = run_isolated_agent(
        messages=messages,
        context=context,
        tools=child_tools,
        max_steps=max_steps,
        plan_only=plan_only,
        permission_mode=permission_mode,
        prefix=prefix,
        prefix_tools=False,
        on_ask_user=on_ask_user,
        on_event=on_event,
        record_nested_user=False,
    )
    return summary


async def arun_skill_or_hook_agent(
    *,
    messages: list[dict[str, Any]],
    context: ToolContext,
    parent_tools: ToolRegistry,
    max_steps: int,
    plan_only: bool,
    permission_mode: str,
    prefix: str,
    on_ask_user: Any = None,
    on_event: Any = None,
) -> str:
    from microcode.agents.filter import build_skill_hook_registry

    child_tools = build_skill_hook_registry(parent_tools, plan_only=plan_only)
    summary, _usage = await arun_isolated_agent(
        messages=messages,
        context=context,
        tools=child_tools,
        max_steps=max_steps,
        plan_only=plan_only,
        permission_mode=permission_mode,
        prefix=prefix,
        prefix_tools=False,
        on_ask_user=on_ask_user,
        on_event=on_event,
        record_nested_user=False,
    )
    return summary


def _start_defined(
    *,
    definition: AgentDef,
    prompt: str,
    description: str,
    context: ToolContext,
    background: bool,
    plan_only: bool,
    model_name: str,
    name: str,
    isolate: bool = False,
) -> ToolResult:
    if context.model is None:
        return ToolResult(ok=False, output="No model available to run a sub-agent.")
    child_plan_only = plan_only or definition.agent_type in {"explore", "plan"} and plan_only
    # plan-only Explore/Plan stay read-only; outside plan-only they follow the definition.
    if plan_only:
        child_plan_only = True
    worktree, error = _open_worktree(context) if isolate else (None, None)
    if error is not None:
        return error
    task_text = prompt
    if worktree is not None:
        from microcode.worktree.notice import build_worktree_notice

        task_text = f"{build_worktree_notice(_control_cwd(context), worktree.path)}\n{prompt}"
    messages = [
        {"role": "system", "content": definition.system_prompt},
        {"role": "user", "content": task_text},
    ]
    return _launch(
        definition=definition,
        messages=messages,
        context=context,
        background=background,
        plan_only=child_plan_only,
        model_name=model_name or definition.model,
        name=name,
        agent_type=definition.agent_type,
        permission_mode=definition.permission_mode,
        max_steps=definition.max_turns,
        worktree=worktree,
    )


def _start_fork(
    *,
    prompt: str,
    description: str,
    context: ToolContext,
    parent_messages: list[dict[str, Any]],
    plan_only: bool,
    model_name: str,
    name: str,
    isolate: bool = False,
) -> ToolResult:
    if plan_only:
        return ToolResult(ok=False, output="plan-only cannot start a Fork sub-agent.")
    if context.model is None:
        return ToolResult(ok=False, output="No model available to run a sub-agent.")
    worktree, error = _open_worktree(context) if isolate else (None, None)
    if error is not None:
        return error
    messages = build_fork_messages(parent_messages, prompt=prompt, description=description)
    if worktree is not None:
        from microcode.worktree.notice import build_worktree_notice

        notice = build_worktree_notice(_control_cwd(context), worktree.path)
        messages = _prepend_notice(messages, notice)
    definition = AgentDef(
        agent_type="fork",
        when_to_use="Forked worker",
        system_prompt="",
        permission_mode="bypassPermissions",
        background=True,
        source="builtin",
    )
    return _launch(
        definition=definition,
        messages=messages,
        context=context,
        background=True,
        plan_only=False,
        model_name=model_name or "inherit",
        name=name,
        agent_type="fork",
        permission_mode="bypassPermissions",
        max_steps=definition.max_turns,
        worktree=worktree,
    )


def _launch(
    *,
    definition: AgentDef,
    messages: list[dict[str, Any]],
    context: ToolContext,
    background: bool,
    plan_only: bool,
    model_name: str,
    name: str,
    agent_type: str,
    permission_mode: str,
    max_steps: int,
    worktree=None,
) -> ToolResult:
    turn = current_turn()
    parent_tools = turn.get("tools") or getattr(context, "registry", None)
    child_tools = build_child_registry(
        parent_tools,
        definition=definition if agent_type != "fork" else None,
        background=background,
        agent_type=agent_type,
    )
    wait_clock = {"paused": 0.0}
    child_permissions = _isolated_permissions(context)
    child_context = _child_context(
        context,
        permissions=child_permissions,
        permission_mode=_effective_permission_mode(context.permission_mode, permission_mode, plan_only),
        approve=_timed_approve(_approve_wrapper(context, permission_mode, plan_only), wait_clock),
        tool_cwd=None if worktree is None else worktree.path,
    )
    model = _select_model(context, model_name, child_tools)
    manager = get_task_manager(_control_cwd(context))
    child_cancel = TurnCancel()
    task = manager.create(
        name=name,
        agent_type=agent_type,
        background=background,
        cancel=child_cancel,
        session_id=str(turn.get("session_id") or ""),
    )
    result_box: dict[str, Any] = {}

    def worker() -> None:
        note = ""
        try:
            summary, usage = run_isolated_agent(
                messages=messages,
                context=child_context,
                tools=child_tools,
                max_steps=max_steps,
                plan_only=plan_only,
                permission_mode=child_context.permission_mode,
                prefix=agent_type,
                model=model,
                cancel=child_cancel,
            )
            task.input_tokens = usage.input_tokens
            task.output_tokens = usage.output_tokens
            parent_usage = turn.get("usage")
            if parent_usage is not None:
                parent_usage.input_tokens += usage.input_tokens
                parent_usage.output_tokens += usage.output_tokens
                parent_usage.calls += usage.calls
            note = _finish_worktree(context, worktree, agent_type=agent_type, name=name)
            if not summary:
                error = _with_note(f"{agent_type} finished without a summary.", note)
                manager.complete(task.id, error=error)
                result_box["error"] = error
                return
            summary = _with_note(summary, note)
            manager.complete(task.id, result=summary)
            result_box["summary"] = summary
        except TurnCancelled:
            note = _finish_worktree(context, worktree, agent_type=agent_type, name=name)
            error = _with_note("Interrupted by user.", note)
            manager.complete(task.id, error=error)
            result_box["error"] = error
        except Exception as error:  # noqa: BLE001
            note = _finish_worktree(context, worktree, agent_type=agent_type, name=name)
            message = _with_note(str(error), note)
            manager.complete(task.id, error=message)
            result_box["error"] = message

    thread = threading.Thread(target=__import__("contextvars").copy_context().run, args=(worker,), daemon=True)
    task.thread = thread
    thread.start()
    if background:
        return ToolResult(ok=True, output=f"Background task started: {task.id}")
    return _wait_foreground(task, thread, result_box, context, manager, wait_clock)


def _timed_approve(approve, wait_clock):
    if approve is None:
        return None

    def wrapped(summary: str):
        started = __import__("time").monotonic()
        wait_clock["started"] = started
        try:
            return approve(summary)
        finally:
            wait_clock["paused"] += __import__("time").monotonic() - started
            wait_clock["started"] = None

    return wrapped


def _wait_foreground(task, thread, result_box, context, manager, wait_clock) -> ToolResult:
    from microcode.tools import registry as registry_mod

    timeout = float(getattr(registry_mod, FOREGROUND_TIMEOUT_ATTR, 120.0))
    started = __import__("time").monotonic()
    parent_cancel = context.cancel
    cancelled = False
    while thread.is_alive():
        if parent_cancel is not None and parent_cancel.is_cancelled():
            cancelled = True
            if task.cancel is not None:
                task.cancel.cancel()
            thread.join(0.02)
            continue
        if manager.background_requested.is_set():
            manager.mark_background(task.id)
            manager.background_requested.clear()
            return ToolResult(ok=True, output=f"Moved to background: {task.id}")
        paused = float(wait_clock.get("paused") or 0.0)
        wait_started = wait_clock.get("started")
        if wait_started is not None:
            paused += __import__("time").monotonic() - float(wait_started)
        elapsed = __import__("time").monotonic() - started - paused
        if elapsed >= timeout:
            manager.mark_background(task.id)
            return ToolResult(ok=True, output=f"Moved to background: {task.id}")
        thread.join(0.02)
    if cancelled:
        raise TurnCancelled()
    if result_box.get("error"):
        return ToolResult(ok=False, output=str(result_box["error"]))
    return ToolResult(ok=True, output=str(result_box.get("summary") or ""))


def _select_model(context: ToolContext, requested: str, tools: ToolRegistry) -> Any:
    parent = context.model
    name = (requested or "inherit").strip()
    if not name or name.lower() == "inherit":
        return parent
    alias = {
        "haiku": "MICROCODE_MODEL_HAIKU",
        "sonnet": "MICROCODE_MODEL_SONNET",
        "opus": "MICROCODE_MODEL_OPUS",
    }.get(name.lower())
    resolved = (os.environ.get(alias) or "").strip() if alias else name
    if not resolved:
        return parent
    try:
        from dataclasses import replace

        from microcode.model.config import load_model_config
        from microcode.model.factory import create_model_adapter

        config = load_model_config()
        if not config.is_configured:
            return parent
        adapter = create_model_adapter(replace(config, model=resolved), tools, stream=False)
        return adapter
    except Exception:
        return parent


def _isolated_permissions(context: ToolContext) -> PermissionStore | None:
    if context.permissions is None:
        return None
    return PermissionStore(_control_cwd(context))


def _effective_permission_mode(session_mode: str, agent_mode: str, plan_only: bool) -> str:
    if plan_only:
        return "read"
    if agent_mode == "default":
        return session_mode
    return session_mode


def _approve_wrapper(context: ToolContext, agent_mode: str, plan_only: bool) -> Callable[..., Any] | None:
    if plan_only:
        return None
    original = context.on_approve
    if agent_mode == "bypassPermissions":
        return lambda _summary: True
    if agent_mode == "acceptEdits":
        def approve(summary: str):
            text = str(summary or "")
            if any(name in text for name in WRITE_TOOLS) or text.startswith("Write "):
                return True
            if original is None:
                return True
            return original(summary)

        return approve
    return original


def _should_isolate(call_isolation: str, definition_isolation: str) -> bool:
    if str(call_isolation or "").strip() == "worktree":
        return True
    return str(definition_isolation or "").strip() == "worktree"


def _open_worktree(context: ToolContext):
    from microcode.worktree.manager import get_manager
    from microcode.worktree.models import WorktreeError
    from microcode.worktree.notice import generate_worktree_name

    control = _control_cwd(context)
    try:
        manager = get_manager(control)
        worktree = manager.create(generate_worktree_name())
        manager.mark_in_use(worktree.name)
        return worktree, None
    except WorktreeError as error:
        return None, ToolResult(
            ok=False,
            output=f"Cannot start isolation=worktree: {error}. Use a Git repository and retry.",
        )


def _finish_worktree(context: ToolContext, worktree, *, agent_type: str, name: str) -> str:
    if worktree is None:
        return ""
    from microcode.worktree.finish import finish_agent_worktree
    from microcode.worktree.manager import get_manager

    return finish_agent_worktree(
        get_manager(_control_cwd(context)),
        worktree,
        agent_type=agent_type,
        name=name,
    )


def _with_note(text: str, note: str) -> str:
    from microcode.worktree.finish import append_worktree_note

    return append_worktree_note(text, note)


def _prepend_notice(messages: list[dict[str, Any]], notice: str) -> list[dict[str, Any]]:
    updated = [dict(item) for item in messages]
    for index in range(len(updated) - 1, -1, -1):
        if updated[index].get("role") == "user":
            content = str(updated[index].get("content") or "")
            updated[index]["content"] = f"{notice}\n{content}"
            return updated
    updated.append({"role": "user", "content": notice})
    return updated


def _control_cwd(context: ToolContext) -> str:
    if hasattr(context, "control_root"):
        return context.control_root()
    return str(getattr(context, "control_cwd", "") or context.cwd)


def _is_isolated_cwd(tool_cwd: str, control_cwd: str) -> bool:
    try:
        return Path(tool_cwd).resolve() != Path(control_cwd).resolve()
    except OSError:
        return str(tool_cwd) != str(control_cwd)


def _child_context(
    context: ToolContext,
    *,
    permissions: PermissionStore | None,
    permission_mode: str,
    approve: Callable[..., Any] | None,
    tool_cwd: str | None = None,
) -> ToolContext:
    control = _control_cwd(context)
    resolved_tool = tool_cwd or context.cwd
    isolated = _is_isolated_cwd(resolved_tool, control)
    return ToolContext(
        cwd=resolved_tool,
        control_cwd=control,
        on_write_preview=context.on_write_preview,
        on_approve=approve,
        on_revise_write=context.on_revise_write,
        checkpoint=None if isolated else context.checkpoint,
        permissions=permissions,
        todos=context.todos,
        jobs=context.jobs,
        on_ask_user=None,
        model=context.model,
        on_tool_start=context.on_tool_start,
        on_tool_result=context.on_tool_result,
        permission_mode=permission_mode,
        tape=context.tape,
        timeout_scope=context.timeout_scope,
        cancel=context.cancel,
        on_tool_output=context.on_tool_output,
    )


def _read_only_registry(tools: ToolRegistry) -> ToolRegistry:
    from microcode.agents.models import READ_ONLY_TOOLS

    registry = ToolRegistry([])
    registry.mcp_catalog = tools.mcp_catalog
    for name, wrapped in tools._tools.items():
        if name in READ_ONLY_TOOLS or name == "load_skill":
            registry._tools[name] = wrapped
    return registry


def _last_assistant(messages: list) -> str:
    for message in reversed(messages):
        if message.get("role") == "assistant" and str(message.get("content", "")).strip():
            return str(message["content"]).strip()
    return ""
