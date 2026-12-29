from __future__ import annotations

import contextvars
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Iterator, Protocol, runtime_checkable

from langgraph.prebuilt import ToolRuntime

if TYPE_CHECKING:
    from microcode.session.checkpoint import WriteCheckpoint
    from microcode.session.jobs import JobStore
    from microcode.session.permissions import Kind, PermissionStore
    from microcode.session.todos import TodoStore
    from microcode.agent.tape import TurnTape
    from microcode.types import ModelAdapter


@dataclass(slots=True)
class ToolResult:
    ok: bool
    output: str


@runtime_checkable
class Tool(Protocol):
    """One callable tool: stable name, model-facing text, schema, and run()."""

    name: str
    description: str
    input_schema: dict[str, Any]

    def run(self, input_data: Any, context: ToolContext) -> ToolResult:
        """Validate is the caller's job; return a ToolResult for this invocation."""


@dataclass(slots=True)
class WriteDecision:
    """What to do with a proposed file write. content=None keeps the proposal."""

    allow: bool
    remember: bool = False
    session: bool = False
    content: str | None = None


def interpret_write_decision(decision: Any, proposed: str) -> tuple[str | None, str | None]:
    """Return (text to write, persist). None text means the write was rejected."""

    if isinstance(decision, WriteDecision):
        if not decision.allow:
            return None, None
        persist = "always" if decision.remember else "session" if decision.session else "once"
        return proposed if decision.content is None else decision.content, persist
    from microcode.session.permissions import parse_approval

    allowed, persist = parse_approval(decision)
    if not allowed:
        return None, None
    return proposed, persist


@dataclass(slots=True)
class ToolContext:
    """Runtime facts a tool needs: workspace root, preview, and optional approval."""

    cwd: str
    on_write_preview: Callable[[str, str], None] | None = None
    on_approve: Callable[[str], Any] | None = None
    on_revise_write: Callable[[str, str, str], Any] | None = None
    checkpoint: WriteCheckpoint | None = None
    permissions: PermissionStore | None = None
    todos: TodoStore | None = None
    jobs: JobStore | None = None
    on_ask_user: Callable[[str], str] | None = None
    model: ModelAdapter | None = None
    on_tool_start: Callable[[str, dict], None] | None = None
    on_tool_result: Callable[[str, str, bool], None] | None = None
    permission_mode: str = "ask"
    tape: TurnTape | None = None
    timeout_scope: Any = None
    cancel: Any = None
    on_tool_output: Callable[[str], None] | None = None
    permission_error: str | None = None
    control_cwd: str = ""

    def control_root(self) -> str:
        return str(self.control_cwd or self.cwd)

    def approve(
        self,
        summary: str,
        *,
        kind: Kind | None = None,
        key: str | None = None,
        tool: str | None = None,
    ) -> bool:
        """Return True when the user allows a write or command. None means auto-approve."""

        from microcode.session.permissions import (
            normalize_permission_mode,
            parse_approval,
            tool_subject,
        )
        from microcode.workspace.guard import is_safe_command

        self.permission_error = None
        decided = None
        if self.permissions is not None and key and (tool or kind):
            tool_name, subject = tool_subject(kind or "command", key, tool)
            decided = self.permissions.decide(tool_name, subject)
            if decided.error:
                self.permission_error = decided.error
                return False
            if decided.effect == "deny":
                self.permission_error = f"Permission denied by {decided.layer} rule"
                return False
        mode = normalize_permission_mode(self.permission_mode)
        if mode == "read":
            return False
        if decided is not None and decided.effect == "allow":
            return True
        if (tool or "") == "Bash" and is_safe_command(key or ""):
            return True
        if mode == "yes":
            return True
        if self.on_approve is None:
            return True
        from microcode.hooks.runtime import fire

        fire(
            "permission_request",
            cwd=self.control_root(),
            tool_name=tool or "",
            message=summary,
        )
        started = time.perf_counter()
        with self._timeout_wait():
            if self.cancel is not None:
                self.cancel.raise_if_cancelled()
            decision = self.on_approve(summary)
        self._record_wait("approval", started)
        if self.cancel is not None:
            self.cancel.raise_if_cancelled()
        allowed, persist = parse_approval(decision)
        if allowed and persist in {"session", "always"} and self.permissions is not None and key and (tool or kind):
            tool_name, subject = tool_subject(kind or "command", key, tool)
            self.permissions.remember(tool_name, subject, persist)
        return allowed

    def revise_write(
        self,
        path: str,
        proposed: str,
        preview: str,
        *,
        kind: Kind | None = None,
        key: str | None = None,
        tool: str | None = None,
    ) -> str | None:
        """Return the text to write, or None when the user rejects the change.

        A revise callback may replace proposed. Remembered allows and --yes / read
        mode skip the editor and keep the model's text.
        """

        from microcode.session.permissions import normalize_permission_mode, tool_subject

        self.permission_error = None
        decided = None
        if self.permissions is not None and key and (tool or kind):
            tool_name, subject = tool_subject(kind or "write", key, tool)
            decided = self.permissions.decide(tool_name, subject)
            if decided.error:
                self.permission_error = decided.error
                return None
            if decided.effect == "deny":
                self.permission_error = f"Permission denied by {decided.layer} rule"
                return None
        mode = normalize_permission_mode(self.permission_mode)
        if mode == "read":
            return None
        if decided is not None and decided.effect == "allow":
            return proposed
        if mode == "yes":
            return proposed
        from microcode.hooks.runtime import fire

        fire(
            "permission_request",
            cwd=self.control_root(),
            tool_name=tool or "",
            file_path=path,
            message=f"Write {path}?",
        )
        started = time.perf_counter()
        with self._timeout_wait():
            if self.cancel is not None:
                self.cancel.raise_if_cancelled()
            if self.on_revise_write is not None:
                decision = self.on_revise_write(path, proposed, preview)
            elif self.on_approve is None:
                return proposed
            else:
                decision = self.on_approve(f"Write {path}?\n{preview}")
        self._record_wait("approval", started)
        if self.cancel is not None:
            self.cancel.raise_if_cancelled()
        content, persist = interpret_write_decision(decision, proposed)
        if content is not None and persist in {"session", "always"} and self.permissions is not None and key and (tool or kind):
            tool_name, subject = tool_subject(kind or "write", key, tool)
            self.permissions.remember(tool_name, subject, persist)
        return content

    def reject_text(self, what: str) -> str:
        from microcode.session.permissions import normalize_permission_mode

        if self.permission_error:
            return self.permission_error
        if normalize_permission_mode(self.permission_mode) == "read":
            return f"Read-only mode: {what} blocked this session."
        return f"User rejected {what}"

    def ask(self, question: str) -> str | None:
        """Return the user's one-line answer, or None when nobody can be asked."""

        if self.on_ask_user is None:
            return None
        started = time.perf_counter()
        with self._timeout_wait():
            if self.cancel is not None:
                self.cancel.raise_if_cancelled()
            answer = self.on_ask_user(question)
        self._record_wait("ask", started)
        if self.cancel is not None:
            self.cancel.raise_if_cancelled()
        return answer

    @contextmanager
    def _timeout_wait(self) -> Iterator[None]:
        scope = self.timeout_scope
        if scope is not None:
            scope.begin_wait()
        try:
            yield
        finally:
            if scope is not None:
                scope.end_wait()

    def _record_wait(self, reason: str, started: float) -> None:
        if self.tape is None:
            return
        from microcode.agent.tape import elapsed_ms

        self.tape.record_wait(reason=reason, duration_ms=elapsed_ms(started))


Validator = Callable[[Any], Any]
Runner = Callable[[Any, ToolContext], ToolResult]
ConcurrencyPredicate = Callable[[Any], bool]


def _not_concurrency_safe(_input: Any) -> bool:
    """Default declaration: tools are serial unless they opt in."""

    return False


@dataclass(slots=True)
class ToolDefinition:
    """Concrete Tool used by tests, MCP wrappers, and adapters."""

    name: str
    description: str
    input_schema: dict[str, Any]
    validator: Validator
    run: Runner
    is_concurrency_safe: ConcurrencyPredicate = _not_concurrency_safe

    def __post_init__(self) -> None:
        if not callable(self.is_concurrency_safe):
            self.is_concurrency_safe = _not_concurrency_safe


def make_tool(
    *,
    name: str,
    description: str,
    input_schema: dict[str, Any],
    validator: Validator,
    run: Runner,
    is_concurrency_safe: ConcurrencyPredicate | None = None,
) -> ToolDefinition:
    """Build one built-in Tool from the existing validate/run pair."""

    return ToolDefinition(
        name=name,
        description=description,
        input_schema=input_schema,
        validator=validator,
        run=run,
        is_concurrency_safe=is_concurrency_safe or _not_concurrency_safe,
    )


def implements_tool(value: Any) -> bool:
    """Return True when value exposes the Tool contract."""

    if isinstance(value, ToolDefinition):
        return True
    name = getattr(value, "name", None)
    description = getattr(value, "description", None)
    schema = getattr(value, "input_schema", None)
    run = getattr(value, "run", None)
    return (
        isinstance(name, str)
        and bool(name)
        and isinstance(description, str)
        and isinstance(schema, dict)
        and callable(run)
    )


class LangChainToolAdapter:
    """Wrap a LangChain tool so it satisfies Tool until built-ins are converted."""

    def __init__(self, tool: Any) -> None:
        self._tool = tool
        self.name = str(tool.name)
        self.description = str(tool.description or tool.name)
        schema = getattr(tool, "args", None) or getattr(tool, "args_schema", None)
        if isinstance(schema, dict):
            self.input_schema = schema
        else:
            self.input_schema = {"type": "object", "properties": {}}

    def run(self, input_data: Any, context: ToolContext) -> ToolResult:
        registry = ToolRegistry([self._tool])
        return registry.execute(self.name, input_data if isinstance(input_data, dict) else {}, context)


def fields(**kwargs: Any) -> dict[str, Any]:
    """Drop missing optional arguments so validators can apply their own defaults."""

    return {key: value for key, value in kwargs.items() if value is not None}


DEFAULT_TOOL_TIMEOUT_SECONDS = 30.0
SUBAGENT_TIMEOUT_SECONDS = 120.0
TIMEOUT_GRACE_SECONDS = 5.0
MCP_INTERNAL_TIMEOUT_SECONDS = 60.0
INTERNAL_TIMEOUT_LIMITS = {
    "Bash": 120.0,
    "test_runner": 180.0,
    "await_job": 120.0,
    "git": 30.0,
    "web_fetch": 20.0,
    "web_search": 15.0,
}


def execution_timeout_seconds(name: str) -> float:
    """Return the execution-layer timeout for one tool call."""

    if name in {"task", "explore", "Agent"}:
        return float(SUBAGENT_TIMEOUT_SECONDS) + 3600.0
    if name.startswith("mcp_") or name.startswith("mcp__"):
        return float(MCP_INTERNAL_TIMEOUT_SECONDS) + float(TIMEOUT_GRACE_SECONDS)
    if name in INTERNAL_TIMEOUT_LIMITS:
        return float(INTERNAL_TIMEOUT_LIMITS[name]) + float(TIMEOUT_GRACE_SECONDS)
    return float(DEFAULT_TOOL_TIMEOUT_SECONDS)


def timeout_message(name: str, seconds: float) -> str:
    """Stable timeout text. Only the tool name and limit are included."""

    rounded = round(float(seconds), 3)
    shown = str(int(rounded)) if rounded.is_integer() else str(rounded)
    return f"{name} timed out after {shown} seconds."


class TimeoutClock:
    """One call's execution clock. Wait time is excluded from elapsed."""

    def __init__(self, limit: float) -> None:
        self.limit = limit
        self._lock = threading.Lock()
        self._started = time.perf_counter()
        self._waited = 0.0
        self._wait_started: float | None = None

    def begin_wait(self) -> None:
        with self._lock:
            if self._wait_started is None:
                self._wait_started = time.perf_counter()

    def end_wait(self) -> None:
        with self._lock:
            if self._wait_started is not None:
                self._waited += time.perf_counter() - self._wait_started
                self._wait_started = None

    def expired(self) -> bool:
        with self._lock:
            now = time.perf_counter()
            waiting = 0.0 if self._wait_started is None else now - self._wait_started
            elapsed = now - self._started - self._waited - waiting
            return elapsed >= self.limit


class TimeoutScope:
    """Clock stack shared by a parent tool call and nested sub-agent calls."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._clocks: list[TimeoutClock] = []

    def push(self, limit: float) -> TimeoutClock:
        clock = TimeoutClock(limit)
        with self._lock:
            self._clocks.append(clock)
        return clock

    def pop(self, clock: TimeoutClock) -> None:
        with self._lock:
            if clock in self._clocks:
                self._clocks.remove(clock)

    def begin_wait(self) -> None:
        with self._lock:
            clocks = list(self._clocks)
        for clock in clocks:
            clock.begin_wait()

    def end_wait(self) -> None:
        with self._lock:
            clocks = list(self._clocks)
        for clock in clocks:
            clock.end_wait()


def _ensure_timeout_scope(context: Any) -> TimeoutScope | None:
    if context is None:
        return None
    scope = getattr(context, "timeout_scope", None)
    if isinstance(scope, TimeoutScope):
        return scope
    scope = TimeoutScope()
    try:
        context.timeout_scope = scope
    except Exception:
        return None
    return scope


def _run_with_timeout(
    name: str,
    seconds: float,
    clock: TimeoutClock,
    body: Callable[[], str],
    cancel: Any = None,
) -> str:
    from langchain_core.tools import ToolException
    from microcode.agent.cancel import TurnCancelled

    box: dict[str, Any] = {}

    def worker() -> None:
        try:
            box["value"] = body()
        except BaseException as error:  # noqa: BLE001
            box["error"] = error

    thread = threading.Thread(target=contextvars.copy_context().run, args=(worker,), daemon=True)
    thread.start()
    while thread.is_alive():
        if cancel is not None and cancel.is_cancelled():
            raise TurnCancelled()
        if clock.expired():
            raise ToolException(timeout_message(name, seconds))
        thread.join(0.02)
    if "error" in box:
        raise box["error"]
    return str(box.get("value", ""))


def call_tool(
    name: str,
    raw: dict[str, Any],
    validate: Validator,
    run: Runner,
    context: ToolContext,
) -> str:
    """Run a tool body. Expected failures raise ToolException for ToolNode."""

    from langchain_core.tools import ToolException

    def body() -> str:
        try:
            parsed = validate(raw)
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as error:
            raise ToolException(f"{name} error: {error}") from error
        try:
            result = run(parsed, context)
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as error:
            from microcode.agent.cancel import TurnCancelled

            if isinstance(error, TurnCancelled):
                raise
            raise ToolException(f"{name} error: {error}") from error
        if not result.ok:
            raise ToolException(result.output)
        return result.output

    timeout = execution_timeout_seconds(name)
    scope = _ensure_timeout_scope(context)
    clock = scope.push(timeout) if scope is not None else None
    cancel = getattr(context, "cancel", None)
    try:
        if clock is None:
            from microcode.agent.cancel import run_cancellable

            return run_cancellable(cancel, body)
        return _run_with_timeout(name, timeout, clock, body, cancel=cancel)
    finally:
        if scope is not None and clock is not None:
            scope.pop(clock)


def _tool_error_message(error: Exception) -> str:
    from langgraph.prebuilt.tool_node import ToolInvocationError

    if isinstance(error, ToolInvocationError):
        return error.message
    return str(error)


def definition_to_tool(definition: ToolDefinition):
    """Wrap a ToolDefinition so ToolNode can inject ToolRuntime."""

    return tool_to_langchain(definition)


def tool_to_langchain(tool_impl: Any):
    """Wrap a Tool so ToolNode can inject ToolRuntime."""

    from langchain_core.tools import tool

    validator = getattr(tool_impl, "validator", None)
    if not callable(validator):
        validator = lambda value: value

    def runner(runtime: ToolRuntime, **kwargs: Any) -> str:
        return call_tool(
            tool_impl.name,
            fields(**kwargs),
            validator,
            tool_impl.run,
            runtime.context,
        )

    runner.__name__ = tool_impl.name
    runner.__doc__ = tool_impl.description
    schema = tool_impl.input_schema or {"type": "object", "properties": {}}
    wrapped = tool(tool_impl.name, args_schema=schema, description=tool_impl.description)(runner)
    predicate = getattr(tool_impl, "is_concurrency_safe", None)
    if not callable(predicate):
        predicate = getattr(tool_impl, "_microcode_is_concurrency_safe", None)
    if not callable(predicate):
        predicate = _not_concurrency_safe
    for attribute in ("_microcode_is_concurrency_safe", "is_concurrency_safe"):
        try:
            setattr(wrapped, attribute, predicate)
        except Exception:  # noqa: BLE001 - fall back to default False when the adapter is immutable
            pass
    return wrapped


class ToolRegistry:
    def __init__(self, tools: list[Any]) -> None:
        self._tools: dict[str, Any] = {}
        self._node: Any = None
        self.mcp_catalog: Any = None
        self.cwd: str = ""
        self.team_role: str = "lead"
        for tool in tools:
            self.add(tool)

    def add(self, tool: Any) -> None:
        if isinstance(tool, LangChainToolAdapter):
            tool = tool._tool
        if not implements_tool(tool):
            raise TypeError(f"Tool registry rejected object: {type(tool).__name__}")
        wrapped = tool_to_langchain(tool)
        self._tools[wrapped.name] = wrapped
        self._node = None

    def invalidate(self) -> None:
        self._node = None

    def undiscovered_mcp_names(self) -> list[str]:
        catalog = self.mcp_catalog
        if catalog is None:
            return []
        return list(catalog.undiscovered_names())

    def _refresh_agent_schema(self) -> None:
        cwd = str(getattr(self, "cwd", "") or "")
        if not cwd or "Agent" not in self._tools:
            return
        from microcode.tools.agent_tool import refresh_agent_tool

        refresh_agent_tool(self, cwd)

    def _send_message_hidden(self) -> bool:
        if "SendMessage" not in self._tools:
            return False
        if str(getattr(self, "team_role", "lead") or "lead") == "teammate":
            return False
        cwd = str(getattr(self, "cwd", "") or "")
        if not cwd:
            return True
        from microcode.teams.manager import get_team_manager

        return not get_team_manager(cwd).has_active_team()

    def _coordinator_hides(self, name: str) -> bool:
        if str(getattr(self, "team_role", "lead") or "lead") == "teammate":
            return False
        cwd = str(getattr(self, "cwd", "") or "")
        if not cwd:
            return False
        from microcode.teams.coordinator import WRITE_TOOLS, coordinator_active

        return coordinator_active(cwd) and name in WRITE_TOOLS

    def list(self) -> list[Any]:
        self._refresh_agent_schema()
        catalog = self.mcp_catalog
        hide_send = self._send_message_hidden()
        visible = []
        for tool in self._tools.values():
            if catalog is not None and catalog.is_hidden(tool.name):
                continue
            if hide_send and tool.name == "SendMessage":
                continue
            if self._coordinator_hides(tool.name):
                continue
            visible.append(tool)
        return visible

    def find(self, name: str) -> Any | None:
        if name == "Agent":
            self._refresh_agent_schema()
        catalog = self.mcp_catalog
        if catalog is not None and catalog.is_hidden(name):
            return None
        if name == "SendMessage" and self._send_message_hidden():
            return None
        if self._coordinator_hides(name):
            return None
        return self._tools.get(name)

    def is_concurrency_safe(self, name: str, input_data: Any = None) -> bool:
        """Return the tool's concurrency declaration for one call. Unknown tools are unsafe."""

        if name == "Agent":
            self._refresh_agent_schema()
        tool = self._tools.get(name)
        if tool is None:
            return False
        predicate = getattr(tool, "_microcode_is_concurrency_safe", None)
        if not callable(predicate):
            predicate = getattr(tool, "is_concurrency_safe", None)
        if not callable(predicate):
            return False
        payload = input_data if isinstance(input_data, dict) else {}
        try:
            return bool(predicate(payload))
        except Exception:  # noqa: BLE001 - a broken declaration stays serial
            return False

    def node(self) -> Any:
        """LangGraph node that executes this registry and injects ToolRuntime."""

        hide_send = self._send_message_hidden()
        hide_writes = self._coordinator_hides("write_file")
        if (
            self._node is None
            or getattr(self, "_cached_hide_send", None) != hide_send
            or getattr(self, "_cached_hide_writes", None) != hide_writes
        ):
            from langgraph.prebuilt import ToolNode

            self._cached_hide_send = hide_send
            self._cached_hide_writes = hide_writes
            self._node = ToolNode(self.list(), handle_tool_errors=_tool_error_message)
        return self._node

    def execute(self, tool_name: str, input_data: Any, context: ToolContext) -> ToolResult:
        if getattr(context, "cwd", None):
            root = context.control_root() if hasattr(context, "control_root") else context.cwd
            self.cwd = str(root)
        catalog = self.mcp_catalog
        if catalog is not None and catalog.is_hidden(tool_name):
            if catalog.is_mcp_tool(tool_name):
                return ToolResult(
                    ok=False,
                    output=(
                        f"MCP tool {tool_name} is not discovered. "
                        f"Call ToolSearch with query 'select:{tool_name}' first."
                    ),
                )
            return ToolResult(
                ok=False,
                output=(
                    f"{tool_name} is not discovered. "
                    f"Call ToolSearch with query 'select:{tool_name}' first."
                ),
            )
        tool = self.find(tool_name)
        if tool is None:
            return ToolResult(ok=False, output=f"Unknown tool: {tool_name}")
        args = input_data if isinstance(input_data, dict) else {}
        try:
            message = _invoke_tool(self.node(), tool_name, args, context)
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception as error:
            return ToolResult(ok=False, output=f"{tool_name} error: {error}")
        failed = getattr(message, "status", None) == "error"
        return ToolResult(ok=not failed, output=_text(message))


def _invoke_tool(node: Any, tool_name: str, args: dict[str, Any], context: ToolContext) -> Any:
    from langchain_core.messages import AIMessage
    from langgraph.runtime import Runtime

    message = AIMessage(
        content="",
        tool_calls=[{"name": tool_name, "args": args, "id": "1", "type": "tool_call"}],
    )
    config = {"configurable": {"__pregel_runtime": Runtime(context=context)}}
    result = _invoke_quietly(node, {"messages": [message]}, config)
    return result["messages"][-1]


def _invoke_quietly(node: Any, state: dict[str, Any], config: dict[str, Any]) -> Any:
    """ToolRuntime's context field is typed loosely, so pydantic warns on every call."""

    import warnings

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Pydantic serializer warnings")
        return node.invoke(state, config)


def _text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    return str(content)
