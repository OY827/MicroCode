"""Read-only views for ordinary sub-agents and the active team.

Nothing here writes files, cancels a turn, or falls back to the main workspace
when a teammate worktree is missing. Every read is confined to its own root.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from typing import TYPE_CHECKING

from microcode.agents.tasks import AgentTask, get_task_manager
from microcode.worktree.changes import count_worktree_changes, porcelain_path

if TYPE_CHECKING:
    from microcode.teams.models import AgentTeam, TeammateInfo
from microcode.worktree.gitcmd import run_git
from microcode.worktree.manager import WorktreeManager, get_manager as get_worktree_manager
from microcode.worktree.slug import flatten_slug

TREE_SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".microcode"}
TREE_ENTRY_LIMIT = 500
DIFF_LIMIT = 20000
SUMMARY_LIMIT = 240


class LineageError(Exception):
    """A lineage read failed. The status code is safe to return to the page."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _iso(ts: float | None) -> str:
    if ts is None:
        return ""
    try:
        return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return ""


def _clip(text: str, limit: int = SUMMARY_LIMIT) -> str:
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 3)] + "..."


def task_status(task: AgentTask) -> str:
    """Map an AgentTask status to the shared user-facing words."""

    if task.status == "completed":
        return "Done"
    if task.status == "failed":
        if "Interrupted by user" in str(task.error or ""):
            return "Stopped"
        return "Failed"
    return "Working"


def task_payload(task: AgentTask) -> dict[str, Any]:
    result = str(task.result or "")
    error = str(task.error or "")
    summary = _clip(result or error or f"{task.agent_type} sub-agent")
    return {
        "id": task.id,
        "name": task.name,
        "agent_type": task.agent_type,
        "status": task_status(task),
        "raw_status": task.status,
        "background": bool(task.background),
        "summary": summary,
        "result": result,
        "error": error,
        "started_at": _iso(task.started_at),
        "finished_at": _iso(task.finished_at),
        "duration_seconds": round(task.duration_seconds(), 3),
        "input_tokens": int(task.input_tokens or 0),
        "output_tokens": int(task.output_tokens or 0),
    }


def _matches_session(session_id: str, recorded: str) -> bool:
    return not session_id or not recorded or recorded == session_id


def subagents_for_session(workspace: str, session_id: str) -> list[dict[str, Any]]:
    tasks = get_task_manager(str(Path(workspace).resolve())).list()
    visible = [task for task in tasks if _matches_session(session_id, task.session_id)]
    visible.sort(key=lambda task: task.started_at)
    return [task_payload(task) for task in visible]


def subagent_for_session(workspace: str, session_id: str, task_id: str) -> dict[str, Any] | None:
    task = get_task_manager(str(Path(workspace).resolve())).get(str(task_id or ""))
    if task is None or not _matches_session(session_id, task.session_id):
        return None
    return task_payload(task)


def active_team(workspace: str, session_id: str = "") -> AgentTeam | None:
    """Only the live in-process team counts. Old team dirs are never restored."""

    from microcode.teams.manager import get_team_manager

    team = get_team_manager(str(Path(workspace).resolve())).active
    if team is None:
        return None
    if session_id and team.session_id and team.session_id != session_id:
        return None
    return team


def _worktree_path(workspace: str, member: TeammateInfo) -> Path | None:
    raw = str(member.worktree_path or "").strip()
    if not raw and member.worktree_name:
        try:
            flat = flatten_slug(member.worktree_name)
        except Exception:  # noqa: BLE001
            return None
        raw = str((Path(workspace).resolve() / ".microcode" / "worktrees" / flat).resolve())
    if not raw:
        return None
    try:
        base = (Path(workspace).resolve() / ".microcode" / "worktrees").resolve()
        path = Path(raw).resolve()
        path.relative_to(base)
    except (OSError, ValueError):
        return None
    if not path.is_dir():
        return None
    return path


def _worktree_branch(member: TeammateInfo) -> str:
    if not member.worktree_name:
        return ""
    try:
        return f"worktree-{flatten_slug(member.worktree_name)}"
    except Exception:  # noqa: BLE001
        return ""


def worktree_payload(workspace: str, member: TeammateInfo) -> dict[str, Any]:
    path = _worktree_path(workspace, member)
    branch = _worktree_branch(member)
    payload: dict[str, Any] = {
        "name": member.worktree_name,
        "path": str(path) if path is not None else str(member.worktree_path or ""),
        "branch": branch,
        "exists": path is not None,
        "dirty": False,
        "uncommitted": 0,
        "new_commits": 0,
    }
    if path is None:
        return payload
    manager = get_worktree_manager(workspace)
    current = WorktreeManager.read_worktree_head_sha(str(path)) or ""
    head = manager.creation_head(str(path), current) if current else ""
    if not head:
        head = current
    try:
        changes = count_worktree_changes(str(path), head)
    except Exception:  # noqa: BLE001
        changes = None
    if changes is not None:
        payload["dirty"] = bool(changes.dirty)
        payload["uncommitted"] = int(changes.uncommitted)
        payload["new_commits"] = int(changes.new_commits)
    return payload


def member_payload(workspace: str, member: TeammateInfo) -> dict[str, Any]:
    active = member.is_active is True
    return {
        "name": member.name,
        "agent_id": member.agent_id,
        "agent_type": member.agent_type,
        "model": member.model,
        "backend_type": member.backend_type,
        "is_active": active,
        "status": "Working" if active else "Idle",
        "plan_mode_required": bool(member.plan_mode_required),
        "plan_approved": bool(member.plan_approved),
        "worktree_name": member.worktree_name,
        "worktree_path": member.worktree_path,
        "worktree": worktree_payload(workspace, member),
    }


def team_payload(workspace: str, session_id: str) -> dict[str, Any] | None:
    team = active_team(workspace, session_id)
    if team is None:
        return None
    return {
        "name": team.name,
        "description": team.description,
        "lead_id": team.lead_id,
        "coordinator_mode": bool(team.coordinator_mode),
        "members": [member_payload(workspace, member) for member in team.members],
    }


def agents_payload(workspace: str, session_id: str) -> dict[str, Any]:
    return {
        "subagents": subagents_for_session(workspace, session_id),
        "team": team_payload(workspace, session_id),
    }


def _require_team_and_member(
    workspace: str, session_id: str, agent_ref: str
) -> tuple[AgentTeam, TeammateInfo]:
    team = active_team(workspace, session_id)
    if team is None:
        raise LineageError("No active team", 404)
    ref = str(agent_ref or "").strip()
    if not ref or ".." in ref or "/" in ref or "\\" in ref:
        raise LineageError(f"Teammate not found: {agent_ref}", 404)
    member = None
    for item in team.members:
        if item.agent_id == ref or item.name == ref:
            member = item
            break
    if member is None:
        raise LineageError(f"Teammate not found: {agent_ref}", 404)
    return team, member


def teammate_transcript(workspace: str, session_id: str, agent_ref: str) -> dict[str, Any]:
    from microcode.teams.models import team_dir
    from microcode.teams.transcript import read_transcript

    team, member = _require_team_and_member(workspace, session_id, agent_ref)
    try:
        messages = read_transcript(team_dir(workspace, team.name), member.agent_id)
    except Exception as error:  # noqa: BLE001
        raise LineageError(str(error) or "transcript is unreadable", 404) from error
    return {
        "team": team.name,
        "agent_id": member.agent_id,
        "name": member.name,
        "status": "Working" if member.is_active is True else "Idle",
        "messages": messages,
    }


def _resolve_under(base: Path, raw_path: str, *, allow_root: bool = False) -> Path:
    text = str(raw_path if raw_path is not None else ".").strip() or "."
    if text in {"", "."}:
        if allow_root:
            return base
        raise LineageError("Path is required", 400)
    candidate = Path(text)
    if candidate.is_absolute():
        raise LineageError(f"Path escapes worktree: {raw_path}", 400)
    try:
        resolved = (base / candidate).resolve()
        resolved.relative_to(base)
    except (OSError, ValueError) as error:
        raise LineageError(f"Path escapes worktree: {raw_path}", 400) from error
    return resolved


def _worktree_for_read(workspace: str, session_id: str, agent_ref: str) -> tuple[AgentTeam, TeammateInfo, Path]:
    team, member = _require_team_and_member(workspace, session_id, agent_ref)
    path = _worktree_path(workspace, member)
    if path is None:
        raise LineageError("Teammate worktree is not available", 404)
    return team, member, path


def list_worktree(
    workspace: str, session_id: str, agent_ref: str, raw_path: str = "."
) -> dict[str, Any]:
    _team, member, root = _worktree_for_read(workspace, session_id, agent_ref)
    target = _resolve_under(root, raw_path, allow_root=True)
    if not target.exists():
        raise LineageError(f"Path not found: {raw_path}", 404)
    if not target.is_dir():
        raise LineageError(f"Path is a file: {raw_path}", 400)
    entries: list[dict[str, str]] = []
    truncated = False
    children = sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
    for child in children:
        if child.is_dir() and child.name in TREE_SKIP_DIRS:
            continue
        try:
            child.resolve().relative_to(root)
        except (OSError, ValueError):
            continue
        if len(entries) >= TREE_ENTRY_LIMIT:
            truncated = True
            break
        entries.append(
            {
                "name": child.name,
                "path": child.relative_to(root).as_posix(),
                "type": "dir" if child.is_dir() else "file",
            }
        )
    return {
        "path": "." if str(raw_path or ".").strip() in {"", "."} else str(raw_path),
        "entries": entries,
        "truncated": truncated,
        "worktree": worktree_payload(workspace, member),
    }


def read_worktree_file(workspace: str, session_id: str, agent_ref: str, raw_path: str) -> dict[str, Any]:
    _team, member, root = _worktree_for_read(workspace, session_id, agent_ref)
    target = _resolve_under(root, raw_path)
    if not target.is_file():
        raise LineageError(f"File not found: {raw_path}", 404)
    try:
        content = target.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise LineageError(str(error), 400) from error
    return {
        "path": str(raw_path),
        "content": content,
        "read_only": True,
        "worktree": worktree_payload(workspace, member),
    }


def worktree_diff(workspace: str, session_id: str, agent_ref: str) -> dict[str, Any]:
    _team, member, root = _worktree_for_read(workspace, session_id, agent_ref)
    manager = get_worktree_manager(workspace)
    current = WorktreeManager.read_worktree_head_sha(str(root)) or ""
    base = manager.creation_head(str(root), current) if current else ""
    if not base:
        base = current or "HEAD"
    result = run_git(["diff", base], root)
    diff = result.stdout if result.returncode == 0 else ""
    status = run_git(["status", "--porcelain"], root)
    changes: list[dict[str, str]] = []
    if status.returncode == 0:
        for line in status.stdout.splitlines():
            if not line.strip():
                continue
            code = line[:2]
            path = porcelain_path(line)
            if path:
                changes.append({"status": code.strip() or code, "path": path})
    if len(diff) > DIFF_LIMIT:
        diff = diff[:DIFF_LIMIT] + "\n... diff truncated ...\n"
    return {
        "path": str(root),
        "branch": _worktree_branch(member),
        "worktree": worktree_payload(workspace, member),
        "diff": diff,
        "changes": changes,
        "read_only": True,
    }
