from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from microcode.worktree.gitcmd import run_git

LOCAL_CONFIG_FILES = (
    ".microcode/permissions.local.yaml",
    ".microcode/hooks.local.yaml",
    ".microcode/mcp.json",
)
DEPENDENCY_DIRS = (".venv", "venv", "node_modules", "vendor")
_SKIP_INCLUDE_PREFIXES = (".git", ".microcode/worktrees")


def perform_post_creation_setup(repo_root: str | Path, wt_path: str | Path) -> list[str]:
    """Best-effort setup after a new worktree is created. Failures become warnings."""

    repo = Path(repo_root).resolve()
    worktree = Path(wt_path).resolve()
    warnings: list[str] = []
    _copy_local_configs(repo, worktree, warnings)
    _configure_hooks_path(repo, worktree, warnings)
    _link_dependency_dirs(repo, worktree, warnings)
    _copy_worktree_includes(repo, worktree, warnings)
    for item in warnings:
        print(item, file=sys.stderr)
    return warnings


def _copy_local_configs(repo: Path, worktree: Path, warnings: list[str]) -> None:
    for relative in LOCAL_CONFIG_FILES:
        source = repo / relative
        if not source.is_file():
            continue
        dest = worktree / relative
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
        except OSError as error:
            warnings.append(f"worktree setup: could not copy {relative}: {error}")


def _configure_hooks_path(repo: Path, worktree: Path, warnings: list[str]) -> None:
    try:
        chosen = _resolve_hooks_path(repo, worktree)
        enabled = run_git(["config", "extensions.worktreeConfig", "true"], repo)
        if enabled.returncode != 0:
            detail = (enabled.stderr or enabled.stdout or "unable to enable worktree config").strip()
            warnings.append(f"worktree setup: {detail}")
            return
        written = run_git(["config", "--worktree", "core.hooksPath", chosen], worktree)
        if written.returncode != 0:
            detail = (written.stderr or written.stdout or "unable to set core.hooksPath").strip()
            warnings.append(f"worktree setup: {detail}")
    except Exception as error:  # noqa: BLE001
        warnings.append(f"worktree setup: could not set core.hooksPath: {error}")


def _resolve_hooks_path(repo: Path, worktree: Path) -> str:
    husky = repo / ".husky"
    if husky.is_dir():
        local = worktree / ".husky"
        return str((local if local.is_dir() else husky).resolve())
    completed = run_git(["config", "--get", "core.hooksPath"], repo)
    custom = completed.stdout.strip() if completed.returncode == 0 else ""
    if custom:
        custom_path = Path(custom)
        if not custom_path.is_absolute():
            custom_path = (repo / custom_path).resolve()
        return str(custom_path)
    return str((repo / ".git" / "hooks").resolve())


def _link_dependency_dirs(repo: Path, worktree: Path, warnings: list[str]) -> None:
    for name in DEPENDENCY_DIRS:
        source = repo / name
        dest = worktree / name
        if not source.is_dir():
            continue
        if dest.exists() or dest.is_symlink():
            continue
        try:
            _link_directory(source, dest)
        except OSError as error:
            warnings.append(f"worktree setup: could not link {name}: {error}")


def _link_directory(source: Path, dest: Path) -> None:
    try:
        os.symlink(source, dest, target_is_directory=True)
        return
    except OSError as symlink_error:
        if os.name != "nt":
            raise symlink_error
        try:
            _windows_junction(source, dest)
            return
        except OSError as junction_error:
            raise OSError(f"symlink failed ({symlink_error}); junction failed ({junction_error})") from junction_error


def _windows_junction(source: Path, dest: Path) -> None:
    completed = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(dest), str(source)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "mklink /J failed").strip()
        raise OSError(detail)


def _copy_worktree_includes(repo: Path, worktree: Path, warnings: list[str]) -> None:
    include_file = repo / ".worktreeinclude"
    if not include_file.is_file():
        return
    try:
        patterns = include_file.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        warnings.append(f"worktree setup: could not read .worktreeinclude: {error}")
        return
    listed = run_git(
        ["ls-files", "--others", "--ignored", "--exclude-standard", "--directory"],
        repo,
    )
    if listed.returncode != 0:
        detail = (listed.stderr or listed.stdout or "git ls-files failed").strip()
        warnings.append(f"worktree setup: {detail}")
        return
    for raw in listed.stdout.splitlines():
        relative = raw.strip().replace("\\", "/").rstrip("/")
        if not relative or _should_skip_include(relative):
            continue
        source = repo / relative
        is_dir = source.is_dir()
        if not gitignore_match(relative, patterns, is_dir=is_dir):
            continue
        dest = worktree / relative
        try:
            if dest.exists() or dest.is_symlink():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            if is_dir:
                shutil.copytree(source, dest, symlinks=True)
            elif source.is_file() or source.is_symlink():
                shutil.copy2(source, dest, follow_symlinks=False)
        except OSError as error:
            warnings.append(f"worktree setup: could not copy included {relative}: {error}")


def _should_skip_include(relative: str) -> bool:
    normalized = relative.replace("\\", "/").strip("/")
    if normalized == ".git" or normalized.startswith(".git/"):
        return True
    return any(normalized == prefix or normalized.startswith(prefix + "/") for prefix in _SKIP_INCLUDE_PREFIXES)


def gitignore_match(relpath: str, patterns: list[str], *, is_dir: bool = False) -> bool:
    path = relpath.replace("\\", "/").strip("/")
    ignored = False
    for raw in patterns:
        parsed = _parse_gitignore_pattern(raw)
        if parsed is None:
            continue
        negate, _directory_only, regex = parsed
        candidates = [path]
        if is_dir:
            candidates.append(path + "/")
        if any(regex.search(item) for item in candidates):
            ignored = not negate
    return ignored


def _parse_gitignore_pattern(raw: str) -> tuple[bool, bool, re.Pattern[str]] | None:
    line = raw.rstrip("\n")
    if not line or line.lstrip().startswith("#"):
        return None
    if line.endswith("\\ "):
        stripped = line
    else:
        stripped = line.rstrip()
    if not stripped:
        return None
    negate = stripped.startswith("!")
    if negate:
        stripped = stripped[1:]
    if stripped.startswith("\\#") or stripped.startswith("\\!"):
        stripped = stripped[1:]
    directory_only = stripped.endswith("/")
    if directory_only:
        stripped = stripped[:-1]
    if not stripped:
        return None
    anchored = stripped.startswith("/")
    if anchored:
        stripped = stripped[1:]
    has_slash = "/" in stripped
    regex = _gitignore_to_regex(stripped, anchored=anchored or has_slash, directory_only=directory_only)
    return negate, directory_only, regex


def _gitignore_to_regex(pattern: str, *, anchored: bool, directory_only: bool) -> re.Pattern[str]:
    i = 0
    pieces: list[str] = []
    while i < len(pattern):
        char = pattern[i]
        if char == "*":
            if i + 1 < len(pattern) and pattern[i + 1] == "*":
                if i + 2 < len(pattern) and pattern[i + 2] == "/":
                    pieces.append("(?:.*/)?")
                    i += 3
                    continue
                pieces.append(".*")
                i += 2
                continue
            pieces.append("[^/]*")
            i += 1
            continue
        if char == "?":
            pieces.append("[^/]")
            i += 1
            continue
        if char == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                pieces.append(re.escape(char))
                i += 1
                continue
            pieces.append(pattern[i : end + 1])
            i = end + 1
            continue
        pieces.append(re.escape(char))
        i += 1
    body = "".join(pieces)
    if anchored:
        expr = f"^{body}"
    else:
        expr = f"^(?:.*/)?{body}"
    if directory_only:
        expr += "(?:/.*)?$"
    else:
        expr += "(?:/.*)?$"
    return re.compile(expr)
