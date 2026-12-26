from __future__ import annotations

import re

MAX_SLUG_LENGTH = 64
_SEGMENT_RE = re.compile(r"^[a-zA-Z0-9._-]+$")
EPHEMERAL_NAME_RE = re.compile(r"^agent-[0-9a-f]{8}$")


def validate_slug(name: str) -> str | None:
    text = str(name or "")
    if not text:
        return "name cannot be empty"
    if len(text) > MAX_SLUG_LENGTH:
        return "name too long"
    for segment in text.split("/"):
        if not segment:
            return "name contains empty segment"
        if segment in {".", ".."}:
            return "name must not contain '.' or '..'"
        if not _SEGMENT_RE.match(segment):
            return f"invalid segment: {segment!r}"
    return None


def flatten_slug(name: str) -> str:
    return str(name).replace("/", "+")


def is_ephemeral_name(name: str) -> bool:
    return bool(EPHEMERAL_NAME_RE.match(str(name or "")))
