from __future__ import annotations

import sys
import time
from pathlib import Path

from microcode.worktree.changes import has_uncommitted_effective_changes, has_unpushed_commits
from microcode.worktree.gitcmd import is_git_repo, run_git
from microcode.worktree.models import Worktree, WorktreeError
from microcode.worktree.slug import flatten_slug, is_ephemeral_name

REMOVE_RETRY_SECONDS = 0.1
REMOVE_ATTEMPTS = 3
STALE_SECONDS = 24 * 60 * 60


def remove_worktree(repo_root: str, worktree: Worktree) -> None:
    last_error = ""
    for attempt in range(REMOVE_ATTEMPTS):
        removed = run_git(["worktree", "remove", "--force", worktree.path], repo_root)
        if removed.returncode == 0:
            break
        last_error = (removed.stderr or removed.stdout or "git worktree remove failed").strip()
        time.sleep(REMOVE_RETRY_SECONDS * (attempt + 1))
    else:
        raise WorktreeError(last_error or "git worktree remove failed")
    time.sleep(REMOVE_RETRY_SECONDS)
    branch_error = ""
    for attempt in range(REMOVE_ATTEMPTS):
        deleted = run_git(["branch", "-D", worktree.branch], repo_root)
        if deleted.returncode == 0:
            return
        branch_error = (deleted.stderr or deleted.stdout or "git branch -D failed").strip()
        if "not found" in branch_error.lower():
            return
        time.sleep(REMOVE_RETRY_SECONDS * (attempt + 1))
    raise WorktreeError(branch_error or "git branch -D failed")


def cleanup_stale_worktrees(repo_root: str | Path, *, now: float | None = None) -> list[str]:
    """Remove stale ephemeral worktrees once. Fail closed and keep going on errors."""

    root = Path(repo_root).resolve()
    warnings: list[str] = []
    if not is_git_repo(root):
        return warnings
    from microcode.worktree.manager import get_manager, worktree_root

    manager = get_manager(root)
    folder = worktree_root(root)
    if not folder.is_dir():
        return warnings
    cutoff = (time.time() if now is None else now) - STALE_SECONDS
    for path in sorted(folder.iterdir()):
        if not path.is_dir():
            continue
        name = path.name
        if not is_ephemeral_name(name):
            continue
        if name in manager.in_use:
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError as error:
            warnings.append(f"worktree cleanup: could not stat {name}: {error}")
            continue
        if mtime > cutoff:
            continue
        head = manager.read_worktree_head_sha(str(path))
        if head is None:
            warnings.append(f"worktree cleanup: could not read HEAD for {name}")
            continue
        try:
            if _stale_has_changes(str(path), str(root), head) or has_unpushed_commits(str(path), str(root)):
                continue
            worktree = Worktree(
                name=name,
                path=str(path.resolve()),
                branch=f"worktree-{flatten_slug(name)}",
                based_on="HEAD",
                head_commit=head,
            )
            remove_worktree(str(root), worktree)
            manager.active.pop(name, None)
        except Exception as error:  # noqa: BLE001
            warning = f"worktree cleanup: kept {name}: {error}"
            warnings.append(warning)
            print(warning, file=sys.stderr)
    for item in warnings:
        if not item.startswith("worktree cleanup: kept"):
            print(item, file=sys.stderr)
    return warnings


def _stale_has_changes(wt_path: str, repo_root: str, head: str) -> bool:
    status = run_git(["status", "--porcelain"], wt_path)
    if status.returncode != 0:
        return True
    if has_uncommitted_effective_changes(wt_path):
        return True
    repo_head = run_git(["rev-parse", "HEAD"], repo_root)
    if repo_head.returncode != 0:
        return True
    counted = run_git(["rev-list", "--count", f"{repo_head.stdout.strip()}..{head}"], wt_path)
    if counted.returncode != 0:
        return True
    try:
        return int((counted.stdout or "0").strip() or "0") > 0
    except ValueError:
        return True
