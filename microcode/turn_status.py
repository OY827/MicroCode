"""User-visible status words shared by the web UI, TUI, and CLI."""

from __future__ import annotations

from microcode.agent.loop_guard import LOOP_DETECTED_LABEL

IDLE = "Idle"
WORKING = "Working"
WAITING = "Waiting"
STOPPED = "Stopped"
FAILED = "Failed"
DONE = "Done"

TOOL_RUNNING = "Running"
TOOL_DONE = "Done"
TOOL_FAILED = "Failed"
TOOL_STOPPED = "Stopped"
TOOL_WAITING = "Waiting"

ACTIVE_STATES = frozenset({WORKING, WAITING})
FINAL_STATES = frozenset({IDLE, STOPPED, FAILED, DONE})


def status_from_stop_reason(reason: str | None, *, error: bool = False) -> str:
    """Map an internal stop reason onto the public state word."""

    text = str(reason or "").strip().lower()
    if text in {"cancelled", "canceled", "interrupted", "stopped"}:
        return STOPPED
    if error or text in {"error", "api_error", "max_steps", "loop_detected"}:
        return FAILED
    return DONE


def reason_label(reason: str | None, *, error: bool = False) -> str:
    """Human wording for why a turn ended. Never says `cancelled`."""

    text = str(reason or "").strip().lower()
    if text in {"cancelled", "canceled", "interrupted", "stopped"}:
        return "Stopped by user"
    if text == "max_steps":
        return "Reached max steps"
    if text == "loop_detected":
        return LOOP_DETECTED_LABEL
    if error or text in {"error", "api_error"}:
        return "Ended with an error"
    if not text or text in {"no_tool_calls", "end_turn", "stop"}:
        return "Completed"
    return text.replace("_", " ")


def format_duration(ms: int | float | None) -> str:
    """Short duration: `12s` below one minute, `1m 12s` from one minute on."""

    total = max(0, int(round(float(ms or 0) / 1000)))
    if total < 60:
        return f"{total}s"
    minutes, seconds = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m {seconds}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m {seconds}s"
