from __future__ import annotations

import copy
import os
import time
from typing import TYPE_CHECKING, Any, Callable

from microcode.agent.compact import (
    CompactBreaker,
    CompactReport,
    ContentReplacementState,
    RecoveryState,
    compact_limit,
    compact_turn_messages,
    is_context_overflow_error,
)
from microcode.context.manager import resolve_compact_runtime
from microcode.agent.date_context import with_current_date
from microcode.agent.events import emit_event
from microcode.agent.loop_guard import (
    LOOP_DETECTED_REASON,
    initial_guard_state,
    observe_tool_result,
)
from microcode.agent.tape import TurnTape, elapsed_ms
from microcode.model.factory import model_label
from microcode.hooks.invoke import invoke_tool
from microcode.hooks.runtime import fire, get_runtime, messages_with_hook_prompts, pop_runtime, push_runtime
from microcode.tools.registry import ToolContext, ToolRegistry
from microcode.model.messages import assistant_transcript, calls_carrying_thinking, tool_call_transcript
from microcode.types import ChatMessage, ModelAdapter, ToolCall

INTERRUPTED_MESSAGE = "Interrupted by user."

if TYPE_CHECKING:
    from microcode.session.checkpoint import WriteCheckpoint
    from microcode.session.jobs import JobStore
    from microcode.session.permissions import PermissionStore
    from microcode.session.todos import TodoStore
    from microcode.model.usage import UsageLedger


def run_agent_turn(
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
    checkpoint: WriteCheckpoint | None = None,
    compact_max_chars: int | None = None,
    on_compact: Callable[[CompactReport], None] | None = None,
    permissions: PermissionStore | None = None,
    todos: TodoStore | None = None,
    jobs: JobStore | None = None,
    usage: UsageLedger | None = None,
    permission_mode: str = "ask",
    tape: TurnTape | None = None,
    engine: str | None = None,
    thread_id: str | None = None,
    on_event: Callable[..., None] | None = None,
    plan_only: bool = False,
    cancel=None,
    replacement_state: ContentReplacementState | None = None,
    recovery_state: RecoveryState | None = None,
    compact_breaker: CompactBreaker | None = None,
    on_message_append: Callable[[list[ChatMessage]], None] | None = None,
    on_message_replace: Callable[[list[ChatMessage]], None] | None = None,
) -> list[ChatMessage]:
    """One user task: model <-> tools until the model answers or hits max_steps.

    engine "graph" runs the same steps on LangGraph and is the default.
    engine "loop" keeps the original for-loop. MICROCODE_AGENT_ENGINE overrides the default.
    """

    if _agent_engine(engine) == "graph":
        from microcode.agent.graph import run_graph_turn

        return run_graph_turn(
            model=model,
            tools=tools,
            messages=messages,
            cwd=cwd,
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
            on_event=on_event,
            plan_only=plan_only,
            cancel=cancel,
            replacement_state=replacement_state,
            recovery_state=recovery_state,
            compact_breaker=compact_breaker,
            on_message_append=on_message_append,
            on_message_replace=on_message_replace,
        )

    current_messages = list(messages)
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
        messages=current_messages,
        plan_only=plan_only,
        usage=usage,
        nested=False,
    )
    before_inject = len(current_messages)
    # New pending notifications must also be persisted with the turn transcript.
    current_messages[:] = inject_pending_notifications(cwd, list(current_messages))
    if on_message_append and len(current_messages) > before_inject:
        on_message_append(list(current_messages[before_inject:]))
    try:
        return _run_loop_body(
            model=model,
            tools=tools,
            current_messages=current_messages,
            cwd=cwd,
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
            plan_only=plan_only,
            cancel=cancel,
            replacement_state=replacement_state,
            recovery_state=recovery_state,
            compact_breaker=compact_breaker,
            on_message_append=on_message_append,
            on_message_replace=on_message_replace,
            on_event=on_event,
        )
    finally:
        fire("turn_end", cwd=cwd, runtime=runtime)
        pop_runtime()
        clear_turn()


def _run_loop_body(
    *,
    model,
    tools,
    current_messages,
    cwd,
    max_steps,
    on_tool_start,
    on_tool_result,
    on_assistant_message,
    on_text_delta,
    on_write_preview,
    on_approve,
    on_revise_write,
    on_ask_user,
    checkpoint,
    compact_max_chars,
    on_compact,
    permissions,
    todos,
    jobs,
    usage,
    permission_mode,
    tape,
    plan_only,
    cancel=None,
    replacement_state,
    recovery_state,
    compact_breaker,
    on_message_append: Callable[[list[ChatMessage]], None] | None = None,
    on_message_replace: Callable[[list[ChatMessage]], None] | None = None,
    on_event: Callable[..., None] | None = None,
):
    max_chars = compact_limit() if compact_max_chars is None else compact_max_chars
    turn_replacement, turn_recovery, turn_breaker = resolve_compact_runtime(
        usage,
        replacement_state=replacement_state,
        recovery_state=recovery_state,
        breaker=compact_breaker,
    )
    guard = initial_guard_state()

    for _ in range(max_steps):
        before_compact = copy.deepcopy(current_messages)
        current_messages, report = compact_turn_messages(
            current_messages,
            max_chars=max_chars,
            cwd=cwd,
            model=model,
            usage=usage,
            tools=tools,
            replacement_state=turn_replacement,
            recovery_state=turn_recovery,
            breaker=turn_breaker,
        )
        if on_message_replace and (report.compacted or current_messages != before_compact):
            on_message_replace(list(current_messages))
        if report.compacted and on_compact:
            on_compact(report)
        if report.compacted and tape is not None:
            tape.record_compact(report.summary())
        if report.compacted:
            fire("compact", cwd=cwd, message=report.summary())
        from microcode.agents.runtime import bind_turn
        from microcode.agents.tasks import inject_pending_notifications

        before_inject = len(current_messages)
        injected = inject_pending_notifications(cwd, current_messages)
        if injected is not current_messages:
            current_messages[:] = injected
        if len(current_messages) > before_inject and on_message_append:
            on_message_append(list(current_messages[before_inject:]))
        bind_turn(tools=tools, messages=current_messages, plan_only=plan_only, usage=usage)

        streamed = False

        def emit_delta(chunk: str) -> None:
            nonlocal streamed
            if not chunk:
                return
            streamed = True
            if on_text_delta:
                on_text_delta(chunk)

        started = time.perf_counter()
        next_step = None
        overflow_retried = False
        while next_step is None:
            try:
                fire("pre_send", cwd=cwd)
                send_messages = messages_with_hook_prompts(current_messages, cwd)
                send_messages = with_current_date(send_messages)
                next_step = model.next(send_messages, on_text_delta=emit_delta if on_text_delta else None)
                fire("post_receive", cwd=cwd, message=getattr(next_step, "content", "") or "")
                if tape is not None:
                    tape.record_model(
                        model=model_label(model),
                        step=next_step,
                        roles=[str(item.get("role", "")) for item in current_messages],
                        duration_ms=elapsed_ms(started),
                    )
                if usage is not None:
                    usage.record(
                        model=model_label(model),
                        usage=getattr(next_step, "usage", None),
                        messages=current_messages,
                        step=next_step,
                    )
            except KeyboardInterrupt:
                before_interrupt = len(current_messages)
                updated = _interrupt_turn(
                    current_messages,
                    on_assistant_message=on_assistant_message,
                    on_text_delta=on_text_delta,
                    streamed=streamed,
                    tape=tape,
                )
                if on_message_append and len(updated) > before_interrupt:
                    on_message_append(list(updated[before_interrupt:]))
                return updated
            except Exception as error:  # noqa: BLE001
                if not overflow_retried and is_context_overflow_error(error):
                    before_overflow = copy.deepcopy(current_messages)
                    current_messages, report = compact_turn_messages(
                        current_messages,
                        force=True,
                        cwd=cwd,
                        model=model,
                        usage=usage,
                        tools=tools,
                        replacement_state=turn_replacement,
                        recovery_state=turn_recovery,
                        breaker=turn_breaker,
                    )
                    if on_message_replace and (report.compacted or current_messages != before_overflow):
                        on_message_replace(list(current_messages))
                    overflow_retried = True
                    if (report.compacted or report.notice) and on_compact:
                        on_compact(report)
                    if report.compacted and tape is not None:
                        tape.record_compact(report.summary())
                    if report.compacted:
                        fire("compact", cwd=cwd, message=report.summary())
                    streamed = False
                    started = time.perf_counter()
                    continue
                fire("error", cwd=cwd, error=str(error))
                fallback = f"Model API error ({type(error).__name__}): {error}"
                if tape is not None:
                    tape.record_stop("api_error", detail=type(error).__name__, duration_ms=elapsed_ms(started))
                if on_assistant_message:
                    on_assistant_message(fallback)
                fallback_message = {"role": "assistant", "content": fallback}
                current_messages.append(fallback_message)
                if on_message_append:
                    on_message_append([fallback_message])
                return current_messages

        if streamed and on_text_delta:
            on_text_delta("\n")

        if next_step.type != "tool_calls" or not next_step.calls:
            if not streamed and on_assistant_message:
                on_assistant_message(next_step.content)
            final_message = assistant_transcript(next_step.content, next_step.thinking)
            current_messages.append(final_message)
            if on_message_append:
                on_message_append([final_message])
            return current_messages

        for call in calls_carrying_thinking(next_step.calls, next_step.thinking):
            tool_started = time.perf_counter()
            try:
                if on_tool_start:
                    on_tool_start(call["toolName"], call["input"])
                result = invoke_tool(
                    tools,
                    call["toolName"],
                    call["input"],
                    ToolContext(
                        cwd=cwd,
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
                        cancel=cancel,
                    ),
                    plan_only=plan_only,
                )
            except KeyboardInterrupt:
                before_interrupt = len(current_messages)
                updated = _interrupt_turn(
                    current_messages,
                    on_assistant_message=on_assistant_message,
                    on_text_delta=on_text_delta,
                    streamed=False,
                    pending=call,
                    on_tool_result=on_tool_result,
                    tape=tape,
                )
                if on_message_append and len(updated) > before_interrupt:
                    on_message_append(list(updated[before_interrupt:]))
                return updated

            if tape is not None:
                tape.record_tool(
                    name=call["toolName"],
                    tool_input=call["input"],
                    ok=result.ok,
                    output=result.output,
                    duration_ms=elapsed_ms(tool_started),
                )
            if on_tool_result:
                on_tool_result(call["toolName"], result.output, not result.ok)

            call_message = tool_call_transcript(call)
            result_message = {
                "role": "tool_result",
                "toolUseId": call["id"],
                "toolName": call["toolName"],
                "content": result.output,
                "isError": not result.ok,
            }
            current_messages.append(call_message)
            current_messages.append(result_message)
            if on_message_append:
                on_message_append([call_message, result_message])

            outcome = observe_tool_result(
                guard,
                tool_name=call["toolName"],
                input_data=call["input"],
                ok=result.ok,
                output=result.output,
            )
            guard = outcome.state
            if outcome.triggered:
                if tape is not None:
                    tape.record_stop(LOOP_DETECTED_REASON, detail=outcome.detail)
                emit_event(
                    on_event,
                    {
                        "type": "stop",
                        "reason": LOOP_DETECTED_REASON,
                        "detail": outcome.detail,
                    },
                )
                if on_assistant_message:
                    on_assistant_message(outcome.message)
                emit_event(on_event, {"type": "final", "text": outcome.message})
                assistant_message = {"role": "assistant", "content": outcome.message}
                current_messages.append(assistant_message)
                if on_message_append:
                    on_message_append([assistant_message])
                return current_messages

    fallback = "Reached the maximum tool step limit for this turn."
    if tape is not None:
        tape.record_stop("max_steps")
    if on_assistant_message:
        on_assistant_message(fallback)
    fallback_message = {"role": "assistant", "content": fallback}
    current_messages.append(fallback_message)
    if on_message_append:
        on_message_append([fallback_message])
    return current_messages


async def arun_agent_turn(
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
    checkpoint: WriteCheckpoint | None = None,
    compact_max_chars: int | None = None,
    on_compact: Callable[[CompactReport], None] | None = None,
    permissions: PermissionStore | None = None,
    todos: TodoStore | None = None,
    jobs: JobStore | None = None,
    usage: UsageLedger | None = None,
    permission_mode: str = "ask",
    tape: TurnTape | None = None,
    engine: str | None = None,
    thread_id: str | None = None,
    on_event: Callable[..., None] | None = None,
    plan_only: bool = False,
    cancel=None,
    on_message_append: Callable[[list[ChatMessage]], None] | None = None,
    on_message_replace: Callable[[list[ChatMessage]], None] | None = None,
) -> list[ChatMessage]:
    """Async default-graph turn. The loop engine stays on the existing sync path."""

    if _agent_engine(engine) == "graph":
        from microcode.agent.graph import arun_graph_turn

        return await arun_graph_turn(
            model=model,
            tools=tools,
            messages=messages,
            cwd=cwd,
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
            on_event=on_event,
            plan_only=plan_only,
            cancel=cancel,
            on_message_append=on_message_append,
            on_message_replace=on_message_replace,
        )

    import asyncio

    return await asyncio.to_thread(
        run_agent_turn,
        model=model,
        tools=tools,
        messages=messages,
        cwd=cwd,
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
        engine="loop",
        thread_id=thread_id,
        on_event=on_event,
        plan_only=plan_only,
        cancel=cancel,
        on_message_append=on_message_append,
        on_message_replace=on_message_replace,
    )


def _agent_engine(engine: str | None) -> str:
    chosen = engine if engine is not None else os.environ.get("MICROCODE_AGENT_ENGINE", "")
    text = (chosen or "graph").strip().lower()
    return "graph" if text == "graph" else "loop"


def _interrupt_turn(
    messages: list[ChatMessage],
    *,
    on_assistant_message: Callable[[str], None] | None,
    on_text_delta: Callable[[str], None] | None,
    streamed: bool,
    pending: ToolCall | None = None,
    on_tool_result: Callable[[str, str, bool], None] | None = None,
    tape: TurnTape | None = None,
) -> list[ChatMessage]:
    """Close the current turn after Ctrl+C so the REPL can keep the history."""

    if pending is not None:
        messages.append(tool_call_transcript(pending))
        messages.append(
            {
                "role": "tool_result",
                "toolUseId": pending["id"],
                "toolName": pending["toolName"],
                "content": INTERRUPTED_MESSAGE,
                "isError": True,
            }
        )
        if tape is not None:
            tape.record_stop("interrupted", tool=pending["toolName"])
        if on_tool_result:
            on_tool_result(pending["toolName"], INTERRUPTED_MESSAGE, True)
    elif tape is not None:
        tape.record_stop("interrupted")
    if streamed and on_text_delta:
        on_text_delta("\n")
    if on_assistant_message:
        on_assistant_message(INTERRUPTED_MESSAGE)
    messages.append({"role": "assistant", "content": INTERRUPTED_MESSAGE})
    return messages


def _interrupt_calls(
    calls: list[ToolCall],
    *,
    on_assistant_message: Callable[[str], None] | None,
    on_tool_result: Callable[[str, str, bool], None] | None = None,
    tape: TurnTape | None = None,
) -> list[ChatMessage]:
    """Record unfinished calls as cancelled, then close the turn."""

    messages: list[ChatMessage] = []
    for call in calls:
        messages.append(tool_call_transcript(call))
        messages.append(
            {
                "role": "tool_result",
                "toolUseId": call["id"],
                "toolName": call["toolName"],
                "content": INTERRUPTED_MESSAGE,
                "isError": True,
            }
        )
        if on_tool_result:
            on_tool_result(call["toolName"], INTERRUPTED_MESSAGE, True)
    if tape is not None:
        tape.record_stop("interrupted", tool=calls[0]["toolName"] if calls else "")
    if on_assistant_message:
        on_assistant_message(INTERRUPTED_MESSAGE)
    messages.append({"role": "assistant", "content": INTERRUPTED_MESSAGE})
    return messages
