from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

_TURN: ContextVar[dict[str, Any] | None] = ContextVar("microcode_agent_turn", default=None)


@contextmanager
def turn_scope(**values: Any) -> Iterator[None]:
    """Temporarily extend the current turn bindings, restoring the previous state."""

    token = _TURN.set({**(_TURN.get() or {}), **values})
    try:
        yield
    finally:
        _TURN.reset(token)


def bind_turn(**values: Any) -> None:
    current = dict(_TURN.get() or {})
    current.update(values)
    _TURN.set(current)


def current_turn() -> dict[str, Any]:
    return dict(_TURN.get() or {})


def clear_turn() -> None:
    _TURN.set(None)
