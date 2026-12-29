from __future__ import annotations

import re
from datetime import date

from microcode.types import ChatMessage

_DATE_SUFFIX_RE = re.compile(r"\n\nCurrent date: \d{4}-\d{2}-\d{2} \([A-Za-z]+\)\Z")

_WEEKDAYS = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


def current_date() -> date:
    """Clock seam for tests."""

    return date.today()


def format_current_date(today: date | None = None) -> str:
    day = today if today is not None else current_date()
    weekday = _WEEKDAYS[day.weekday()]
    return f"Current date: {day.isoformat()} ({weekday})"


def strip_current_date(text: str) -> str:
    """Remove a synthetic trailing date paragraph from a request copy."""

    return _DATE_SUFFIX_RE.sub("", text)


def with_current_date(
    messages: list[ChatMessage],
    *,
    today: date | None = None,
) -> list[ChatMessage]:
    """Return a request copy with the local date appended to the last user row.

    The input list and its message dicts are never mutated; session history,
    SQLite, tape, events, and UI keep the original user text.
    """

    updated = list(messages)
    index = -1
    for position in range(len(updated) - 1, -1, -1):
        if updated[position].get("role") == "user":
            index = position
            break
    if index < 0:
        return updated
    target = dict(updated[index])
    text = str(target.get("content") or "")
    line = format_current_date(today)
    target["content"] = f"{text}\n\n{line}" if text else line
    updated[index] = target
    return updated
