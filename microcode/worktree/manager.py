from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from microcode.worktree.changes import has_worktree_changes
from microcode.worktree.gitcmd import is_git_repo, run_git
from microcode.worktree.models import Worktree, WorktreeError
from microcode.worktree.setup import perform_post_creation_setup
from microcode.worktree.slug import flatten_slug, validate_slug

_MANAGERS: dict[str, "WorktreeManager"] = {}
_MANAGERS_LOCK = threading.Lock()


def worktree_root(repo_root: str | Path) -> Path:
    return Path(repo_root).resolve() / ".microcode" / "worktrees"


def get_manager(repo_root: str | Path) -> "WorktreeManager":
    key = str(Path(repo_root).resolve())
    with _MANAGERS_LOCK:
        manager = _MANAGERS.get(key)
        if manager is None:
            manager = WorktreeManager(key)
            _MANAGERS[key] = manager
        return manager


def reset_managers() -> None:
    with _MANAGERS_LOCK:
        _MANAGERS.clear()


class WorktreeManager:
    def __init__(self, repo_root: str | Path, worktree_dir: str | Path | None = None) -> None:
        self.repo_root = str(Path(repo_root).resolve())
        self.worktree_dir = Path(worktree_dir) if worktree_dir else worktree_root(self.repo_root)
        self._lock = threading.Lock()
        self.active: dict[str, Worktree] = {}
        self.in_use: set[str] = set()

    def create(self, name: str, base_branch: str = "HEAD") -> Worktree:
        error = validate_slug(name)
        if error:
            raise WorktreeError(error)
        if not is_git_repo(self.repo_root):
            raise WorktreeError("current directory is not a git repository")
        with self._lock:
            if name in self.active:
                raise WorktreeError(f"worktree already exists: {name}")
            flat = flatten_slug(name)
            wt_path = (self.worktree_dir / flat).resolve()
            self._ensure_inside(wt_path)
            restored = self.read_worktree_head_sha(str(wt_path))
            if restored is not None:
                worktree = Worktree(
                    name=name,
                    path=str(wt_path),
                    branch=f"worktree-{flat}",
                    based_on=base_branch,
                    head_commit=self.creation_head(str(wt_path), restored),
                )
                self.active[name] = worktree
                return worktree
            self.worktree_dir.mkdir(parents=True, exist_ok=True)
            branch = f"worktree-{flat}"
            completed = run_git(
                ["worktree", "add", "-B", branch, str(wt_path), base_branch],
                self.repo_root,
            )
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout or "git worktree add failed").strip()
                raise WorktreeError(detail)
            perform_post_creation_setup(self.repo_root, wt_path)
            head = self.read_worktree_head_sha(str(wt_path)) or self._head_commit(wt_path)
            self._persist_creation_head(str(wt_path), head)
            worktree = Worktree(
                name=name,
                path=str(wt_path),
                branch=branch,
                based_on=base_branch,
                head_commit=head,
                created=datetime.now(),
            )
            self.active[name] = worktree
            return worktree

    def remove(self, name: str, *, discard_changes: bool = False) -> None:
        with self._lock:
            worktree = self.active.get(name)
            if worktree is None:
                restored = self._load_existing(name)
                if restored is None:
                    raise WorktreeError(f"worktree not found: {name}")
                worktree = restored
            if not discard_changes and has_worktree_changes(worktree.path, worktree.head_commit):
                raise WorktreeError(
                    "worktree has changes; set discard_changes=True to force removal"
                )
            from microcode.worktree.cleanup import remove_worktree

            remove_worktree(self.repo_root, worktree)
            self.active.pop(name, None)
            self.in_use.discard(name)

    def mark_in_use(self, name: str) -> None:
        self.in_use.add(name)

    def mark_idle(self, name: str) -> None:
        self.in_use.discard(name)

    def _load_existing(self, name: str) -> Worktree | None:
        error = validate_slug(name)
        if error:
            return None
        flat = flatten_slug(name)
        wt_path = (self.worktree_dir / flat).resolve()
        head = self.read_worktree_head_sha(str(wt_path))
        if head is None:
            return None
        worktree = Worktree(
            name=name,
            path=str(wt_path),
            branch=f"worktree-{flat}",
            based_on="HEAD",
            head_commit=self.creation_head(str(wt_path), head),
        )
        self.active[name] = worktree
        return worktree

    def _ensure_inside(self, wt_path: Path) -> None:
        root = self.worktree_dir.resolve()
        try:
            wt_path.resolve().relative_to(root)
        except ValueError as error:
            raise WorktreeError("worktree path escapes .microcode/worktrees") from error

    def _head_commit(self, wt_path: Path) -> str:
        completed = run_git(["rev-parse", "HEAD"], wt_path)
        if completed.returncode != 0:
            raise WorktreeError((completed.stderr or "unable to read worktree HEAD").strip())
        return completed.stdout.strip()

    def creation_head(self, wt_path: str, current_head: str) -> str:
        stored = self._read_creation_head(wt_path)
        if stored:
            return stored
        merged = self._merge_base_with_repo(wt_path, current_head)
        if merged:
            return merged
        return ""

    def _persist_creation_head(self, wt_path: str, head: str) -> None:
        gitdir = self.worktree_gitdir(wt_path)
        if gitdir is None or not _looks_like_sha(head):
            return
        try:
            (gitdir / "microcode-base").write_text(head + "\n", encoding="utf-8")
        except OSError:
            return

    def _read_creation_head(self, wt_path: str) -> str | None:
        gitdir = self.worktree_gitdir(wt_path)
        if gitdir is None:
            return None
        path = gitdir / "microcode-base"
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        return value if _looks_like_sha(value) else None

    def _merge_base_with_repo(self, wt_path: str, current_head: str) -> str | None:
        if not current_head:
            return None
        repo_head = run_git(["rev-parse", "HEAD"], self.repo_root)
        if repo_head.returncode != 0 or not repo_head.stdout.strip():
            return None
        merged = run_git(["merge-base", current_head, repo_head.stdout.strip()], wt_path)
        if merged.returncode != 0:
            return None
        sha = merged.stdout.strip()
        return sha if _looks_like_sha(sha) else None

    @staticmethod
    def worktree_gitdir(wt_path: str) -> Path | None:
        root = Path(wt_path)
        git_file = root / ".git"
        if not git_file.is_file():
            return None
        try:
            content = git_file.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if not content.lower().startswith("gitdir:"):
            return None
        gitdir = Path(content.split(":", 1)[1].strip())
        if not gitdir.is_absolute():
            gitdir = (root / gitdir).resolve()
        return gitdir

    @staticmethod
    def read_worktree_head_sha(wt_path: str) -> str | None:
        gitdir = WorktreeManager.worktree_gitdir(wt_path)
        if gitdir is None:
            return None
        head_path = gitdir / "HEAD"
        try:
            head = head_path.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if not head:
            return None
        if not head.startswith("ref:"):
            return head if _looks_like_sha(head) else None
        ref = head.split(":", 1)[1].strip()
        sha = _read_ref(gitdir, ref)
        if sha:
            return sha
        commondir = _common_dir(gitdir)
        if commondir is not None:
            return _read_ref(commondir, ref)
        return None


def _looks_like_sha(value: str) -> bool:
    text = value.strip()
    return len(text) >= 7 and all(ch in "0123456789abcdef" for ch in text.lower())


def _common_dir(gitdir: Path) -> Path | None:
    marker = gitdir / "commondir"
    if not marker.is_file():
        return gitdir.parent.parent if gitdir.parent.name == "worktrees" else None
    try:
        raw = marker.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = (gitdir / path).resolve()
    return path


def _read_ref(git_dir: Path, ref: str) -> str | None:
    loose = git_dir / ref
    if loose.is_file():
        try:
            value = loose.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        return value if _looks_like_sha(value) else None
    packed = git_dir / "packed-refs"
    if not packed.is_file():
        return None
    try:
        lines = packed.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or text.startswith("^"):
            continue
        sha, _, name = text.partition(" ")
        if name.strip() == ref and _looks_like_sha(sha):
            return sha
    return None
