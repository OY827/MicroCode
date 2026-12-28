from __future__ import annotations

from pathlib import Path

from microcode.worktree.gitcmd import run_git
from microcode.worktree.models import WorktreeChanges

EXCLUDED_COMMIT_PATHS = (".env",)
LINKED_DIRS = (".venv", "venv", "node_modules", "vendor")
ARTIFACT_DIR_NAMES = frozenset({"__pycache__", ".pytest_cache"})
ARTIFACT_SUFFIXES = (".pyc", ".pyo")


def count_worktree_changes(wt_path: str, head_commit: str) -> WorktreeChanges:
    try:
        status = run_git(["status", "--porcelain", "--untracked-files=all"], wt_path)
        if status.returncode != 0:
            return WorktreeChanges(uncommitted=1, new_commits=1)
        uncommitted = 1 if _effective_status_lines(status.stdout) else 0
        if not head_commit:
            return WorktreeChanges(uncommitted=uncommitted or 1, new_commits=1)
        counted = run_git(["rev-list", "--count", f"{head_commit}..HEAD"], wt_path)
        if counted.returncode != 0:
            return WorktreeChanges(uncommitted=uncommitted or 1, new_commits=1)
        new_commits = int((counted.stdout or "0").strip() or "0")
        return WorktreeChanges(uncommitted=uncommitted, new_commits=new_commits)
    except Exception:
        return WorktreeChanges(uncommitted=1, new_commits=1)


def has_worktree_changes(wt_path: str, head_commit: str) -> bool:
    return count_worktree_changes(wt_path, head_commit).dirty


def has_unpushed_commits(wt_path: str, repo_root: str | None = None) -> bool:
    """True when this worktree has unique commits that are not on any remote.

    Parent-branch commits that exist only because the main repo was never pushed
    do not count. No remotes still returns False so local-only clean trees can
    be stale-deleted; unique local commits are already kept as new commits.
    """

    try:
        remotes = run_git(["remote"], wt_path)
        if remotes.returncode != 0:
            return True
        if not remotes.stdout.strip():
            return False
        parent = repo_root or discover_repo_root(wt_path)
        if not parent:
            return True
        repo_head = run_git(["rev-parse", "HEAD"], parent)
        if repo_head.returncode != 0 or not repo_head.stdout.strip():
            return True
        completed = run_git(
            [
                "rev-list",
                "--max-count=1",
                "HEAD",
                "--not",
                repo_head.stdout.strip(),
                "--remotes",
            ],
            wt_path,
        )
        if completed.returncode != 0:
            return True
        return bool(completed.stdout.strip())
    except Exception:
        return True


def discover_repo_root(wt_path: str) -> str | None:
    completed = run_git(["rev-parse", "--git-common-dir"], wt_path)
    if completed.returncode != 0:
        return None
    raw = completed.stdout.strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = (Path(wt_path) / path).resolve()
    if path.name == ".git":
        return str(path.parent)
    return str(path.parent) if path.parent != path else None


def has_uncommitted_effective_changes(wt_path: str) -> bool:
    status = run_git(["status", "--porcelain", "--untracked-files=all"], wt_path)
    if status.returncode != 0:
        return True
    return bool(_effective_status_lines(status.stdout))


def _effective_status_lines(output: str) -> list[str]:
    lines: list[str] = []
    for raw in output.splitlines():
        path = porcelain_path(raw)
        if path and not ignored_setup_path(path):
            lines.append(raw)
    return lines


def ignored_setup_path(path: str) -> bool:
    normalized = path.replace("\\", "/").strip("/")
    parts = [part for part in normalized.split("/") if part]
    if any(part in ARTIFACT_DIR_NAMES for part in parts):
        return True
    if normalized.endswith(ARTIFACT_SUFFIXES):
        return True
    if normalized in EXCLUDED_COMMIT_PATHS or normalized.startswith(".env/"):
        return True
    if normalized == ".microcode" or normalized.startswith(".microcode/"):
        return True
    return any(normalized == name or normalized.startswith(name + "/") for name in LINKED_DIRS)


def porcelain_path(line: str) -> str:
    text = line[3:] if len(line) >= 4 else line.strip()
    if " -> " in text:
        text = text.split(" -> ", 1)[1]
    return text.strip().strip('"').replace("\\", "/")
