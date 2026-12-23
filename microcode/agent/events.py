from __future__ import annotations

from typing import Any, Callable

from microcode.types import AgentEvent

EventHandler = Callable[[AgentEvent], None]


def emit_event(on_event: EventHandler | None, event: AgentEvent) -> None:
    """Send one event when a listener is attached."""

    if on_event is not None:
        on_event(event)


def thinking_text(blocks: list[dict[str, Any]] | None) -> str:
    """Join thinking blocks for display. Replay copies stay unchanged."""

    parts: list[str] = []
    for block in blocks or []:
        kind = block.get("type")
        if kind == "thinking":
            text = str(block.get("thinking") or "")
            if text:
                parts.append(text)
        elif kind == "redacted_thinking":
            parts.append("[redacted]")
    return "".join(parts)
