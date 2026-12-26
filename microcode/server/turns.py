"""Run one user turn on the server event loop and keep an SSE log."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from microcode.app.main import SYSTEM_PROMPT
from microcode.app.repl import apply_local_command, arun_user_turn, handle_local_command
from microcode.app.shortcuts import execute_tool_shortcut, parse_tool_shortcut
from microcode.commands import unknown_slash_command as resolve_unknown_slash
from microcode.model.mock import MockModelAdapter
from microcode.model.usage import UsageLedger
from microcode.session.store import Session, SessionStore
from microcode.tools import create_default_tool_registry
from microcode.workspace.mcp import attach_mcp_tools

SSE_TEXT_LIMIT = 32 * 1024
# Finished turns stay this long so a disconnected client can still drain the
# event log; then start_turn sweeps them out of app.state.turns.
FINISHED_TURN_TTL = 300.0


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
    # Local commands that also mutate history (/compact, /init, /memory add)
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

    def emit(self, name: str, payload: dict) -> None:
        with self.lock:
            self.events.append((name, payload))
        self._notify()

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
        self.emit(name, payload)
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
            return True

    def cancel(self) -> bool:
        """Cancel this turn while it is still running. False means it already ended."""

        if self.finished.is_set():
            return False
        token = self.cancel_token
        if token is not None:
            token.cancel()
        self.deliver({"decision": "cancel"})
        self.decision_event.set()
        self.emit("cancelled", {"turn_id": self.id})
        return True

    def public(self) -> dict:
        """State a reconnected browser needs to re-attach to this turn."""

        with self.lock:
            pending = dict(self.pending) if self.pending is not None else None
        return {"id": self.id, "pending": pending}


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


async def _arun_turn(app, session: Session, text: str, turn: Turn) -> None:
    message_count = 0
    try:
        tools = create_default_tool_registry(app.state.cwd)
        bundle = getattr(app.state, "mcp", None)
        if bundle is not None:
            attach_mcp_tools(tools, bundle)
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
        turn.emit("error", {"error": type(error).__name__})
    except BaseException as error:
        from microcode.agent.cancel import TurnCancelled

        if not isinstance(error, TurnCancelled):
            raise
        turn.stop_reason = "cancelled"
    finally:
        with app.state.turn_lock:
            if app.state.active_turns.get(session.id) == turn.id:
                del app.state.active_turns[session.id]
        turn.finished_at = time.monotonic()
        turn.emit(
            "done",
            {
                "turn_id": turn.id,
                "message_count": message_count,
                "reload": turn.reload_messages,
                "keep_events": turn.keep_events,
                "stop_reason": turn.stop_reason,
                "session_id": turn.next_session_id or session.id,
            },
        )
        turn.finished.set()
        turn._notify()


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
        on_tool_start=lambda name, tool_input: turn.emit(
            "tool_start",
            {"name": name, "input": tool_input},
        ),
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
                {"summary": clip_text(str(summary))},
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
        turn.emit("error", {"error": shortcut})
        return len(session.messages)
    if shortcut is not None:
        turn.reload_messages = False
        turn.emit("tool_start", {"name": shortcut.tool_name, "input": shortcut.input_data})
        try:
            result = execute_tool_shortcut(
                shortcut,
                tools=tools,
                cwd=app.state.cwd,
                on_approve=lambda summary: _approve_answer(
                    turn.wait_for_decision(
                        "approval_required",
                        {"summary": clip_text(str(summary))},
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
        turn.emit("error", {"error": clip_text(str(event.get("text") or event.get("detail") or "error"))})
        return
    if kind == "stop":
        turn.stop_reason = str(event.get("reason") or "")
        return
    if kind == "hook" and event.get("text"):
        turn.emit("hook", {"text": clip_text(str(event.get("text") or ""))})


def _tool_result(turn: Turn, name: str, output: str, is_error: bool) -> None:
    if is_error and "Path escapes workspace" in output:
        turn.path_error = output.splitlines()[0] if output else "Path escapes workspace"
    turn.emit(
        "tool_result",
        {
            "name": name,
            "output": clip_text(output),
            "is_error": is_error,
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


def _revise(turn: Turn, path: str, proposed: str, preview: str):
    from microcode.tools.registry import WriteDecision

    decision = turn.wait_for_decision(
        "approval_required",
        {
            "kind": "write",
            "path": path,
            "proposed": clip_text(proposed),
            "summary": clip_text(f"Write {path}?\n{preview}"),
        },
    )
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
