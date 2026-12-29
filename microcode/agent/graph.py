from __future__ import annotations

import asyncio
import threading
import time
from typing import Annotated, Any, Callable, TypedDict

from langchain_core.messages import RemoveMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import REMOVE_ALL_MESSAGES, add_messages
from langgraph.types import Send
from langgraph.utils.runnable import RunnableCallable

from microcode.agent.cancel import TurnCancel, TurnCancelled, run_cancellable
from microcode.agent.date_context import with_current_date
from microcode.agent.events import emit_event, thinking_text
from microcode.agent.loop import INTERRUPTED_MESSAGE, _interrupt_calls, _interrupt_turn
from microcode.agent.compact import (
    CompactBreaker,
    CompactReport,
    ContentReplacementState,
    RecoveryState,
    compact_limit,
    compact_turn_messages,
    is_context_overflow_error,
)
from microcode.model.factory import model_label
from microcode.model.usage import usage_event_payload
from microcode.model.messages import (
    assistant_transcript,
    calls_carrying_thinking,
    chat_messages_from_langchain,
    to_langchain_messages,
    tool_call_transcript,
)
from microcode.hooks.invoke import invoke_tool
from microcode.hooks.runtime import (
    fire,
    get_runtime,
    messages_with_hook_prompts,
    pop_runtime,
    push_runtime,
)
from microcode.tools.registry import ToolContext, ToolRegistry, ToolResult
from microcode.agent.loop_guard import (
    LOOP_DETECTED_REASON,
    LoopGuardOutcome,
    guard_from_dict,
    initial_guard_state,
    observe_tool_result,
)
from microcode.agent.scheduling import call_is_concurrency_safe, plan_tool_batches
from microcode.agent.tape import TurnTape, elapsed_ms
from microcode.types import AgentEvent, ChatMessage, ModelAdapter, ToolCall


def _merge_outputs(left: list | None, right: list | None) -> list:
    """Collect one result per parallel branch. None clears the list after join."""

    if right is None:
        return []
    return [*(left or []), *right]


class TurnState(TypedDict):
    messages: Annotated[list, add_messages]
    step: int
    pending: list
    route: str
    outputs: Annotated[list, _merge_outputs]
    batches: list
    loop_guard: dict


def run_graph_turn(
    *,
    model: ModelAdapter,
    tools: ToolRegistry,
    messages: list[ChatMessage],
    cwd: str,
    max_steps: int = 20,
    on_tool_start: Callable[[str, dict], None] | None = None,
    on_tool_result: Callable[[str, str, bool], None] | None = None,
    on_assistant_message: Callable[[str], None] | None = None,
    on_text_delta: Callable[[str], None] | None = None,
    on_write_preview: Callable[[str, str], None] | None = None,
    on_approve: Callable[[str], Any] | None = None,
    on_revise_write: Callable[[str, str, str], Any] | None = None,
    on_ask_user: Callable[[str], str] | None = None,
    checkpoint: Any = None,
    compact_max_chars: int | None = None,
    on_compact: Callable[[CompactReport], None] | None = None,
    permissions: Any = None,
    todos: Any = None,
    jobs: Any = None,
    usage: Any = None,
    permission_mode: str = "ask",
    tape: TurnTape | None = None,
    thread_id: str | None = None,
    timeout_scope: Any = None,
    on_event: Callable[[AgentEvent], None] | None = None,
    plan_only: bool = False,
    cancel: TurnCancel | None = None,
    replacement_state: ContentReplacementState | None = None,
    recovery_state: RecoveryState | None = None,
    compact_breaker: CompactBreaker | None = None,
    nested: bool = False,
    tool_cwd: str | None = None,
    on_message_append: Callable[[list[ChatMessage]], None] | None = None,
    on_message_replace: Callable[[list[ChatMessage]], None] | None = None,
) -> list[ChatMessage]:
    """One user turn on a LangGraph. Nodes return only new messages.

    thread_id stores the graph in .microcode/graph.sqlite so the next turn of
    this session continues from the saved messages.
    """

    return _run_coro_sync(
        arun_graph_turn(
            model=model,
            tools=tools,
            messages=messages,
            cwd=cwd,
            tool_cwd=tool_cwd,
            max_steps=max_steps,
            on_tool_start=on_tool_start,
            on_tool_result=on_tool_result,
            on_assistant_message=on_assistant_message,
            on_text_delta=on_text_delta,
            on_write_preview=on_write_preview,
            on_approve=on_approve,
            on_revise_write=on_revise_write,
            on_ask_user=on_ask_user,
            checkpoint=checkpoint,
            compact_max_chars=compact_max_chars,
            on_compact=on_compact,
            permissions=permissions,
            todos=todos,
            jobs=jobs,
            usage=usage,
            permission_mode=permission_mode,
            tape=tape,
            thread_id=thread_id,
            timeout_scope=timeout_scope,
            on_event=on_event,
            plan_only=plan_only,
            cancel=cancel,
            replacement_state=replacement_state,
            recovery_state=recovery_state,
            compact_breaker=compact_breaker,
            nested=nested,
            on_message_append=on_message_append,
            on_message_replace=on_message_replace,
        )
    )


async def arun_graph_turn(
    *,
    model: ModelAdapter,
    tools: ToolRegistry,
    messages: list[ChatMessage],
    cwd: str,
    max_steps: int = 20,
    on_tool_start: Callable[[str, dict], None] | None = None,
    on_tool_result: Callable[[str, str, bool], None] | None = None,
    on_assistant_message: Callable[[str], None] | None = None,
    on_text_delta: Callable[[str], None] | None = None,
    on_write_preview: Callable[[str, str], None] | None = None,
    on_approve: Callable[[str], Any] | None = None,
    on_revise_write: Callable[[str, str, str], Any] | None = None,
    on_ask_user: Callable[[str], str] | None = None,
    checkpoint: Any = None,
    compact_max_chars: int | None = None,
    on_compact: Callable[[CompactReport], None] | None = None,
    permissions: Any = None,
    todos: Any = None,
    jobs: Any = None,
    usage: Any = None,
    permission_mode: str = "ask",
    tape: TurnTape | None = None,
    thread_id: str | None = None,
    timeout_scope: Any = None,
    on_event: Callable[[AgentEvent], None] | None = None,
    plan_only: bool = False,
    cancel: TurnCancel | None = None,
    replacement_state: ContentReplacementState | None = None,
    recovery_state: RecoveryState | None = None,
    compact_breaker: CompactBreaker | None = None,
    nested: bool = False,
    tool_cwd: str | None = None,
    on_message_append: Callable[[list[ChatMessage]], None] | None = None,
    on_message_replace: Callable[[list[ChatMessage]], None] | None = None,
) -> list[ChatMessage]:
    """Async default-graph turn. CLI / TUI keep calling the sync wrapper."""

    kwargs = dict(
        model=model,
        tools=tools,
        cwd=cwd,
        tool_cwd=tool_cwd,
        max_steps=max_steps,
        on_tool_start=on_tool_start,
        on_tool_result=on_tool_result,
        on_assistant_message=on_assistant_message,
        on_text_delta=on_text_delta,
        on_write_preview=on_write_preview,
        on_approve=on_approve,
        on_revise_write=on_revise_write,
        on_ask_user=on_ask_user,
        checkpoint=checkpoint,
        compact_max_chars=compact_max_chars,
        on_compact=on_compact,
        permissions=permissions,
        todos=todos,
        jobs=jobs,
        usage=usage,
        permission_mode=permission_mode,
        tape=tape,
        timeout_scope=timeout_scope,
        on_event=on_event,
        plan_only=plan_only,
        cancel=cancel,
        replacement_state=replacement_state,
        recovery_state=recovery_state,
        compact_breaker=compact_breaker,
        on_message_append=on_message_append,
        on_message_replace=on_message_replace,
    )
    user_text = _last_user_text(messages)
    if user_text:
        emit_event(on_event, {"type": "user_message", "text": user_text})
    runtime = get_runtime(cwd)
    runtime.model = model
    runtime.tools = tools
    runtime.permissions = permissions
    runtime.permission_mode = permission_mode
    runtime.plan_only = plan_only
    runtime.tape = tape
    runtime.on_event = on_event
    runtime.on_approve = on_approve
    runtime.on_revise_write = on_revise_write
    runtime.on_ask_user = on_ask_user
    runtime.on_write_preview = on_write_preview
    push_runtime(runtime)
    fire("turn_start", cwd=cwd, runtime=runtime)
    from microcode.agents.runtime import bind_turn, clear_turn
    from microcode.agents.tasks import inject_pending_notifications

    bind_turn(
        tools=tools,
        messages=messages,
        plan_only=plan_only,
        usage=usage,
        nested=nested,
    )
    messages[:] = inject_pending_notifications(cwd, list(messages))
    try:
        # A model turn can split into many ordered batches, each taking one or two
        # graph steps. Keep the cap generous while max_steps still bounds model calls.
        limit = max(max_steps * 128 + 128, 512)
        if thread_id:
            from microcode.session.graph_store import open_graph_saver

            with open_graph_saver(cwd) as saver:
                app = compile_turn_graph(**kwargs, checkpointer=saver)
                config = {"configurable": {"thread_id": thread_id}, "recursion_limit": limit}
                final = await _finish_paused_turn(app, config, messages)
                if final is None:
                    final = await app.ainvoke(await _aresume_input(app, config, messages), config=config)
                return chat_messages_from_langchain(list(final["messages"]))

        app = compile_turn_graph(**kwargs)
        final = await app.ainvoke(
            {
                "messages": to_langchain_messages(messages),
                "step": 0,
                "pending": [],
                "route": "model",
                "outputs": None,
                "batches": [],
                "loop_guard": initial_guard_state().to_dict(),
            },
            config={"recursion_limit": limit},
        )
        return chat_messages_from_langchain(list(final["messages"]))
    finally:
        fire("turn_end", cwd=cwd, runtime=runtime)
        pop_runtime()
        if not nested:
            clear_turn()


async def _finish_paused_turn(app: Any, config: dict, messages: list[ChatMessage]) -> dict | None:
    """Continue a checkpoint that still has a node to run.

    A finished turn has an empty next tuple. Passing new input there resets
    step, pending, and route. A paused turn must be resumed with no input so
    those values stay as the last node left them.
    """

    snapshot = await app.aget_state(config)
    if not tuple(snapshot.next or ()):
        return None
    existing = list((snapshot.values or {}).get("messages") or [])
    stored = chat_messages_from_langchain(existing) if existing else []
    followup = _followup_after_pause(stored, messages)
    final = await app.ainvoke(None, config)
    if followup is None:
        return final
    resumed = chat_messages_from_langchain(list(final["messages"]))
    return await app.ainvoke(
        await _aresume_input(app, config, _apply_followup(resumed, followup)),
        config=config,
    )


def _followup_after_pause(stored: list[ChatMessage], incoming: list[ChatMessage]) -> dict | None:
    """Rows to run after the paused turn, and a system line to put in front.

    The REPL rewrites the leading system message on every user line. That row
    no longer matches the checkpoint, but the rest of the paused transcript does.
    """

    if not stored:
        return None
    stored_body, incoming_body, system = _system_delta(stored, incoming)
    if incoming_body[: len(stored_body)] != stored_body:
        return None
    extra = list(incoming_body[len(stored_body) :])
    if not extra:
        return None
    return {"extra": extra, "system": system}


def _system_delta(
    stored: list[ChatMessage], incoming: list[ChatMessage]
) -> tuple[list[ChatMessage], list[ChatMessage], ChatMessage | None]:
    stored_has = bool(stored) and stored[0].get("role") == "system"
    incoming_has = bool(incoming) and incoming[0].get("role") == "system"
    stored_body = stored[1:] if stored_has else list(stored)
    incoming_body = incoming[1:] if incoming_has else list(incoming)
    system = incoming[0] if incoming_has and (not stored_has or incoming[0] != stored[0]) else None
    return stored_body, incoming_body, system


def _apply_followup(resumed: list[ChatMessage], followup: dict) -> list[ChatMessage]:
    extra = list(followup["extra"])
    system = followup["system"]
    if system is None:
        return [*resumed, *extra]
    body = resumed[1:] if resumed and resumed[0].get("role") == "system" else list(resumed)
    return [system, *body, *extra]


def _resume_input(app: Any, config: dict, messages: list[ChatMessage]) -> dict:
    """Append only the new rows when this thread already has a saved transcript."""

    stored: list[ChatMessage] = []
    snapshot = app.get_state(config)
    existing = list((snapshot.values or {}).get("messages") or [])
    if existing:
        stored = chat_messages_from_langchain(existing)
    return _resume_payload(stored, messages)


async def _aresume_input(app: Any, config: dict, messages: list[ChatMessage]) -> dict:
    stored: list[ChatMessage] = []
    snapshot = await app.aget_state(config)
    existing = list((snapshot.values or {}).get("messages") or [])
    if existing:
        stored = chat_messages_from_langchain(existing)
    return _resume_payload(stored, messages)


def _resume_payload(stored: list[ChatMessage], messages: list[ChatMessage]) -> dict:
    if not stored:
        incoming = to_langchain_messages(messages)
    elif messages[: len(stored)] == stored:
        incoming = to_langchain_messages(messages[len(stored) :])
    elif len(messages) > len(stored):
        incoming = [RemoveMessage(id=REMOVE_ALL_MESSAGES), *to_langchain_messages(messages)]
    else:
        incoming = to_langchain_messages(messages)
    return {
        "messages": incoming,
        "step": 0,
        "pending": [],
        "route": "model",
        "outputs": None,
        "batches": [],
        "loop_guard": initial_guard_state().to_dict(),
    }


def compile_turn_graph(
    *,
    model: ModelAdapter,
    tools: ToolRegistry,
    cwd: str,
    max_steps: int = 20,
    on_tool_start: Callable[[str, dict], None] | None = None,
    on_tool_result: Callable[[str, str, bool], None] | None = None,
    on_assistant_message: Callable[[str], None] | None = None,
    on_text_delta: Callable[[str], None] | None = None,
    on_write_preview: Callable[[str, str], None] | None = None,
    on_approve: Callable[[str], Any] | None = None,
    on_revise_write: Callable[[str, str, str], Any] | None = None,
    on_ask_user: Callable[[str], str] | None = None,
    checkpoint: Any = None,
    compact_max_chars: int | None = None,
    on_compact: Callable[[CompactReport], None] | None = None,
    permissions: Any = None,
    todos: Any = None,
    jobs: Any = None,
    usage: Any = None,
    permission_mode: str = "ask",
    tape: TurnTape | None = None,
    timeout_scope: Any = None,
    checkpointer: Any = None,
    on_event: Callable[[AgentEvent], None] | None = None,
    plan_only: bool = False,
    cancel: TurnCancel | None = None,
    replacement_state: ContentReplacementState | None = None,
    recovery_state: RecoveryState | None = None,
    compact_breaker: CompactBreaker | None = None,
    tool_cwd: str | None = None,
    on_message_append: Callable[[list[ChatMessage]], None] | None = None,
    on_message_replace: Callable[[list[ChatMessage]], None] | None = None,
):
    """Compile the model/tool graph. Sub-agents invoke their own copy."""

    max_chars = compact_limit() if compact_max_chars is None else compact_max_chars
    box = {"streamed": False, "thinking_streamed": False, "stopped": False}
    turn_totals = {"input_tokens": 0, "output_tokens": 0, "calls": 0}
    from microcode.context.manager import resolve_compact_runtime

    turn_replacement, turn_recovery, turn_breaker = resolve_compact_runtime(
        usage,
        replacement_state=replacement_state,
        recovery_state=recovery_state,
        breaker=compact_breaker,
    )

    def emit(event: AgentEvent) -> None:
        emit_event(on_event, event)

    def emit_stop(reason: str, detail: str = "") -> None:
        if box["stopped"]:
            return
        box["stopped"] = True
        payload: AgentEvent = {"type": "stop", "reason": reason}
        if detail:
            payload["detail"] = detail
        emit(payload)

    def persist_append(delta: list[ChatMessage]) -> None:
        if on_message_append and delta:
            try:
                on_message_append(list(delta))
            except Exception:  # noqa: BLE001 - storage failures must not break a turn
                pass

    def persist_replace(full: list[ChatMessage]) -> None:
        if on_message_replace:
            try:
                on_message_replace(list(full))
            except Exception:  # noqa: BLE001
                pass

    def message_update(
        delta: list[ChatMessage],
        *,
        full: list[ChatMessage] | None = None,
        step: int,
        route: str,
        pending: list | None = None,
        batches: list | None = None,
        loop_guard: dict | None = None,
    ) -> dict[str, Any]:
        if full is not None:
            persist_replace(full)
        else:
            persist_append(delta)
        return _message_update(
            delta,
            full=full,
            step=step,
            route=route,
            pending=pending,
            batches=batches,
            loop_guard=loop_guard,
        )

    def loop_abort_message(outcome: LoopGuardOutcome) -> ChatMessage:
        """Close the turn after the third abnormal tool result was recorded."""

        if tape is not None:
            tape.record_stop(LOOP_DETECTED_REASON, detail=outcome.detail)
        emit_stop(LOOP_DETECTED_REASON, detail=outcome.detail)
        if on_assistant_message:
            on_assistant_message(outcome.message)
        emit({"type": "final", "text": outcome.message})
        return {"role": "assistant", "content": outcome.message}

    resolved_tool_cwd = tool_cwd or cwd

    def context() -> ToolContext:
        return ToolContext(
            cwd=resolved_tool_cwd,
            control_cwd=cwd,
            on_write_preview=on_write_preview,
            on_approve=on_approve,
            on_revise_write=on_revise_write,
            on_ask_user=on_ask_user,
            checkpoint=checkpoint,
            permissions=permissions,
            todos=todos,
            jobs=jobs,
            permission_mode=permission_mode,
            model=model,
            on_tool_start=on_tool_start,
            on_tool_result=on_tool_result,
            tape=tape,
            timeout_scope=timeout_scope,
            cancel=cancel,
        )

    def tool_context(call: ToolCall) -> ToolContext:
        ctx = context()

        def _on_output(chunk: str) -> None:
            if chunk:
                emit({"type": "tool_output", "name": call["toolName"], "text": chunk})

        ctx.on_tool_output = _on_output
        return ctx

    async def model_node(state: TurnState) -> dict[str, Any]:
        current = chat_messages_from_langchain(list(state["messages"]))
        from microcode.agents.runtime import bind_turn

        bind_turn(tools=tools, messages=current, plan_only=plan_only, usage=usage)
        step = int(state["step"])
        if step >= max_steps:
            fallback = "Reached the maximum tool step limit for this turn."
            if tape is not None:
                tape.record_stop("max_steps")
            if on_assistant_message:
                on_assistant_message(fallback)
            emit({"type": "final", "text": fallback})
            emit_stop("max_steps")
            fallback_delta = [{"role": "assistant", "content": fallback}]
            persist_append(fallback_delta)
            return {
                "messages": to_langchain_messages(fallback_delta),
                "step": step,
                "pending": [],
                "route": "end",
                "batches": [],
            }

        if cancel is not None and cancel.is_cancelled():
            start = len(current)
            updated = _interrupt_turn(
                current,
                on_assistant_message=on_assistant_message,
                on_text_delta=on_text_delta,
                streamed=False,
                tape=tape,
            )
            emit_stop("cancelled")
            return message_update(
                updated[start:],
                step=step + 1,
                route="end",
                pending=[],
                batches=[],
            )
        compacted, report = compact_turn_messages(
            current,
            max_chars=max_chars,
            cwd=cwd,
            model=model,
            usage=usage,
            tools=tools,
            replacement_state=turn_replacement,
            recovery_state=turn_recovery,
            breaker=turn_breaker,
        )
        if report.compacted and on_compact:
            on_compact(report)
        if report.compacted and tape is not None:
            tape.record_compact(report.summary())
        if report.compacted:
            fire("compact", cwd=cwd, message=report.summary())
        from microcode.agents.runtime import bind_turn
        from microcode.agents.tasks import inject_pending_notifications

        compacted = inject_pending_notifications(cwd, compacted)
        bind_turn(tools=tools, messages=compacted, plan_only=plan_only, usage=usage)
        replaced = compacted != current

        box["streamed"] = False
        box["thinking_streamed"] = False

        def emit_delta(chunk: str) -> None:
            if not chunk:
                return
            box["streamed"] = True
            emit({"type": "text", "text": chunk})
            if on_text_delta:
                on_text_delta(chunk)

        def emit_thinking_delta(chunk: str) -> None:
            if not chunk:
                return
            box["thinking_streamed"] = True
            emit({"type": "thinking", "text": chunk})

        started = time.perf_counter()
        next_step = None
        overflow_retried = False
        while next_step is None:
            try:
                wants_text = on_text_delta is not None or on_event is not None
                wants_thinking = on_event is not None
                fire("pre_send", cwd=cwd)
                send_messages = messages_with_hook_prompts(compacted, cwd)
                send_messages = with_current_date(send_messages)
                next_step = await _ainvoke_model(
                    model,
                    send_messages,
                    on_text_delta=emit_delta if wants_text else None,
                    on_thinking_delta=emit_thinking_delta if wants_thinking else None,
                    cancel=cancel,
                )
                fire("post_receive", cwd=cwd, message=getattr(next_step, "content", "") or "")
                if tape is not None:
                    tape.record_model(
                        model=model_label(model),
                        step=next_step,
                        roles=[str(item.get("role", "")) for item in compacted],
                        duration_ms=elapsed_ms(started),
                    )
                if usage is not None:
                    usage.record(
                        model=model_label(model),
                        usage=getattr(next_step, "usage", None),
                        messages=compacted,
                        step=next_step,
                    )
                emit(
                    usage_event_payload(
                        model=model_label(model),
                        usage=getattr(next_step, "usage", None),
                        messages=compacted,
                        step=next_step,
                        ledger=usage,
                        turn_totals=turn_totals,
                    )
                )
            except (KeyboardInterrupt, TurnCancelled):
                start = len(compacted)
                updated = _interrupt_turn(
                    compacted,
                    on_assistant_message=on_assistant_message,
                    on_text_delta=on_text_delta,
                    streamed=box["streamed"],
                    tape=tape,
                )
                emit_stop("cancelled")
                return message_update(updated[start:], full=updated if replaced else None, step=step + 1, route="end")
            except Exception as error:  # noqa: BLE001
                if not overflow_retried and is_context_overflow_error(error):
                    compacted, report = compact_turn_messages(
                        compacted,
                        force=True,
                        cwd=cwd,
                        model=model,
                        usage=usage,
                        tools=tools,
                        replacement_state=turn_replacement,
                        recovery_state=turn_recovery,
                        breaker=turn_breaker,
                    )
                    overflow_retried = True
                    replaced = True
                    if (report.compacted or report.notice) and on_compact:
                        on_compact(report)
                    if report.compacted and tape is not None:
                        tape.record_compact(report.summary())
                    if report.compacted:
                        fire("compact", cwd=cwd, message=report.summary())
                    box["streamed"] = False
                    box["thinking_streamed"] = False
                    started = time.perf_counter()
                    continue
                fire("error", cwd=cwd, error=str(error))
                fallback = f"Model API error ({type(error).__name__}): {error}"
                if tape is not None:
                    tape.record_stop("api_error", detail=type(error).__name__, duration_ms=elapsed_ms(started))
                if on_assistant_message:
                    on_assistant_message(fallback)
                emit({"type": "error", "text": fallback, "detail": type(error).__name__})
                emit_stop("error", detail=type(error).__name__)
                delta = [{"role": "assistant", "content": fallback}]
                full = [*compacted, *delta] if replaced else None
                return message_update(
                    delta,
                    full=full,
                    step=step + 1,
                    route="end",
                    pending=[],
                    batches=[],
                )

        shown_thinking = thinking_text(next_step.thinking)
        if shown_thinking and not box["thinking_streamed"]:
            emit({"type": "thinking", "text": shown_thinking})

        if box["streamed"] and on_text_delta:
            on_text_delta("\n")

        if next_step.type != "tool_calls" or not next_step.calls:
            if not box["streamed"] and on_assistant_message:
                on_assistant_message(next_step.content)
            if next_step.content and not box["streamed"]:
                emit({"type": "text", "text": next_step.content})
            emit({"type": "final", "text": next_step.content})
            emit_stop(next_step.stop_reason or "no_tool_calls")
            delta = [assistant_transcript(next_step.content, next_step.thinking)]
            full = [*compacted, *delta] if replaced else None
            return message_update(
                delta,
                full=full,
                step=step + 1,
                route="end",
                pending=[],
                batches=[],
            )

        calls = calls_carrying_thinking(next_step.calls, next_step.thinking)
        if cancel is not None and cancel.is_cancelled():
            updated = _interrupt_calls(
                calls,
                on_assistant_message=on_assistant_message,
                on_tool_result=on_tool_result,
                tape=tape,
            )
            emit_stop("cancelled")
            return message_update(updated, step=step + 1, route="end", pending=[], batches=[])
        planned = plan_tool_batches(calls, lambda call: call_is_concurrency_safe(tools, call))
        pending = planned[0] if planned else []
        batches = planned[1:]
        if replaced:
            persist_replace(compacted)
            return {
                "messages": _replace_messages(compacted),
                "step": step + 1,
                "pending": pending,
                "route": "tools",
                "outputs": None,
                "batches": batches,
            }
        return {
            "step": step + 1,
            "pending": pending,
            "route": "tools",
            "outputs": None,
            "batches": batches,
        }

    async def tool_node(state: TurnState) -> dict[str, Any]:
        """Run one serial batch call, then advance the ordered batch queue.

        Each unsafe call is its own single-call batch, so a checkpoint can sit
        between calls and batches. Resuming a stopped batch continues at the
        call that has not returned yet.
        """

        pending = list(state.get("pending") or [])
        if not pending:
            return message_update(
                [],
                step=state["step"],
                route="model",
                pending=[],
                batches=[],
            )
        call = pending[0]
        rest = pending[1:]
        started = time.perf_counter()
        if cancel is not None and cancel.is_cancelled():
            updated = _interrupt_calls(
                _remaining_calls(state, call, rest),
                on_assistant_message=on_assistant_message,
                on_tool_result=on_tool_result,
                tape=tape,
            )
            emit_stop("cancelled")
            return message_update(
                updated,
                step=state["step"],
                route="end",
                pending=[],
                batches=[],
            )
        emit({"type": "tool_start", "name": call["toolName"], "input": call["input"]})
        if on_tool_start:
            on_tool_start(call["toolName"], call["input"])
        if plan_only and not _is_read_call(call):
            result = _blocked_plan_result(call)
        elif tools.find(call["toolName"]) is None:
            catalog = getattr(tools, "mcp_catalog", None)
            if catalog is not None and catalog.is_hidden(call["toolName"]):
                result = ToolResult(
                    ok=False,
                    output=(
                        f"{call['toolName']} is not discovered. "
                        f"Call ToolSearch with query 'select:{call['toolName']}' first."
                    ),
                )
            else:
                result = ToolResult(ok=False, output=f"Unknown tool: {call['toolName']}")
        else:
            try:
                result = await asyncio.to_thread(
                    run_cancellable,
                    cancel,
                    lambda: invoke_tool(
                        tools,
                        call["toolName"],
                        call["input"],
                        tool_context(call),
                        plan_only=plan_only,
                    ),
                )
            except (KeyboardInterrupt, TurnCancelled):
                updated = _interrupt_calls(
                    _remaining_calls(state, call, rest),
                    on_assistant_message=on_assistant_message,
                    on_tool_result=on_tool_result,
                    tape=tape,
                )
                emit_stop("cancelled")
                return message_update(
                    updated,
                    step=state["step"],
                    route="end",
                    pending=[],
                    batches=[],
                )
            except Exception as error:
                fire("error", cwd=cwd, error=str(error), tool_name=call["toolName"])
                result = ToolResult(ok=False, output=f"{call['toolName']} error: {error}")
        duration_ms = elapsed_ms(started)
        _record_tool(
            call,
            result,
            tape=tape,
            on_tool_result=on_tool_result,
            duration_ms=duration_ms,
        )
        emit(
            {
                "type": "tool_result",
                "name": call["toolName"],
                "output": result.output,
                "is_error": not result.ok,
                "duration_ms": duration_ms,
            }
        )
        outcome = observe_tool_result(
            guard_from_dict(state.get("loop_guard")),
            tool_name=call["toolName"],
            input_data=call["input"],
            ok=result.ok,
            output=result.output,
        )
        if outcome.triggered:
            delta = _tool_messages(call, result)
            delta.append(loop_abort_message(outcome))
            return message_update(
                delta,
                step=state["step"],
                route="end",
                pending=[],
                batches=[],
                loop_guard=outcome.state.to_dict(),
            )
        return _after_serial_call(state, call, result, rest, outcome.state.to_dict())

    def _after_serial_call(
        state: TurnState,
        call: ToolCall,
        result: ToolResult,
        rest: list,
        loop_guard: dict,
    ) -> dict[str, Any]:
        delta = _tool_messages(call, result)
        queue = list(state.get("batches") or [])
        if rest:
            next_pending = rest
            next_batches = queue
            route = "tools"
        elif queue:
            next_pending = list(queue.pop(0))
            next_batches = queue
            route = "tools"
        else:
            next_pending = []
            next_batches = []
            route = "model"
        return message_update(
            delta,
            step=state["step"],
            route=route,
            pending=next_pending,
            batches=next_batches,
            loop_guard=loop_guard,
        )

    async def run_tool(state: dict) -> dict[str, Any]:
        """One read-only call. Send schedules several of these in the same step."""

        call = state["call"]
        started = time.perf_counter()
        emit({"type": "tool_start", "name": call["toolName"], "input": call["input"]})
        if on_tool_start:
            on_tool_start(call["toolName"], call["input"])
        if cancel is not None and cancel.is_cancelled():
            return {
                "outputs": [
                    {
                        "index": state["index"],
                        "call": call,
                        "output": INTERRUPTED_MESSAGE,
                        "ok": False,
                        "interrupted": True,
                        "duration_ms": elapsed_ms(started),
                    }
                ]
            }
        if plan_only and not _is_read_call(call):
            result = _blocked_plan_result(call)
            return {
                "outputs": [
                    {
                        "index": state["index"],
                        "call": call,
                        "output": result.output,
                        "ok": False,
                        "interrupted": False,
                        "duration_ms": elapsed_ms(started),
                    }
                ]
            }
        try:
            result = await asyncio.to_thread(
                run_cancellable,
                cancel,
                lambda: invoke_tool(
                    tools,
                    call["toolName"],
                    call["input"],
                    tool_context(call),
                    plan_only=plan_only,
                ),
            )
        except (KeyboardInterrupt, TurnCancelled):
            return {
                "outputs": [
                    {
                        "index": state["index"],
                        "call": call,
                        "output": INTERRUPTED_MESSAGE,
                        "ok": False,
                        "interrupted": True,
                        "duration_ms": elapsed_ms(started),
                    }
                ]
            }
        except Exception as error:
            return {
                "outputs": [
                    {
                        "index": state["index"],
                        "call": call,
                        "output": f"{call['toolName']} error: {error}",
                        "ok": False,
                        "interrupted": False,
                        "duration_ms": elapsed_ms(started),
                    }
                ]
            }
        return {
            "outputs": [
                {
                    "index": state["index"],
                    "call": call,
                    "output": result.output,
                    "ok": result.ok,
                    "interrupted": False,
                    "duration_ms": elapsed_ms(started),
                }
            ]
        }

    def join_tools(state: TurnState) -> dict[str, Any]:
        """Write parallel batch results back in call order, then advance the queue."""

        packed = sorted(state.get("outputs") or [], key=lambda item: item["index"])
        delta: list[ChatMessage] = []
        guard = guard_from_dict(state.get("loop_guard"))
        trigger: LoopGuardOutcome | None = None
        interrupted = False
        for item in packed:
            call = item["call"]
            result = ToolResult(ok=bool(item["ok"]), output=str(item["output"]))
            raw_duration = item.get("duration_ms")
            duration_ms = max(0, int(raw_duration)) if isinstance(raw_duration, int) else 0
            _record_tool(
                call,
                result,
                tape=tape,
                on_tool_result=on_tool_result,
                duration_ms=duration_ms,
            )
            emit(
                {
                    "type": "tool_result",
                    "name": call["toolName"],
                    "output": result.output,
                    "is_error": not result.ok,
                    "duration_ms": duration_ms,
                }
            )
            delta.extend(_tool_messages(call, result))
            item_interrupted = bool(item["interrupted"])
            if not interrupted and not item_interrupted and trigger is None:
                outcome = observe_tool_result(
                    guard,
                    tool_name=call["toolName"],
                    input_data=call["input"],
                    ok=result.ok,
                    output=result.output,
                )
                guard = outcome.state
                if outcome.triggered:
                    trigger = outcome
            interrupted = interrupted or item_interrupted
        if interrupted:
            updated = _interrupt_turn(
                delta,
                on_assistant_message=on_assistant_message,
                on_text_delta=on_text_delta,
                streamed=False,
                tape=tape,
            )
            delta = updated
            emit_stop("cancelled")
            persist_append(delta)
            return {
                "messages": to_langchain_messages(delta),
                "outputs": None,
                "pending": [],
                "batches": [],
                "step": state["step"],
                "route": "end",
                "loop_guard": guard.to_dict(),
            }
        if trigger is not None:
            delta.append(loop_abort_message(trigger))
            persist_append(delta)
            return {
                "messages": to_langchain_messages(delta),
                "outputs": None,
                "pending": [],
                "batches": [],
                "step": state["step"],
                "route": "end",
                "loop_guard": guard.to_dict(),
            }
        queue = list(state.get("batches") or [])
        if queue:
            next_pending = list(queue.pop(0))
            next_batches = queue
            route = "tools"
        else:
            next_pending = []
            next_batches = []
            route = "model"
        persist_append(delta)
        return {
            "messages": to_langchain_messages(delta),
            "outputs": None,
            "pending": next_pending,
            "batches": next_batches,
            "step": state["step"],
            "route": route,
            "loop_guard": guard.to_dict(),
        }

    def _route_batch(state: TurnState):
        pending = list(state.get("pending") or [])
        if len(pending) >= 2 and all(
            call_is_concurrency_safe(tools, call) for call in pending
        ):
            return [
                Send("run_tool", {"call": call, "index": index})
                for index, call in enumerate(pending)
            ]
        return "tools"

    def after_model(state: TurnState):
        if state.get("route") != "tools":
            return END
        return _route_batch(state)

    def after_tools(state: TurnState):
        route = state.get("route")
        if route == "end":
            return END
        if route == "model":
            return "model"
        if route == "tools":
            return _route_batch(state)
        return END

    graph = StateGraph(TurnState)
    graph.add_node("model", _async_node(model_node))
    graph.add_node("tools", _async_node(tool_node))
    graph.add_node("run_tool", _async_node(run_tool))
    graph.add_node("join_tools", join_tools)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["tools", END])
    graph.add_edge("run_tool", "join_tools")
    graph.add_conditional_edges("tools", after_tools, ["model", "tools", END])
    graph.add_conditional_edges("join_tools", after_tools, ["model", "tools", END])
    from microcode.session.graph_store import async_checkpointer

    return graph.compile(checkpointer=async_checkpointer(checkpointer))


def _async_node(async_fn: Callable[..., Any]) -> RunnableCallable:
    """Keep ainvoke on the event loop, and still allow existing sync invoke callers."""

    def sync_fn(state: Any) -> Any:
        return _run_coro_sync(async_fn(state))

    sync_fn.__name__ = getattr(async_fn, "__name__", "node")
    return RunnableCallable(sync_fn, async_fn, name=sync_fn.__name__)


def _invoke_tool_node(node: Any, calls: list[ToolCall], context: Any, *, parallel: bool) -> list:
    """Execute calls with ToolNode. parallel=False forces one worker."""

    from langchain_core.messages import AIMessage
    from langgraph.runtime import Runtime

    message = AIMessage(
        content="",
        tool_calls=[
            {
                "name": str(call["toolName"]),
                "args": call["input"] if isinstance(call["input"], dict) else {},
                "id": str(call["id"]),
                "type": "tool_call",
            }
            for call in calls
        ],
    )
    config: dict[str, Any] = {"configurable": {"__pregel_runtime": Runtime(context=context)}}
    if not parallel:
        config["max_concurrency"] = 1
    from microcode.tools.registry import _invoke_quietly

    result = _invoke_quietly(node, {"messages": [message]}, config)
    return list(result["messages"])


def _blocked_plan_result(call: ToolCall) -> ToolResult:
    from microcode.session.plan import blocked_plan_output

    return ToolResult(ok=False, output=blocked_plan_output(call))


def _remaining_calls(state: TurnState, call: ToolCall, rest: list) -> list[ToolCall]:
    """Today's unstarted calls: current batch plus every queued batch, in order."""

    future = [
        item
        for batch in (state.get("batches") or [])
        for item in batch
    ]
    return [call, *rest, *future]


def _is_read_call(call: ToolCall) -> bool:
    from microcode.agents.models import PLAN_ONLY_AGENT_TYPES, READ_ONLY_TOOLS, normalize_agent_type

    name = str(call.get("toolName") or "")
    if name == "Agent":
        payload = call.get("input") if isinstance(call.get("input"), dict) else {}
        agent_type = normalize_agent_type(str(payload.get("subagent_type") or ""))
        return (not payload.get("run_in_background")) and agent_type in PLAN_ONLY_AGENT_TYPES
    return name in READ_ONLY_TOOLS


def _tool_messages(call: ToolCall, result: ToolResult) -> list[ChatMessage]:
    return [
        tool_call_transcript(call),
        {
            "role": "tool_result",
            "toolUseId": call["id"],
            "toolName": call["toolName"],
            "content": result.output,
            "isError": not result.ok,
        },
    ]


def _record_tool(
    call: ToolCall,
    result: ToolResult,
    *,
    tape: TurnTape | None,
    on_tool_result: Callable[[str, str, bool], None] | None,
    duration_ms: int | None = None,
) -> None:
    if tape is not None:
        tape.record_tool(
            name=call["toolName"],
            tool_input=call["input"],
            ok=result.ok,
            output=result.output,
            duration_ms=duration_ms,
        )
    if on_tool_result:
        on_tool_result(call["toolName"], result.output, not result.ok)


def _message_update(
    delta: list[ChatMessage],
    *,
    full: list[ChatMessage] | None = None,
    step: int,
    route: str,
    pending: list | None = None,
    batches: list | None = None,
    loop_guard: dict | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "messages": _replace_messages(full) if full is not None else to_langchain_messages(delta),
        "step": step,
        "route": route,
    }
    if pending is not None:
        payload["pending"] = pending
    if batches is not None:
        payload["batches"] = batches
    if loop_guard is not None:
        payload["loop_guard"] = loop_guard
    return payload


def _replace_messages(messages: list[ChatMessage]) -> list:
    return [RemoveMessage(id=REMOVE_ALL_MESSAGES), *to_langchain_messages(messages)]


def _last_user_text(messages: list[ChatMessage]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            return str(message.get("content") or "")
    return ""


def _invoke_model(
    model: ModelAdapter,
    messages: list[ChatMessage],
    *,
    on_text_delta: Callable[[str], None] | None = None,
    on_thinking_delta: Callable[[str], None] | None = None,
) -> Any:
    """Call next() with thinking only when the adapter accepts that argument."""

    import inspect

    try:
        params = inspect.signature(model.next).parameters
    except (TypeError, ValueError):
        params = {}
    kwargs: dict[str, Any] = {}
    if on_text_delta is not None:
        kwargs["on_text_delta"] = on_text_delta
    accepts_thinking = "on_thinking_delta" in params or any(
        item.kind == inspect.Parameter.VAR_KEYWORD for item in params.values()
    )
    if on_thinking_delta is not None and accepts_thinking:
        kwargs["on_thinking_delta"] = on_thinking_delta
    return model.next(messages, **kwargs)


async def _ainvoke_model(
    model: ModelAdapter,
    messages: list[ChatMessage],
    *,
    on_text_delta: Callable[[str], None] | None = None,
    on_thinking_delta: Callable[[str], None] | None = None,
    cancel: TurnCancel | None = None,
) -> Any:
    """Call anext() when the adapter has it; otherwise fall back to next()."""

    import inspect

    if cancel is not None:
        cancel.raise_if_cancelled()
    anext = getattr(model, "anext", None)
    if not callable(anext):
        step = await asyncio.to_thread(
            _invoke_model,
            model,
            messages,
            on_text_delta=on_text_delta,
            on_thinking_delta=on_thinking_delta,
        )
        if cancel is not None:
            cancel.raise_if_cancelled()
        return step
    try:
        params = inspect.signature(anext).parameters
    except (TypeError, ValueError):
        params = {}
    kwargs: dict[str, Any] = {}
    if on_text_delta is not None:
        kwargs["on_text_delta"] = on_text_delta
    accepts_thinking = "on_thinking_delta" in params or any(
        item.kind == inspect.Parameter.VAR_KEYWORD for item in params.values()
    )
    if on_thinking_delta is not None and accepts_thinking:
        kwargs["on_thinking_delta"] = on_thinking_delta
    step = await anext(messages, **kwargs)
    if cancel is not None:
        cancel.raise_if_cancelled()
    return step


def _run_coro_sync(coro: Any) -> Any:
    """Run one coroutine from the existing sync CLI / TUI entry points."""

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    box: dict[str, Any] = {}

    def worker() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as error:  # noqa: BLE001
            box["error"] = error

    import contextvars

    thread = threading.Thread(target=contextvars.copy_context().run, args=(worker,), daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box["value"]
