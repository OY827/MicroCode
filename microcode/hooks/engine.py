from __future__ import annotations

import sys
import threading
import time
from typing import Any, Callable

from microcode.agent.tape import clip_text, elapsed_ms
from microcode.hooks.executors import execute_action, run_in_thread
from microcode.hooks.models import Hook, HookContext, HookNotification, ToolRejectedError


class HookEngine:
    def __init__(self, hooks: list[Hook] | None = None) -> None:
        self.hooks = list(hooks or [])
        self._prompt_messages: list[str] = []
        self._notifications: list[HookNotification] = []
        self._lock = threading.RLock()
        self.executed_ids: set[str] = set()
        self.process_once_ids: set[str] = set()

    def replace_hooks(self, hooks: list[Hook]) -> None:
        with self._lock:
            previous = {hook.id: hook.executed for hook in self.hooks}
            self.hooks = list(hooks)
            for hook in self.hooks:
                hook.executed = previous.get(hook.id, False) or hook.id in self.executed_ids

    def find_matching(self, event: str, ctx: HookContext) -> list[Hook]:
        matched: list[Hook] = []
        executed = self.process_once_ids if event == "startup" else self.executed_ids
        for hook in self.hooks:
            if hook.event != event:
                continue
            if not hook.should_run(executed):
                continue
            if hook.condition is not None and not hook.condition.evaluate(ctx):
                continue
            matched.append(hook)
        return matched

    def run_hooks(self, event: str, ctx: HookContext, runtime: Any = None) -> None:
        with self._lock:
            matched = self.find_matching(event, ctx)
            for hook in matched:
                executed = self.process_once_ids if event == "startup" else self.executed_ids
                hook.mark_executed(executed)
        for hook in matched:
            if hook.async_exec:
                run_in_thread(lambda current=hook: self._run_single(current, ctx, runtime, reject_ok=False))
            else:
                self._run_single(hook, ctx, runtime, reject_ok=False)

    def run_pre_tool_hooks(self, ctx: HookContext, runtime: Any = None) -> ToolRejectedError | None:
        with self._lock:
            matched = self.find_matching("pre_tool_use", ctx)
            for hook in matched:
                hook.mark_executed(self.executed_ids)
        for hook in matched:
            result = self._run_single(hook, ctx, runtime, reject_ok=True)
            if hook.reject:
                return ToolRejectedError(ctx.tool_name, result.output, hook.id)
        return None

    def take_prompt_messages(self) -> list[str]:
        with self._lock:
            messages = list(self._prompt_messages)
            self._prompt_messages.clear()
            return messages

    def drain_notifications(self) -> list[HookNotification]:
        with self._lock:
            items = list(self._notifications)
            self._notifications.clear()
            return items

    def _run_single(self, hook: Hook, ctx: HookContext, runtime: Any, *, reject_ok: bool):
        started = time.perf_counter()
        try:
            result = execute_action(hook.action, ctx, runtime)
        except Exception as error:  # noqa: BLE001
            from microcode.hooks.models import ActionResult

            result = ActionResult(output=str(error), success=False)
        note = HookNotification(
            hook_id=hook.id,
            event=hook.event,
            ok=result.success,
            rejected=bool(reject_ok and hook.reject),
            output=result.output,
            duration_ms=elapsed_ms(started),
        )
        with self._lock:
            if hook.action.type == "prompt" and result.success and result.output:
                self._prompt_messages.append(result.output)
            self._notifications.append(note)
        self._emit(note, runtime)
        return result

    def _emit(self, note: HookNotification, runtime: Any) -> None:
        tape = getattr(runtime, "tape", None)
        if tape is not None:
            tape.record_hook(
                hook_id=note.hook_id,
                event=note.event,
                ok=note.ok,
                rejected=note.rejected,
                output=note.output,
                duration_ms=note.duration_ms,
            )
        line = f"hook {note.hook_id} {note.event} [{'ok' if note.ok else 'error'}]"
        if note.rejected:
            line += " rejected"
        if note.output:
            line += f" {clip_text(note.output)}"
        on_event = getattr(runtime, "on_event", None)
        if callable(on_event):
            on_event({"type": "hook", "text": line, "id": note.hook_id})
        elif getattr(runtime, "stderr", True):
            print(line, file=sys.stderr)
