"""Run one user turn on the server event loop and keep an SSE log."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timezone

from microcode.app.main import SYSTEM_PROMPT
from microcode.app.repl import apply_local_command, arun_user_turn, handle_local_command
from microcode.app.shortcuts import execute_tool_shortcut, parse_tool_shortcut
from microcode.commands import unknown_slash_command as resolve_unknown_slash
from microcode.model.mock import MockModelAdapter
from microcode.model.usage import UsageLedger
from microcode.review import approval_reason, pending_changes, write_change
from microcode.session.store import Session, SessionStore
from microcode.tools import create_default_tool_registry
from microcode.turn_status import (
    DONE,
    FAILED,
    STOPPED,
    WAITING,
    WORKING,
    format_duration,
    reason_label,
    status_from_stop_reason,
)
from microcode.workspace.mcp import attach_mcp_tools

SSE_TEXT_LIMIT = 32 * 1024
# Finished turns stay this long so a disconnected client can still drain the
# event log; then start_turn sweeps them out of app.state.turns.
FINISHED_TURN_TTL = 300.0

_STEP_KEYS = (
    "command",
    "path",
    "source",
    "destination",
    "to",
    "name",
    "team_name",
    "subagent_type",
    "action",
    "query",
    "pattern",
    "url",
    "description",
    "summary",
    "target",
    "file",
)


def _iso(wall: float) -> str:
    return datetime.fromtimestamp(wall, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _step_summary(name: str, tool_input: object) -> str:
    """One-line latest step: tool name plus the field that shows direction."""

    if isinstance(tool_input, dict):
        for key in _STEP_KEYS:
            value = tool_input.get(key)
            if value is None or isinstance(value, (dict, list, bool)):
                continue
            text = str(value).strip().replace("\n", " ")
            if not text:
                continue
            if len(text) > 60:
                text = text[:57] + "..."
            return f"{name} · {text}"
    return str(name)


def clip_text(text: str, limit: int = SSE_TEXT_LIMIT) -> str:
    """Shorten one SSE field. The session file keeps the full tool output."""

    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated]"


def format_sse(name: str, payload: dict) -> str:
    body = json.dumps(payload, ensure_ascii=False, default=str)
    return f"event: {name}\ndata: {body}\n\n"


@dataclass
class Turn:
    id: str
    session_id: str
    events: list[tuple[str, dict]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    finished: threading.Event = field(default_factory=threading.Event)
    decision_event: threading.Event = field(default_factory=threading.Event)
    decision: object = "no"
    pending: dict | None = None
    path_error: str | None = None
    finished_at: float | None = None
    # Model turns rewrite the history, so the browser reloads it on done.
    # Slash commands only add ephemeral output; reloading would erase it.
    reload_messages: bool = True
    # Local commands that also mutate history (/compact, /init)
    # emit a summary token that is not stored in messages. Keep the event log
    # so that summary stays visible after the message list is refreshed.
    keep_events: bool = False
    stop_reason: str = ""
    prompt_text: str = ""
    expand_prompt: bool = True
    next_session_id: str = ""
    cancel_token: object = None
    loop: asyncio.AbstractEventLoop | None = None
    waiters: list[asyncio.Event] = field(default_factory=list)
    started_wall: float = field(default_factory=time.time)
    started_monotonic: float = field(default_factory=time.monotonic)
    finished_wall: float | None = None
    latest_step: str = "Thinking"
    had_error: bool = False
    cancel_requested: bool = False
    final_status: str = ""
    tool_starts: dict[str, list[float]] = field(default_factory=dict)
    cwd: str = ""
    user_request: str = ""
    tool_name: str = ""
    tool_input: dict = field(default_factory=dict)

    def emit(self, name: str, payload: dict) -> None:
        with self.lock:
            self.events.append((name, payload))
        self._notify()

    def note_step(self, step: str) -> None:
        self.latest_step = step

    def record_tool_start(self, name: str, tool_input: object) -> None:
        with self.lock:
            self.tool_starts.setdefault(name, []).append(time.monotonic())
        self.latest_step = _step_summary(name, tool_input)

    def record_tool_result(self, name: str) -> int | None:
        with self.lock:
            starts = self.tool_starts.get(name) or []
            if not starts:
                return None
            started = starts.pop(0)
        return max(0, int((time.monotonic() - started) * 1000))

    def status_word(self) -> str:
        if self.final_status:
            return self.final_status
        if self.finished.is_set():
            return status_from_stop_reason(self.stop_reason, error=self.had_error)
        if self.cancel_requested:
            return STOPPED
        if self.pending is not None:
            return WAITING
        return WORKING

    def duration_ms(self) -> int:
        end = self.finished_at if self.finished_at is not None else time.monotonic()
        return max(0, int((end - self.started_monotonic) * 1000))

    def public_status(self) -> dict:
        status = self.status_word()
        finished = bool(self.final_status) or self.finished.is_set()
        duration = self.duration_ms()
        return {
            "status": status,
            "latest_step": self.latest_step,
            "started_at": _iso(self.started_wall),
            "finished_at": _iso(self.finished_wall) if self.finished_wall else "",
            "duration_ms": duration,
            "duration": format_duration(duration),
            "reason": reason_label(self.stop_reason, error=self.had_error) if finished else "",
            "active": not finished,
        }

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def add_waiter(self, waiter: asyncio.Event) -> None:
        with self.lock:
            self.waiters.append(waiter)

    def remove_waiter(self, waiter: asyncio.Event) -> None:
        with self.lock:
            if waiter in self.waiters:
                self.waiters.remove(waiter)

    def _notify(self) -> None:
        loop = self.loop
        if loop is None:
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            self._wake_waiters()
            return
        loop.call_soon_threadsafe(self._wake_waiters)

    def _wake_waiters(self) -> None:
        with self.lock:
            waiters = list(self.waiters)
        for waiter in waiters:
            waiter.set()

    def wait_for_decision(self, name: str, payload: dict) -> object:
        """Block this tool wait until POST /decision or POST /cancel wakes it."""

        with self.lock:
            self.decision = "no"
            self.pending = {"name": name, **payload}
            self.decision_event.clear()
        if name == "approval_required":
            self.latest_step = "Waiting for approval"
        elif name == "ask_required":
            self.latest_step = "Waiting for answer"
        self.emit(name, {**payload, "status": WAITING, "latest_step": self.latest_step})
        self.decision_event.wait()
        return self.decision

    def deliver(self, decision: object) -> bool:
        """Wake the waiting turn. False means this turn is not waiting."""

        with self.lock:
            if self.pending is None:
                return False
            self.decision = decision
            self.pending = None
            self.decision_event.set()
        if isinstance(decision, dict) and str(decision.get("decision", "")).lower() == "cancel":
            return True
        if self.latest_step.startswith("Waiting for"):
            self.latest_step = WORKING
        return True

    def cancel(self) -> bool:
        """Cancel this turn while it is still running. False means it already ended."""

        if self.finished.is_set():
            return False
        self.cancel_requested = True
        self.latest_step = STOPPED
        token = self.cancel_token
        if token is not None:
            token.cancel()
        self.deliver({"decision": "cancel"})
        self.decision_event.set()
        self.emit("cancelled", {"turn_id": self.id, "status": STOPPED})
        return True

    def public(self) -> dict:
        """State a reconnected browser needs to re-attach to this turn."""

        status = self.public_status()
        with self.lock:
            pending = dict(self.pending) if self.pending is not None else None
        return {"id": self.id, "pending": pending, **status}


def sweep_finished_turns(turns: dict, ttl: float = FINISHED_TURN_TTL) -> None:
    """Drop turns that ended more than ttl seconds ago. Call under turn_lock."""

    now = time.monotonic()
    stale = [
        key
        for key, turn in turns.items()
        if turn.finished.is_set()
        and turn.finished_at is not None
        and now - turn.finished_at > ttl
    ]
    for key in stale:
        del turns[key]


def start_turn(app, session: Session, text: str) -> Turn | None:
    """Start a turn, or return None when this session already has one running."""

    from microcode.agent.cancel import TurnCancel

    turn = Turn(id=uuid.uuid4().hex, session_id=session.id)
    turn.cancel_token = TurnCancel()
    turn.cwd = str(app.state.cwd)
    turn.user_request = str(text or "").strip()
    with app.state.turn_lock:
        sweep_finished_turns(app.state.turns)
        if session.id in app.state.active_turns:
            return None
        app.state.turns[turn.id] = turn
        app.state.active_turns[session.id] = turn.id
    loop = getattr(app.state, "loop", None)
    if loop is None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError as error:
            raise RuntimeError("web turns require a running event loop") from error
        app.state.loop = loop
    turn.bind_loop(loop)
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        loop.create_task(_arun_turn(app, session, text, turn))
    else:
        loop.call_soon_threadsafe(lambda: loop.create_task(_arun_turn(app, session, text, turn)))
    return turn


def unknown_slash_command(text: str) -> str | None:
    """Command name when a slash line matches neither local commands nor shortcuts."""

    return resolve_unknown_slash(text)


def _seed_discovered_tools(app, tools) -> None:
    """Re-apply process-local ToolSearch discoveries to a fresh per-turn registry."""

    catalog = getattr(tools, "mcp_catalog", None)
    if catalog is None:
        return
    discovered = getattr(app.state, "discovered_tools", None)
    if discovered:
        catalog.mark_discovered([str(name) for name in list(discovered)])


def _remember_discovered_tools(app, tools) -> None:
    catalog = getattr(tools, "mcp_catalog", None)
    if catalog is None:
        return
    cache = getattr(app.state, "discovered_tools", None)
    if not isinstance(cache, set):
        cache = set()
        app.state.discovered_tools = cache
    cache.update(str(name) for name in catalog.discovered)


async def _arun_turn(app, session: Session, text: str, turn: Turn) -> None:
    message_count = 0
    tools = None
    try:
        tools = create_default_tool_registry(app.state.cwd)
        bundle = getattr(app.state, "mcp", None)
        if bundle is not None:
            attach_mcp_tools(tools, bundle)
        _seed_discovered_tools(app, tools)
        app.state.permissions.bind_session(session, SessionStore(app.state.cwd))
        from microcode.hooks.runtime import start_session_hooks

        start_session_hooks(session, on_event=lambda event: _emit_agent_event(turn, event))
        local_count = await asyncio.to_thread(_run_local, app, session, text, turn, tools)
        if local_count is not None:
            message_count = local_count
        else:
            message_count = await _arun_model_turn(
                app,
                session,
                turn.prompt_text or text,
                turn,
                tools,
                expand_prompt=turn.expand_prompt,
            )
    except Exception as error:  # noqa: BLE001
        turn.had_error = True
        if not turn.stop_reason:
            turn.stop_reason = "error"
        turn.emit("error", {"error": type(error).__name__})
    except BaseException as error:
        from microcode.agent.cancel import TurnCancelled

        if not isinstance(error, TurnCancelled):
            raise
        turn.cancel_requested = True
        turn.stop_reason = "cancelled"
    finally:
        if tools is not None:
            _remember_discovered_tools(app, tools)
        turn.finished_at = time.monotonic()
        turn.finished_wall = time.time()
        if turn.cancel_requested and not turn.had_error:
            turn.stop_reason = "cancelled"
        final_status = status_from_stop_reason(turn.stop_reason, error=turn.had_error)
        turn.final_status = final_status
        duration_ms = turn.duration_ms()
        finished_at = _iso(turn.finished_wall)
        reason = reason_label(turn.stop_reason, error=turn.had_error)
        if not turn.latest_step or turn.latest_step in {"Thinking", WORKING, WAITING, STOPPED}:
            turn.latest_step = final_status
        _persist_turn_outcome(
            app.state.cwd,
            turn,
            session,
            final_status,
            duration_ms,
            finished_at,
            reason,
        )
        with app.state.turn_lock:
            if app.state.active_turns.get(session.id) == turn.id:
                del app.state.active_turns[session.id]
        turn.emit(
            "done",
            {
                "turn_id": turn.id,
                "message_count": message_count,
                "reload": turn.reload_messages,
                "keep_events": turn.keep_events,
                "stop_reason": turn.stop_reason,
                "session_id": turn.next_session_id or session.id,
                "status": final_status,
                "duration_ms": duration_ms,
                "duration": format_duration(duration_ms),
                "reason": reason,
                "started_at": _iso(turn.started_wall),
                "finished_at": finished_at,
                "latest_step": turn.latest_step,
            },
        )
        turn.finished.set()
        turn._notify()


def _persist_turn_outcome(
    cwd: str,
    turn: Turn,
    session: Session,
    status: str,
    duration_ms: int,
    finished_at: str,
    reason: str,
) -> None:
    """Store the finished turn summary on the session file for later listings."""

    target_id = turn.next_session_id or session.id
    store = SessionStore(cwd)
    try:
        stored = store.load(target_id)
    except (OSError, ValueError, KeyError, FileNotFoundError):
        if target_id != session.id:
            return
        stored = session
    stored.last_status = status
    stored.last_step = turn.latest_step
    stored.last_started_at = _iso(turn.started_wall)
    stored.last_finished_at = finished_at
    stored.last_duration_ms = max(0, int(duration_ms))
    stored.last_reason = reason
    try:
        store.save(stored)
    except OSError:
        return


def _tool_start(turn: Turn, name: str, tool_input: object) -> None:
    turn.tool_name = str(name or "")
    turn.tool_input = dict(tool_input) if isinstance(tool_input, dict) else {}
    turn.record_tool_start(name, tool_input)
    turn.emit(
        "tool_start",
        {
            "name": name,
            "input": tool_input,
            "step": turn.latest_step,
            "started_at": _iso(time.time()),
        },
    )


async def _arun_model_turn(
    app, session: Session, text: str, turn: Turn, tools, *, expand_prompt: bool = True
) -> int:
    model = _model_for(app, tools, session)
    ledger = UsageLedger.from_dict(session.usage)
    messages = await arun_user_turn(
        model=model,
        tools=tools,
        messages=list(session.messages),
        user_text=text,
        cwd=app.state.cwd,
        expand_prompt=expand_prompt,
        on_tool_start=lambda name, tool_input: _tool_start(turn, name, tool_input),
        on_tool_result=lambda name, output, is_error: _tool_result(
            turn,
            name,
            str(output),
            bool(is_error),
        ),
        on_text_delta=lambda chunk: turn.emit("token", {"text": clip_text(str(chunk))}),
        on_assistant_message=lambda content: turn.emit(
            "token",
            {"text": clip_text(str(content))},
        ),
        on_event=lambda event: _emit_agent_event(turn, event),
        on_approve=lambda summary: _approve_answer(
            turn.wait_for_decision(
                "approval_required",
                _approval_payload(turn, summary),
            )
        ),
        on_revise_write=lambda path, proposed, preview: _revise(
            turn,
            str(path),
            str(proposed),
            str(preview),
        ),
        on_ask_user=lambda question: _ask_answer(
            turn.wait_for_decision(
                "ask_required",
                {"question": clip_text(str(question))},
            )
        ),
        session=session,
        store=SessionStore(app.state.cwd),
        system_prompt=SYSTEM_PROMPT,
        turn_id=turn.id,
        cancel=turn.cancel_token,
        memory=app.state.memory,
        permissions=app.state.permissions,
        todos=app.state.todos,
        jobs=app.state.jobs,
        usage=ledger,
    )
    return len(messages)


def _run_local(app, session: Session, text: str, turn: Turn, tools) -> int | None:
    """Run a slash command without the model. Returns the message count when handled."""

    stripped = text.strip()
    if stripped.lower() == "/collapse":
        turn.reload_messages = False
        turn.emit("token", {"text": "Nothing to collapse in the web view."})
        return len(session.messages)
    local = apply_local_command(
        stripped,
        model=_model_for(app, tools, session),
        tools=tools,
        messages=list(session.messages),
        cwd=app.state.cwd,
        session=session,
        store=SessionStore(app.state.cwd),
        memory=app.state.memory,
        system_prompt=SYSTEM_PROMPT,
        mcp_status=app.state.mcp_status,
        permissions=app.state.permissions,
        todos=app.state.todos,
        jobs=app.state.jobs,
        usage=UsageLedger.from_dict(session.usage),
    )
    if local.session is not None:
        turn.next_session_id = local.session.id
        turn.reload_messages = True
    if local.handled:
        # /model <name> returns a switched adapter; keep it for later turns.
        if local.model is not None:
            app.state.model_overrides[session.id] = local.model
        turn.reload_messages = local.messages is not None or local.session is not None
        # Summary tokens for history-mutating locals are not persisted.
        turn.keep_events = (local.messages is not None or local.session is not None) and bool(local.output)
        if local.output:
            turn.emit("token", {"text": clip_text(local.output)})
        target = local.session.messages if local.session is not None else session.messages
        return len(target)
    if local.prompt:
        turn.prompt_text = local.prompt
        turn.expand_prompt = local.expand_prompt
        if local.output:
            turn.emit("token", {"text": clip_text(local.output)})
            turn.keep_events = True
        return None
    shortcut = parse_tool_shortcut(stripped)
    if isinstance(shortcut, str):
        turn.reload_messages = False
        turn.had_error = True
        turn.stop_reason = "error"
        turn.emit("error", {"error": shortcut})
        return len(session.messages)
    if shortcut is not None:
        turn.reload_messages = False
        _tool_start(turn, shortcut.tool_name, shortcut.input_data)
        try:
            result = execute_tool_shortcut(
                shortcut,
                tools=tools,
                cwd=app.state.cwd,
                on_approve=lambda summary: _approve_answer(
                    turn.wait_for_decision(
                        "approval_required",
                        _approval_payload(turn, summary),
                    )
                ),
                on_revise_write=lambda path, proposed, preview: _revise(
                    turn,
                    str(path),
                    str(proposed),
                    str(preview),
                ),
                session=session,
                store=SessionStore(app.state.cwd),
                permissions=app.state.permissions,
                jobs=app.state.jobs,
                cancel=turn.cancel_token,
                on_tool_output=lambda chunk: turn.emit(
                    "tool_output",
                    {"name": shortcut.tool_name, "text": clip_text(str(chunk))},
                ),
            )
        except BaseException as error:
            from microcode.agent.cancel import TurnCancelled
            from microcode.agent.loop import INTERRUPTED_MESSAGE

            if not isinstance(error, TurnCancelled):
                raise
            turn.cancel_requested = True
            turn.stop_reason = "cancelled"
            _tool_result(turn, shortcut.tool_name, INTERRUPTED_MESSAGE, True)
            return len(session.messages)
        _tool_result(turn, shortcut.tool_name, str(result.output), not result.ok)
        return len(session.messages)
    return None


def _model_for(app, tools, session: Session):
    override = app.state.model_overrides.get(session.id)
    if override is not None:
        return override
    if app.state.mock:
        return MockModelAdapter()
    from microcode.model.config import load_model_config
    from microcode.model.factory import create_model_adapter

    return create_model_adapter(load_model_config(), tools, stream=True)


def _emit_agent_event(turn: Turn, event: dict) -> None:
    """Map graph events onto SSE names the page can tell apart."""

    kind = event.get("type")
    if kind == "user_message":
        turn.emit("user_message", {"text": clip_text(str(event.get("text") or ""))})
        return
    if kind == "thinking":
        turn.emit("thinking", {"text": clip_text(str(event.get("text") or ""))})
        return
    if kind == "tool_output":
        turn.emit(
            "tool_output",
            {
                "name": str(event.get("name") or ""),
                "text": clip_text(str(event.get("text") or "")),
            },
        )
        return
    if kind == "final":
        turn.emit("final", {"text": clip_text(str(event.get("text") or ""))})
        return
    if kind == "error":
        turn.had_error = True
        if not turn.stop_reason:
            turn.latest_step = FAILED
        turn.emit("error", {"error": clip_text(str(event.get("text") or event.get("detail") or "error"))})
        return
    if kind == "stop":
        reason = str(event.get("reason") or "")
        turn.stop_reason = reason
        if reason in {"cancelled", "canceled", "interrupted"}:
            turn.cancel_requested = True
            turn.latest_step = STOPPED
        elif reason == "loop_detected":
            turn.latest_step = FAILED
        return
    if kind == "usage":
        turn.emit(
            "usage",
            {
                "model": str(event.get("model") or ""),
                "input_tokens": int(event.get("input_tokens") or 0),
                "output_tokens": int(event.get("output_tokens") or 0),
                "total_input_tokens": int(event.get("total_input_tokens") or 0),
                "total_output_tokens": int(event.get("total_output_tokens") or 0),
                "calls": int(event.get("calls") or 0),
                "estimated": bool(event.get("estimated")),
            },
        )
        return
    if kind == "hook" and event.get("text"):
        turn.emit("hook", {"text": clip_text(str(event.get("text") or ""))})


def _tool_result(turn: Turn, name: str, output: str, is_error: bool) -> None:
    duration_ms = turn.record_tool_result(name)
    if is_error and "Path escapes workspace" in output:
        turn.path_error = output.splitlines()[0] if output else "Path escapes workspace"
    turn.emit(
        "tool_result",
        {
            "name": name,
            "output": clip_text(output),
            "is_error": is_error,
            "duration_ms": duration_ms,
        },
    )


def _ask_answer(decision: object) -> str:
    if isinstance(decision, dict):
        if str(decision.get("decision", "")).strip().lower() == "cancel":
            return "(user cancelled)"
        return str(decision.get("answer", ""))
    return str(decision or "")


def _approve_answer(decision: object) -> object:
    """Map the web payload to the CLI answer strings parse_decision understands.

    Tools receive the raw callback return and run it through parse_decision,
    which only knows "y"/"yes"/"allow"/"a"/"always". Handing it the POSTed
    dict would stringify to something unmatched and deny every approval.
    """

    if isinstance(decision, dict):
        action = str(decision.get("decision", "")).strip().lower()
        if action in {"a", "always"}:
            return "a"
        if action in {"s", "session"}:
            return "s"
        if action in {"y", "yes", "allow"}:
            return "y"
        return "n"
    return decision


def _approval_payload(turn: Turn, summary: object) -> dict:
    payload: dict = {
        "summary": clip_text(str(summary)),
        "tool": turn.tool_name,
    }
    reason = approval_reason(turn.tool_input, turn.user_request)
    if reason:
        payload["reason"] = reason
    changes = pending_changes(turn.tool_name, turn.tool_input, turn.cwd)
    if changes:
        payload["kind"] = "write"
        payload["changes"] = changes
    return payload


def _revise(turn: Turn, path: str, proposed: str, preview: str):
    from microcode.tools.registry import WriteDecision

    change = write_change(turn.cwd, path, proposed, preview)
    change = {**change, "diff": clip_text(str(change.get("diff") or ""))}
    payload: dict = {
        "kind": "write",
        "path": path,
        "proposed": clip_text(proposed),
        "summary": clip_text(f"Write {path}?\n{preview}"),
        "action": change.get("action", "modified"),
        "diff": change.get("diff", ""),
        "added": change.get("added", 0),
        "removed": change.get("removed", 0),
        "changes": [change],
        "tool": turn.tool_name,
    }
    reason = approval_reason(turn.tool_input, turn.user_request)
    if reason:
        payload["reason"] = reason
    decision = turn.wait_for_decision("approval_required", payload)
    if not isinstance(decision, dict):
        return WriteDecision(allow=False)
    action = str(decision.get("decision", "")).strip().lower()
    if action in {"a", "always"}:
        return WriteDecision(allow=True, remember=True)
    if action in {"s", "session"}:
        return WriteDecision(allow=True, session=True)
    if action in {"y", "yes", "allow"}:
        return WriteDecision(allow=True)
    if action == "edit":
        content = decision.get("content")
        if isinstance(content, str):
            return WriteDecision(allow=True, content=content)
        return WriteDecision(allow=False)
    return WriteDecision(allow=False)


async def iter_turn_events(turn: Turn) -> AsyncIterator[str]:
    """Replay the log, then wait until this turn emits more events or finishes."""

    cursor = 0
    waiter = asyncio.Event()
    turn.add_waiter(waiter)
    try:
        while True:
            with turn.lock:
                fresh = turn.events[cursor:]
                cursor = len(turn.events)
                finished = turn.finished.is_set()
            for name, payload in fresh:
                yield format_sse(name, payload)
            if finished:
                with turn.lock:
                    if cursor >= len(turn.events):
                        break
                continue
            waiter.clear()
            with turn.lock:
                pending = cursor < len(turn.events) or turn.finished.is_set()
            if pending:
                continue
            await waiter.wait()
    finally:
        turn.remove_waiter(waiter)
