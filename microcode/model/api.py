from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any


def iter_sse_or_json(response: Any) -> Iterator[dict[str, Any]]:
    """Read a urllib-style response as SSE events, or one JSON object."""

    first = response.readline()
    if not first:
        return
    first_text = first.decode("utf-8", errors="replace")
    if first_text.lstrip().startswith("{"):
        rest = response.read()
        rest_text = rest.decode("utf-8", errors="replace") if isinstance(rest, bytes) else str(rest)
        data = _decode_json((first_text + rest_text).encode("utf-8"))
        if data:
            yield data
        return
    yield from iter_sse_events(_line_source(response, first_text))


def iter_sse_events(lines: Iterator[str]) -> Iterator[dict[str, Any]]:
    """Parse Server-Sent Events. Ignores event names; uses JSON data objects."""

    data_lines: list[str] = []
    for raw_line in lines:
        line = raw_line.rstrip("\r")
        if line == "":
            event = _sse_data_event(data_lines)
            data_lines = []
            if event is not None:
                yield event
            continue
        if line.startswith(":") or line.startswith("event:") or line.startswith("id:") or line.startswith("retry:"):
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    event = _sse_data_event(data_lines)
    if event is not None:
        yield event


def _line_source(response: Any, first_text: str) -> Iterator[str]:
    yield first_text.rstrip("\r\n")
    while True:
        raw = response.readline()
        if not raw:
            break
        yield raw.decode("utf-8", errors="replace").rstrip("\r\n")


def _sse_data_event(data_lines: list[str]) -> dict[str, Any] | None:
    if not data_lines:
        return None
    payload = "\n".join(data_lines).strip()
    if not payload or payload == "[DONE]":
        return None
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _decode_json(raw: bytes) -> dict[str, Any]:
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return {"error": {"message": text}}
    return parsed if isinstance(parsed, dict) else {"error": {"message": text}}
