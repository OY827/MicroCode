from __future__ import annotations

import difflib
from pathlib import Path

REASON_KEYS = ("reason", "why", "description", "prompt")
MAX_CHANGE_FILES = 50
DIFF_LINE_LIMIT = 120


def short_request_excerpt(text: str, limit: int = 80) -> str:
    """One-line excerpt used as the fallback approval reason."""

    collapsed = " ".join(str(text or "").split())
    if not collapsed:
        return ""
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: max(0, limit - 3)].rstrip() + "..."


def approval_reason(tool_input: object, request_text: str = "") -> str:
    """Prefer a reason supplied with the tool call, else the user's request."""

    if isinstance(tool_input, dict):
        for key in REASON_KEYS:
            value = tool_input.get(key)
            if isinstance(value, str) and value.strip():
                return short_request_excerpt(value, 160)
    return short_request_excerpt(request_text, 80)


def diff_counts(diff_text: str) -> tuple[int, int]:
    """Count added and removed lines in a unified diff (headers excluded)."""

    added = 0
    removed = 0
    for line in str(diff_text or "").splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def line_counts(before: str, after: str) -> tuple[int, int]:
    added = 0
    removed = 0
    matcher = difflib.SequenceMatcher(
        a=str(before or "").splitlines(),
        b=str(after or "").splitlines(),
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "insert":
            added += j2 - j1
        elif tag == "delete":
            removed += i2 - i1
        elif tag == "replace":
            removed += i2 - i1
            added += j2 - j1
    return added, removed


def _root(cwd: str) -> Path | None:
    if not str(cwd or "").strip():
        return None
    try:
        return Path(cwd).resolve()
    except OSError:
        return None


def _resolve_within(root: Path, raw_path: str) -> Path | None:
    if not str(raw_path or "").strip():
        return None
    candidate = Path(str(raw_path))
    target = candidate if candidate.is_absolute() else root / candidate
    try:
        resolved = target.resolve()
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None
    return resolved


def _relative(root: Path, target: Path) -> str:
    return target.resolve().relative_to(root).as_posix()


def _read_text(target: Path) -> str:
    if not target.is_file():
        return ""
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _change_entry(
    root: Path,
    target: Path,
    action: str,
    before: str,
    after: str,
) -> dict:
    from microcode.workspace.edit import render_unified_diff

    rel = _relative(root, target)
    diff = render_unified_diff(rel, before, after, max_lines=DIFF_LINE_LIMIT)
    added, removed = line_counts(before, after)
    return {
        "path": rel,
        "action": action,
        "diff": diff,
        "added": added,
        "removed": removed,
    }


def write_change(cwd: str, path: str, proposed: str, preview: str = "") -> dict:
    """Describe one pending file write: path, action, diff and +/- counts."""

    root = _root(cwd)
    target = _resolve_within(root, path) if root is not None else None
    if target is not None:
        existed = target.is_file()
        before = _read_text(target) if existed else ""
        diff = str(preview or "")
        if not diff:
            from microcode.workspace.edit import render_unified_diff

            diff = render_unified_diff(
                path,
                before,
                str(proposed or ""),
                max_lines=DIFF_LINE_LIMIT,
            )
        added, removed = line_counts(before, str(proposed or ""))
        return {
            "path": path,
            "action": "modified" if existed else "added",
            "diff": diff,
            "added": added,
            "removed": removed,
        }
    added, removed = diff_counts(preview)
    return {
        "path": path,
        "action": "modified",
        "diff": str(preview or ""),
        "added": added,
        "removed": removed,
    }


def pending_changes(tool_name: str, tool_input: object, cwd: str) -> list[dict]:
    """Per-file changes a pending batch file operation is about to make."""

    root = _root(cwd)
    if root is None or not isinstance(tool_input, dict) or not tool_name:
        return []
    name = str(tool_name)
    if name not in {"batch_copy", "batch_move", "batch_delete"}:
        return []
    changes: list[dict] = []
    try:
        if name in {"batch_copy", "batch_move"}:
            source = _resolve_within(root, str(tool_input.get("source") or ""))
            destination = _resolve_within(root, str(tool_input.get("destination") or ""))
            if source is None or destination is None or not source.exists():
                return []
            if source.is_file():
                content = _read_text(source)
                if name == "batch_copy":
                    old = _read_text(destination) if destination.exists() else ""
                    action = "modified" if destination.is_file() else "added"
                    changes.append(_change_entry(root, destination, action, old, content))
                else:
                    changes.append(_change_entry(root, source, "deleted", content, ""))
                    changes.append(_change_entry(root, destination, "added", "", content))
                return changes
            if source.is_dir():
                for child in sorted(source.rglob("*")):
                    if not child.is_file():
                        continue
                    if len(changes) >= MAX_CHANGE_FILES:
                        break
                    relative = child.relative_to(source)
                    destination_file = destination / relative
                    content = _read_text(child)
                    if name == "batch_copy":
                        old = _read_text(destination_file) if destination_file.exists() else ""
                        action = "modified" if destination_file.is_file() else "added"
                        changes.append(
                            _change_entry(root, destination_file, action, old, content)
                        )
                    else:
                        changes.append(_change_entry(root, child, "deleted", content, ""))
                        if len(changes) < MAX_CHANGE_FILES:
                            changes.append(
                                _change_entry(root, destination_file, "added", "", content)
                            )
                return changes
            return []
        if name == "batch_delete":
            target = _resolve_within(root, str(tool_input.get("path") or ""))
            if target is None or not target.exists():
                return []
            if target.is_file():
                changes.append(_change_entry(root, target, "deleted", _read_text(target), ""))
                return changes
            if target.is_dir():
                for child in sorted(target.rglob("*")):
                    if not child.is_file():
                        continue
                    if len(changes) >= MAX_CHANGE_FILES:
                        break
                    changes.append(
                        _change_entry(root, child, "deleted", _read_text(child), "")
                    )
                return changes
            return []
    except (OSError, ValueError):
        return []
    return changes
