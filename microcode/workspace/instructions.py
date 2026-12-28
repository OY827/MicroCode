from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

INSTRUCTION_NAME = "MICROCODE.md"
MAX_INCLUDE_DEPTH = 5
BINARY_SNIFF_BYTES = 512

_CACHE: dict[tuple[str, str], str] = {}

WARN_DEPTH = "microcode: include depth limit reached"
WARN_CYCLE = "microcode: include cycle detected"
WARN_ESCAPE = "microcode: include escapes root"
WARN_BINARY = "microcode: binary include skipped"


def user_microcode_root() -> Path:
    """User-level config root. `MICROCODE_HOME` overrides `~/.microcode`."""

    override = (os.environ.get("MICROCODE_HOME") or "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".microcode"


def _warning(message: str, path: Path | str) -> str:
    return f"<!-- {message}: {path} -->"


def _include_target(line: str) -> str | None:
    """Return the include path when the whole stripped line is `@include <path>`."""

    stripped = line.strip()
    if not stripped.startswith("@include "):
        return None
    target = stripped[len("@include ") :].strip()
    if not target or any(char.isspace() for char in target):
        return None
    return target


def _read_text(path: Path) -> tuple[str | None, bool]:
    """Read a text include once. Returns (text, is_binary); None means unreadable."""

    try:
        data = path.read_bytes()
    except OSError:
        return None, False
    if b"\x00" in data[:BINARY_SNIFF_BYTES]:
        return None, True
    try:
        return data.decode("utf-8"), False
    except UnicodeDecodeError:
        return None, False


def _resolve_include(base_dir: Path, relative: str) -> Path:
    target = Path(relative)
    if not target.is_absolute():
        target = base_dir / target
    try:
        return target.resolve()
    except OSError:
        return target.absolute()


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _read_include_batch(paths: list[Path]) -> dict[Path, tuple[str | None, bool]]:
    if not paths:
        return {}
    if len(paths) == 1:
        return {paths[0]: _read_text(paths[0])}
    workers = min(8, len(paths))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(_read_text, paths))
    return dict(zip(paths, results))


def _expand_text(
    text: str,
    *,
    base_dir: Path,
    boundary: Path,
    level: int,
    visited: set[Path],
) -> list[str]:
    # (kind, raw_line, target, resolved_or_warning)
    entries: list[tuple[str, str, str, object]] = []
    pending: list[Path] = []
    pending_seen: set[Path] = set()
    for raw_line in text.splitlines():
        target = _include_target(raw_line)
        if target is None:
            entries.append(("text", raw_line, "", None))
            continue
        resolved = _resolve_include(base_dir, target)
        if not _is_within(resolved, boundary):
            entries.append(("warn", raw_line, WARN_ESCAPE, target))
            continue
        if level + 1 > MAX_INCLUDE_DEPTH:
            entries.append(("warn", raw_line, WARN_DEPTH, target))
            continue
        entries.append(("include", raw_line, target, resolved))
        if resolved not in pending_seen and resolved not in visited:
            pending_seen.add(resolved)
            pending.append(resolved)
    read_results = _read_include_batch(pending)
    lines: list[str] = []
    for kind, raw_line, target, payload in entries:
        if kind == "text":
            lines.append(raw_line)
            continue
        if kind == "warn":
            lines.append(raw_line)
            lines.append(_warning(target, str(payload)))
            continue
        resolved = payload
        assert isinstance(resolved, Path)
        if resolved in visited:
            lines.append(raw_line)
            lines.append(_warning(WARN_CYCLE, target))
            continue
        included_text, is_binary = read_results.get(resolved, (None, False))
        if is_binary:
            lines.append(_warning(WARN_BINARY, target))
            continue
        if included_text is None:
            # Missing and unreadable includes are silently skipped.
            continue
        visited.add(resolved)
        lines.extend(
            _expand_text(
                included_text,
                base_dir=resolved.parent,
                boundary=boundary,
                level=level + 1,
                visited=visited,
            )
        )
    return lines


def _load_layer(path: Path, *, boundary: Path) -> str:
    text, is_binary = _read_text(path)
    if text is None or is_binary:
        return ""
    resolved = path.resolve()
    lines = _expand_text(
        text,
        base_dir=resolved.parent,
        boundary=boundary,
        level=1,
        visited={resolved},
    )
    return "\n".join(lines).strip()


def _cache_key(workspace: str | Path, user_root: str | Path | None) -> tuple[str, str]:
    root = Path(workspace).expanduser().resolve()
    user = (
        Path(user_root).expanduser().resolve()
        if user_root is not None
        else user_microcode_root().resolve()
    )
    return (str(root), str(user))


def load_instructions(
    workspace: str | Path,
    *,
    user_root: str | Path | None = None,
    refresh: bool = False,
) -> str:
    """Load and cache the three MICROCODE.md layers plus their `@include` files."""

    try:
        key = _cache_key(workspace, user_root)
    except OSError:
        return ""
    if not refresh and key in _CACHE:
        return _CACHE[key]
    project_root = Path(key[0])
    user_base = Path(key[1])
    layers: list[str] = []
    try:
        for path, boundary in (
            (project_root / INSTRUCTION_NAME, project_root),
            (project_root / ".microcode" / INSTRUCTION_NAME, project_root),
            (user_base / INSTRUCTION_NAME, user_base),
        ):
            try:
                chunk = _load_layer(path, boundary=boundary)
            except Exception:  # noqa: BLE001 - instructions degrade to empty
                chunk = ""
            if chunk.strip():
                layers.append(chunk.strip())
    except Exception:  # noqa: BLE001
        layers = []
    text = "\n\n".join(layers).strip()
    _CACHE[key] = text
    return text


def clear_instruction_cache(workspace: str | Path | None = None) -> None:
    if workspace is None:
        _CACHE.clear()
        return
    root = str(Path(workspace).expanduser().resolve())
    for key in list(_CACHE):
        if key[0] == root:
            _CACHE.pop(key, None)
