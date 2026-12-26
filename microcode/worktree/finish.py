from __future__ import annotations

from microcode.worktree.changes import (
    EXCLUDED_COMMIT_PATHS,
    LINKED_DIRS,
    count_worktree_changes,
    has_uncommitted_effective_changes,
    ignored_setup_path,
)
from microcode.worktree.gitcmd import run_git
from microcode.worktree.manager import WorktreeManager
from microcode.worktree.models import Worktree, WorktreeError

CLEANED_NOTE = "Worktree cleaned up."
KEPT_NOTE = "Worktree kept at {path} on branch {branch}. Review before merge."
COMMIT_EXCLUDE_PATHS = EXCLUDED_COMMIT_PATHS + (".microcode",) + LINKED_DIRS


def finish_agent_worktree(
    manager: WorktreeManager,
    worktree: Worktree,
    *,
    agent_type: str,
    name: str,
) -> str:
    """Commit effective changes, then keep or remove the temporary worktree."""

    try:
        commit_agent_changes(worktree.path, agent_type=agent_type, name=name)
    except Exception:
        manager.mark_idle(worktree.name)
        return KEPT_NOTE.format(path=worktree.path, branch=worktree.branch)
    if _has_effective_changes(worktree.path, worktree.head_commit):
        manager.mark_idle(worktree.name)
        return KEPT_NOTE.format(path=worktree.path, branch=worktree.branch)
    try:
        manager.remove(worktree.name, discard_changes=True)
    except WorktreeError:
        manager.mark_idle(worktree.name)
        return KEPT_NOTE.format(path=worktree.path, branch=worktree.branch)
    manager.mark_idle(worktree.name)
    return CLEANED_NOTE


def commit_agent_changes(wt_path: str, *, agent_type: str, name: str) -> None:
    if not has_uncommitted_effective_changes(wt_path):
        return
    added = run_git(["add", "-A", "--", *_commit_pathspecs()], wt_path)
    if added.returncode != 0:
        raise WorktreeError((added.stderr or added.stdout or "git add failed").strip())
    _unstage_protected_paths(wt_path)
    staged = run_git(["diff", "--cached", "--quiet"], wt_path)
    if staged.returncode == 0:
        return
    if staged.returncode not in {0, 1}:
        raise WorktreeError((staged.stderr or staged.stdout or "git diff failed").strip())
    message = f"microcode: {agent_type} {name}"
    committed = run_git(["commit", "-m", message], wt_path)
    if committed.returncode != 0:
        raise WorktreeError((committed.stderr or committed.stdout or "git commit failed").strip())


def append_worktree_note(text: str, note: str) -> str:
    body = str(text or "").rstrip()
    if not note:
        return body
    if not body:
        return note
    return f"{body}\n{note}"


def _has_effective_changes(wt_path: str, head_commit: str) -> bool:
    changes = count_worktree_changes(wt_path, head_commit)
    if changes.new_commits > 0:
        return True
    return has_uncommitted_effective_changes(wt_path)


def _commit_pathspecs() -> list[str]:
    specs = ["."]
    for name in COMMIT_EXCLUDE_PATHS:
        specs.append(f":(exclude){name}")
        specs.append(f":(exclude){name}/**")
    return specs


def _unstage_protected_paths(wt_path: str) -> None:
    staged = run_git(["diff", "--cached", "--name-only"], wt_path)
    if staged.returncode != 0:
        raise WorktreeError((staged.stderr or staged.stdout or "git diff failed").strip())
    protected: list[str] = []
    for raw in staged.stdout.splitlines():
        path = raw.strip().replace("\\", "/")
        if not path:
            continue
        if ignored_setup_path(path) or _is_gitignored(wt_path, path):
            protected.append(path)
    if not protected:
        return
    reset = run_git(["reset", "-q", "HEAD", "--", *protected], wt_path)
    if reset.returncode != 0:
        raise WorktreeError((reset.stderr or reset.stdout or "git reset failed").strip())


def _is_gitignored(wt_path: str, path: str) -> bool:
    checked = run_git(["check-ignore", "-q", "--", path], wt_path)
    return checked.returncode == 0
