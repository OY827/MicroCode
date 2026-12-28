from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from microcode.agent.cancel import TurnCancel, TurnCancelled
from microcode.agents.filter import build_teammate_registry
from microcode.agents.fork import build_fork_messages
from microcode.agents.loader import get_loader
from microcode.agents.models import AgentDef, PLAN_ONLY_AGENT_TYPES, normalize_agent_type
from microcode.agents.runtime import bind_turn, current_turn
from microcode.teams.mailbox import append_message, consume_unread
from microcode.teams.models import LEAD_ID, TeamError, TeammateInfo, team_dir, validate_team_name
from microcode.teams.transcript import read_transcript, write_transcript
from microcode.tools.registry import ToolContext, ToolRegistry, ToolResult
from microcode.worktree.manager import get_manager as get_worktree_manager
from microcode.worktree.models import WorktreeError
from microcode.worktree.notice import build_worktree_notice

IDLE_WAIT_SECONDS = 0.5
TEAMMATE_APPENDIX = (
    "You are a teammate in an in-process agent team. "
    "Plain text replies are invisible to other teammates; use SendMessage to talk to them. "
    "The user mainly talks to Lead, not to you. "
    "You work in your own Git worktree; use paths relative to that worktree."
)

_HANDLES: dict[str, dict[str, Any]] = {}
_RECIPES: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()


def detect_backend() -> str:
    """In-process is the only backend. Do not probe tmux or iTerm2."""

    return "in-process"


def register_handle(agent_id: str, handle: dict[str, Any]) -> None:
    with _LOCK:
        _HANDLES[agent_id] = handle


def handle_alive(agent_id: str) -> bool:
    with _LOCK:
        handle = _HANDLES.get(agent_id)
    if not handle:
        return False
    thread = handle.get("thread")
    return isinstance(thread, threading.Thread) and thread.is_alive()


def stop_handle(agent_id: str) -> None:
    with _LOCK:
        handle = _HANDLES.pop(agent_id, None)
    if not handle:
        return
    stop = handle.get("stop")
    if callable(stop):
        stop()
    thread = handle.get("thread")
    if isinstance(thread, threading.Thread) and thread.is_alive():
        thread.join(timeout=1.0)


def stop_team_handles(agent_ids: list[str]) -> None:
    for agent_id in list(agent_ids):
        stop_handle(agent_id)
        drop_recipe(agent_id)


def reset_handles() -> None:
    with _LOCK:
        ids = list(_HANDLES)
        _RECIPES.clear()
    stop_team_handles(ids)


def drop_recipe(agent_id: str) -> None:
    with _LOCK:
        _RECIPES.pop(agent_id, None)


def get_recipe(agent_id: str) -> dict[str, Any] | None:
    with _LOCK:
        recipe = _RECIPES.get(agent_id)
        return dict(recipe) if recipe is not None else None


def spawn_teammate(input_data: dict[str, Any], context: ToolContext) -> ToolResult:
    from microcode.agents.executor import _control_cwd, _select_model
    from microcode.teams.manager import get_team_manager

    control = _control_cwd(context)
    manager = get_team_manager(control)
    team = manager.active
    if team is None:
        return ToolResult(ok=False, output="No active team. Create one with TeamCreate first.")
    requested_team = str(input_data.get("team_name") or "").strip()
    if requested_team and requested_team != team.name:
        return ToolResult(
            ok=False,
            output=f"team_name does not match the active team: {team.name}",
        )
    name = str(input_data.get("name") or "").strip()
    name_error = validate_team_name(name)
    if name_error:
        return ToolResult(ok=False, output=f"Invalid teammate name: {name_error}")
    if manager.registry.resolve(name) is not None:
        return ToolResult(ok=False, output=f"teammate name already exists: {name}")
    if context.model is None:
        return ToolResult(ok=False, output="No model available to run a teammate.")

    turn = current_turn()
    plan_only = bool(turn.get("plan_only") or getattr(context, "plan_only", False))
    permission_mode = str(getattr(context, "permission_mode", "") or "")
    raw_type = str(input_data.get("subagent_type") or "").strip()
    agent_type = normalize_agent_type(raw_type)
    definition: AgentDef | None = None
    if agent_type:
        definition = get_loader(control).get(agent_type)
        if definition is None:
            known = ", ".join(get_loader(control).names()) or "(none)"
            return ToolResult(ok=False, output=f"Unknown subagent_type: {agent_type}. Available: {known}")
    writable = agent_type not in PLAN_ONLY_AGENT_TYPES
    if plan_only and writable:
        return ToolResult(ok=False, output="plan-only cannot spawn a writable teammate.")
    if permission_mode == "read" and writable:
        return ToolResult(ok=False, output="read mode cannot spawn a writable teammate.")

    worktree = None
    try:
        worktree = _open_teammate_worktree(control, team.name, name)
    except WorktreeError as error:
        return ToolResult(
            ok=False,
            output=f"Cannot spawn teammate: {error}. Use a Git repository and retry.",
        )

    agent_id = uuid.uuid4().hex[:12]
    member = TeammateInfo(
        name=name,
        agent_id=agent_id,
        agent_type=agent_type or "fork",
        model=str(input_data.get("model") or (definition.model if definition else "inherit") or "inherit"),
        worktree_path=worktree.path,
        worktree_name=worktree.name,
        backend_type=detect_backend(),
        is_active=True,
        plan_mode_required=bool(input_data.get("plan_mode_required")),
        plan_approved=False,
    )
    try:
        manager.register_teammate(member)
    except TeamError as error:
        _discard_worktree(control, worktree.name)
        return ToolResult(ok=False, output=str(error))

    parent_tools = turn.get("tools") or getattr(context, "registry", None)
    child_tools = build_teammate_registry(
        parent_tools,
        definition=definition if agent_type else None,
        agent_type=agent_type or "fork",
        cwd=control,
    )
    prompt = str(input_data.get("prompt") or "").strip()
    description = str(input_data.get("description") or "").strip()
    parent_messages = list(turn.get("messages") or getattr(context, "parent_messages", None) or [])
    messages = _build_teammate_messages(
        definition=definition,
        agent_type=agent_type,
        prompt=prompt,
        description=description,
        parent_messages=parent_messages,
        control=control,
        worktree_path=worktree.path,
    )
    child_plan_only = plan_only or agent_type in PLAN_ONLY_AGENT_TYPES and plan_only
    if plan_only:
        child_plan_only = True
    child_context = _teammate_context(
        context,
        worktree_path=worktree.path,
        permission_mode=_teammate_permission_mode(context, definition, child_plan_only),
        plan_only=child_plan_only,
    )
    model_name = str(input_data.get("model") or "").strip() or (definition.model if definition else "inherit")
    model = _select_model(context, model_name, child_tools)
    max_steps = definition.max_turns if definition is not None else AgentDef(
        agent_type="fork",
        when_to_use="Forked teammate",
        system_prompt="",
    ).max_turns
    recipe = {
        "agent_id": agent_id,
        "name": name,
        "workspace": control,
        "team_name": team.name,
        "messages": messages,
        "tools": child_tools,
        "context": child_context,
        "model": model,
        "max_steps": max_steps,
        "plan_only": child_plan_only,
        "permission_mode": child_context.permission_mode,
        "agent_type": agent_type or "fork",
        "plan_mode_required": member.plan_mode_required,
        "session_id": str(team.session_id or turn.get("session_id") or ""),
    }
    with _LOCK:
        _RECIPES[agent_id] = recipe
    write_transcript(team_dir(control, team.name), agent_id, messages)
    _start_loop(recipe, resume_messages=None)
    payload = {
        "agent_id": agent_id,
        "name": name,
        "team_name": team.name,
        "backend_type": detect_backend(),
        "worktree_path": worktree.path,
        "worktree_name": worktree.name,
    }
    return ToolResult(ok=True, output=json.dumps(payload, ensure_ascii=False))


def ensure_teammate_running(workspace: str, name_or_id: str) -> None:
    from microcode.teams.manager import get_team_manager

    manager = get_team_manager(workspace)
    member = manager.find_member(name_or_id)
    if member is None:
        return
    if handle_alive(member.agent_id):
        return
    recipe = get_recipe(member.agent_id)
    if recipe is None:
        return
    try:
        messages = read_transcript(team_dir(workspace, manager.active.name), member.agent_id)
    except TeamError:
        raise
    except Exception as error:  # noqa: BLE001
        raise TeamError(f"cannot restore teammate {member.name}: {error}") from error
    recipe = dict(recipe)
    recipe["messages"] = messages
    with _LOCK:
        _RECIPES[member.agent_id] = recipe
    manager.update_member(member.agent_id, is_active=True)
    _start_loop(recipe, resume_messages=messages)


def _start_loop(recipe: dict[str, Any], *, resume_messages: list[dict[str, Any]] | None) -> None:
    agent_id = str(recipe["agent_id"])
    stop_event = threading.Event()
    cancel = TurnCancel()

    def stop() -> None:
        stop_event.set()
        cancel.cancel()

    def worker() -> None:
        bind_turn(
            nested=True,
            teammate_id=agent_id,
            teammate_name=recipe["name"],
            plan_mode_required=bool(recipe.get("plan_mode_required")),
            tools=recipe["tools"],
            plan_only=bool(recipe.get("plan_only")),
            agent_type=recipe.get("agent_type"),
        )
        messages = list(resume_messages if resume_messages is not None else recipe["messages"])
        first_round = resume_messages is None
        try:
            while not stop_event.is_set():
                unread = _consume_teammate_mail(recipe)
                _apply_control_messages(recipe, unread)
                if recipe.get("shutdown"):
                    break
                if unread:
                    for item in unread:
                        if _is_shutdown(item):
                            continue
                        messages.append({"role": "user", "content": _format_teammate_mail(item)})
                if first_round or unread:
                    messages = _run_one_round(recipe, messages, cancel)
                    write_transcript(
                        team_dir(recipe["workspace"], recipe["team_name"]),
                        agent_id,
                        messages,
                    )
                    first_round = False
                    _mark_round_complete(recipe, messages)
                stop_event.wait(IDLE_WAIT_SECONDS)
        except TurnCancelled:
            pass
        except Exception as error:
            _mark_failed_and_notify(recipe, str(error) or type(error).__name__)
        finally:
            from microcode.teams.manager import get_team_manager

            manager = get_team_manager(recipe["workspace"])
            if recipe.get("shutdown"):
                manager.remove_member(agent_id)
                drop_recipe(agent_id)
            elif manager.find_member(agent_id) is not None:
                manager.update_member(agent_id, is_active=False)
            with _LOCK:
                current = _HANDLES.get(agent_id)
                if current is not None and current.get("thread") is threading.current_thread():
                    _HANDLES.pop(agent_id, None)

    thread = threading.Thread(
        target=__import__("contextvars").copy_context().run,
        args=(worker,),
        daemon=True,
    )
    register_handle(agent_id, {"thread": thread, "stop": stop, "cancel": cancel})
    thread.start()


def _consume_teammate_mail(recipe: dict[str, Any]) -> list[dict[str, Any]]:
    team_path = team_dir(recipe["workspace"], recipe["team_name"])
    try:
        return consume_unread(team_path, recipe["agent_id"])
    except TeamError:
        return []


def _apply_control_messages(recipe: dict[str, Any], unread: list[dict[str, Any]]) -> None:
    from microcode.teams.manager import get_team_manager

    manager = get_team_manager(recipe["workspace"])
    for item in unread:
        kind = str(item.get("type") or "")
        if kind == "plan_approval_response" and _approval_granted(item.get("message")):
            manager.update_member(recipe["agent_id"], plan_approved=True)
            recipe["plan_approved"] = True
        if _is_shutdown(item):
            recipe["shutdown"] = True


def _round_failure(messages: list[dict[str, Any]]) -> str:
    for item in reversed(messages):
        if item.get("role") != "assistant":
            continue
        text = str(item.get("content") or "").strip()
        if text.startswith("Model API error"):
            return text
        return ""
    return ""


def _mark_round_complete(recipe: dict[str, Any], messages: list[dict[str, Any]]) -> None:
    failure = _round_failure(messages)
    if failure:
        _mark_failed_and_notify(recipe, failure)
        return
    _mark_idle_and_notify(recipe)


def _mark_idle_and_notify(recipe: dict[str, Any]) -> None:
    _notify_lead(
        recipe,
        message=f"{recipe['name']} is idle",
        summary=f"{recipe['name']} idle",
        kind="idle",
    )


def _mark_failed_and_notify(recipe: dict[str, Any], detail: str) -> None:
    _notify_lead(
        recipe,
        message=f"{recipe['name']} failed: {detail}",
        summary=f"{recipe['name']} failed",
        kind="failed",
    )


def _notify_lead(recipe: dict[str, Any], *, message: str, summary: str, kind: str) -> None:
    from microcode.teams.manager import get_team_manager

    manager = get_team_manager(recipe["workspace"])
    manager.update_member(recipe["agent_id"], is_active=False)
    append_message(
        team_dir(recipe["workspace"], recipe["team_name"]),
        LEAD_ID,
        {
            "from_id": recipe["agent_id"],
            "from_name": recipe["name"],
            "to": LEAD_ID,
            "message": message,
            "summary": summary,
            "type": kind,
            "kind": kind,
            "read": False,
            "created_at": time.time(),
        },
    )


def _run_one_round(recipe: dict[str, Any], messages: list[dict[str, Any]], cancel: TurnCancel) -> list[dict[str, Any]]:
    from microcode.agent.graph import run_graph_turn
    from microcode.teams.manager import get_team_manager

    manager = get_team_manager(recipe["workspace"])
    member = manager.find_member(recipe["agent_id"])
    plan_approved = bool(member.plan_approved) if member is not None else bool(recipe.get("plan_approved"))
    manager.update_member(recipe["agent_id"], is_active=True)
    bind_turn(
        nested=True,
        teammate_id=recipe["agent_id"],
        teammate_name=recipe["name"],
        plan_mode_required=bool(recipe.get("plan_mode_required")),
        plan_approved=plan_approved,
        tools=recipe["tools"],
        messages=messages,
        plan_only=bool(recipe.get("plan_only")),
        agent_type=recipe.get("agent_type"),
    )
    context: ToolContext = recipe["context"]
    context.cancel = cancel
    updated = run_graph_turn(
        model=recipe["model"],
        tools=recipe["tools"],
        messages=messages,
        cwd=recipe["workspace"],
        tool_cwd=context.cwd,
        max_steps=int(recipe.get("max_steps") or 20),
        on_tool_start=context.on_tool_start,
        on_tool_result=context.on_tool_result,
        on_write_preview=None if recipe.get("plan_only") else context.on_write_preview,
        on_approve=None if recipe.get("plan_only") else context.on_approve,
        on_revise_write=None if recipe.get("plan_only") else context.on_revise_write,
        checkpoint=None,
        permissions=None if recipe.get("plan_only") else context.permissions,
        todos=None if recipe.get("plan_only") else context.todos,
        jobs=None if recipe.get("plan_only") else context.jobs,
        permission_mode="read" if recipe.get("plan_only") else context.permission_mode,
        plan_only=bool(recipe.get("plan_only")),
        cancel=cancel,
        nested=True,
    )
    return list(updated)


def _build_teammate_messages(
    *,
    definition: AgentDef | None,
    agent_type: str,
    prompt: str,
    description: str,
    parent_messages: list[dict[str, Any]],
    control: str,
    worktree_path: str,
) -> list[dict[str, Any]]:
    notice = build_worktree_notice(control, worktree_path)
    appendix = TEAMMATE_APPENDIX
    if definition is not None:
        system = f"{definition.system_prompt.rstrip()}\n\n{appendix}"
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": f"{notice}\n{prompt}"},
        ]
    messages = build_fork_messages(parent_messages, prompt=prompt, description=description)
    if messages and messages[0].get("role") == "system":
        messages[0] = {
            "role": "system",
            "content": f"{str(messages[0].get('content') or '').rstrip()}\n\n{appendix}".strip(),
        }
    else:
        messages.insert(0, {"role": "system", "content": appendix})
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].get("role") == "user":
            content = str(messages[index].get("content") or "")
            messages[index]["content"] = f"{notice}\n{content}"
            return messages
    messages.append({"role": "user", "content": notice})
    return messages


def _open_teammate_worktree(control: str, team_name: str, member_name: str):
    slug = f"team-{team_name}/{member_name}"
    manager = get_worktree_manager(control)
    worktree = manager.create(slug)
    manager.mark_in_use(worktree.name)
    return worktree


def _discard_worktree(control: str, slug: str) -> None:
    try:
        get_worktree_manager(control).remove(slug, discard_changes=True)
    except WorktreeError:
        return


def _teammate_context(
    context: ToolContext,
    *,
    worktree_path: str,
    permission_mode: str,
    plan_only: bool,
) -> ToolContext:
    from microcode.agents.executor import _approve_wrapper, _child_context, _isolated_permissions

    return _child_context(
        context,
        permissions=_isolated_permissions(context),
        permission_mode=permission_mode,
        approve=_approve_wrapper(context, permission_mode, plan_only),
        tool_cwd=worktree_path,
    )


def _teammate_permission_mode(context: ToolContext, definition: AgentDef | None, plan_only: bool) -> str:
    from microcode.agents.executor import _effective_permission_mode

    agent_mode = definition.permission_mode if definition is not None else "default"
    return _effective_permission_mode(context.permission_mode, agent_mode, plan_only)


def _is_shutdown(item: dict[str, Any]) -> bool:
    kind = str(item.get("type") or "")
    if kind == "shutdown_request":
        return True
    message = item.get("message")
    return isinstance(message, dict) and str(message.get("type") or "") == "shutdown_request"


def _approval_granted(message: Any) -> bool:
    payload = message
    if isinstance(message, str):
        try:
            payload = json.loads(message)
        except json.JSONDecodeError:
            return message.strip().lower() in {"approve", "approved", "true", "yes"}
    if isinstance(payload, dict):
        if payload.get("approved") is False or payload.get("approve") is False:
            return False
        if payload.get("approved") is True or payload.get("approve") is True:
            return True
        decision = str(payload.get("decision") or payload.get("status") or "").strip().lower()
        return decision in {"approve", "approved", "allow", "yes"}
    return False


def _format_teammate_mail(item: dict[str, Any]) -> str:
    sender = str(item.get("from_name") or item.get("from_id") or "unknown")
    return (
        "<team-mail>\n"
        f"from: {sender}\n"
        f"kind: {item.get('kind') or 'message'}\n"
        f"type: {item.get('type') or 'text'}\n"
        f"summary: {item.get('summary') or ''}\n"
        f"message: {item.get('message')}\n"
        "</team-mail>"
    )
