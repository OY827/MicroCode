from __future__ import annotations

from contextvars import ContextVar
from typing import Any

_TURN: ContextVar[dict[str, Any] | None] = ContextVar("microcode_agent_turn", default=None)


def bind_turn(**values: Any) -> None:
    current = dict(_TURN.get() or {})
    current.update(values)
    _TURN.set(current)


def current_turn() -> dict[str, Any]:
    return dict(_TURN.get() or {})


def clear_turn() -> None:
    _TURN.set(None)
