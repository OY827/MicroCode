from __future__ import annotations


def parse_command(text: str) -> tuple[str, str, bool]:
    """Return (name, args, is_command). Name is lowercase and has no leading slash."""

    stripped = text.strip()
    if not stripped.startswith("/"):
        return "", "", False
    body = stripped[1:]
    if not body:
        return "", "", True
    parts = body.split(None, 1)
    name = parts[0].lower()
    args = parts[1].strip() if len(parts) > 1 else ""
    return name, args, True
