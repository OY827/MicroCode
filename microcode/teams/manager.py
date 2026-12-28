from __future__ import annotations

import json
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any

from microcode.teams.coordinator import coordinator_enabled
from microcode.teams.mailbox import ensure_mailbox
from microcode.teams.models import (
    LEAD_ID,
    AgentTeam,
    TeamError,
    TeammateInfo,
    team_dir,
    teams_root,
    validate_team_name,
)
from microcode.teams.registry import NameRegistry
from microcode.teams.shared_task import write_empty_tasks
from microcode.teams.spawn import reset_handles, stop_team_handles
from microcode.teams.transcript import ensure_transcripts
from microcode.worktree.changes import has_worktree_changes
from microcode.worktree.manager import get_manager as get_worktree_manager
from microcode.worktree.models import WorktreeError

_MANAGERS: dict[str, "TeamManager"] = {}
_MANAGERS_LOCK = threading.Lock()


def get_team_manager(workspace: str | Path) -> "TeamManager":
    key = str(Path(workspace).resolve())
    with _MANAGERS_LOCK:
        manager = _MANAGERS.get(key)
        if manager is None:
            manager = TeamManager(key)
            _MANAGERS[key] = manager
        return manager


def reset_team_managers() -> None:
    with _MANAGERS_LOCK:
        managers = list(_MANAGERS.values())
        _MANAGERS.clear()
    for manager in managers:
        manager.reset_runtime()


class TeamManager:
    def __init__(self, workspace: str | Path) -> None:
        self.workspace = str(Path(workspace).resolve())
        self._lock = threading.Lock()
        self.active: AgentTeam | None = None
        self.registry = NameRegistry()

    def reset_runtime(self) -> None:
        with self._lock:
            agent_ids = [member.agent_id for member in self.active.members] if self.active is not None else []
            self.active = None
            self.registry.clear()
        stop_team_handles(agent_ids)
        reset_handles()

    def has_active_team(self) -> bool:
        return self.active is not None

    def create(
        self,
        team_name: str,
        *,
        description: str = "",
        agent_type: str = "",
        session_id: str = "",
    ) -> AgentTeam:
        error = validate_team_name(team_name)
        if error:
            raise TeamError(error)
        with self._lock:
            if self.active is not None:
                raise TeamError(
                    f"an active team already exists: {self.active.name}. Delete it before creating another."
                )
            chosen = self._allocate_name(team_name.strip())
            path = team_dir(self.workspace, chosen)
            path.mkdir(parents=True, exist_ok=False)
            write_empty_tasks(path)
            ensure_mailbox(path)
            ensure_transcripts(path)
            team = AgentTeam(
                name=chosen,
                description=str(description or "").strip(),
                agent_type=str(agent_type or "").strip(),
                config_path=str(path / "config.json"),
                coordinator_mode=coordinator_enabled(),
                session_id=str(session_id or ""),
            )
            self._write_config(team)
            self.active = team
            self.registry.clear()
            return team

    def register_teammate(self, member: TeammateInfo) -> TeammateInfo:
        with self._lock:
            team = self._require_active()
            if not member.agent_id:
                member.agent_id = uuid.uuid4().hex[:12]
            self.registry.register(member)
            team.members.append(member)
            self._write_config(team)
            return member

    def find_member(self, name_or_id: str) -> TeammateInfo | None:
        with self._lock:
            if self.active is None:
                return None
            return self.registry.resolve(name_or_id)

    def update_member(self, agent_id: str, **fields: Any) -> TeammateInfo | None:
        with self._lock:
            if self.active is None:
                return None
            member = self.registry.resolve(agent_id)
            if member is None:
                return None
            for key, value in fields.items():
                if hasattr(member, key):
                    setattr(member, key, value)
            self._write_config(self.active)
            return member

    def remove_member(self, agent_id: str) -> TeammateInfo | None:
        with self._lock:
            team = self.active
            if team is None:
                return None
            member = self.registry.unregister(agent_id)
            if member is None:
                return None
            team.members = [item for item in team.members if item.agent_id != member.agent_id]
            self._write_config(team)
            return member

    def wait_for_teammates(self, timeout: float | None = None) -> None:
        deadline = None if timeout is None else __import__("time").monotonic() + timeout
        while True:
            with self._lock:
                members = list(self.active.members) if self.active is not None else []
            busy = [member.name for member in members if member.is_active is not False]
            if not busy:
                return
            if deadline is not None and __import__("time").monotonic() >= deadline:
                raise TeamError("teammates are still not idle: " + ", ".join(busy))
            __import__("time").sleep(0.05)

    def wait_until_idle(self, name_or_id: str, *, timeout: float = 8.0) -> TeammateInfo:
        deadline = __import__("time").monotonic() + timeout
        while __import__("time").monotonic() < deadline:
            member = self.find_member(name_or_id)
            if member is not None and member.is_active is False:
                return member
            __import__("time").sleep(0.05)
        member = self.find_member(name_or_id)
        state = "missing" if member is None else str(member.is_active)
        raise TeamError(f"teammate did not become idle: {name_or_id} ({state})")

    def leftover_team_names(self) -> list[str]:
        root = teams_root(self.workspace)
        if not root.is_dir():
            return []
        return sorted(path.name for path in root.iterdir() if path.is_dir())

    def _leftover_team_path(self, team_name: str) -> Path | None:
        error = validate_team_name(team_name)
        if error:
            return None
        try:
            path = team_dir(self.workspace, team_name)
        except TeamError:
            return None
        return path if path.is_dir() else None

    def _leftover_team_worktrees(self, team_name: str) -> list[tuple[str, str]]:
        root = Path(self.workspace) / ".microcode" / "worktrees"
        if not root.is_dir():
            return []
        prefix = f"team-{team_name}+"
        entries: list[tuple[str, str]] = []
        for child in sorted(root.iterdir()):
            if not child.is_dir() or not child.name.startswith(prefix):
                continue
            member = child.name[len(prefix):]
            if not member:
                continue
            entries.append((f"team-{team_name}/{member}", str(child)))
        return entries

    def _delete_leftover_team(self, team_name: str, *, discard: bool) -> AgentTeam:
        path = self._leftover_team_path(team_name)
        if path is None:
            raise TeamError(f"team not found: {team_name}")
        worktrees = get_worktree_manager(self.workspace)
        entries = []
        kept_paths: list[str] = []
        for slug, wt_path in self._leftover_team_worktrees(team_name):
            worktree = worktrees._load_existing(slug)
            if worktree is None:
                continue
            entries.append((slug, worktree))
            if has_worktree_changes(worktree.path, worktree.head_commit):
                kept_paths.append(worktree.path)
        if kept_paths and not discard:
            raise TeamError(
                "cannot delete leftover team while teammate worktrees still have changes. "
                "Kept paths: "
                + "; ".join(kept_paths)
                + ". Set discard=true to discard them."
            )
        for slug, _worktree in entries:
            try:
                worktrees.remove(slug, discard_changes=True)
            except WorktreeError as exc:
                raise TeamError(str(exc)) from exc
        shutil.rmtree(path)
        return AgentTeam(name=team_name, config_path=str(path / "config.json"))

    def delete(self, team_name: str = "", *, discard: bool = False) -> AgentTeam:
        requested = str(team_name or "").strip()
        with self._lock:
            active = self.active
        if requested and (active is None or requested != active.name):
            if self._leftover_team_path(requested) is not None:
                return self._delete_leftover_team(requested, discard=discard)
            if active is None:
                raise TeamError(f"team not found: {requested}")
        with self._lock:
            team = self.active
            if team is None:
                leftovers = self.leftover_team_names()
                hint = (
                    " Leftover teams: " + ", ".join(leftovers) + ". Pass team_name to delete one."
                    if leftovers
                    else ""
                )
                raise TeamError("no active team to delete." + hint)
            requested = str(team_name or "").strip()
            if requested and requested != team.name:
                raise TeamError(f"team_name does not match the active team: {team.name}")
            active_members = [
                member.name
                for member in team.members
                if member.is_active is not False
            ]
            if active_members:
                raise TeamError(
                    "cannot delete the team while teammates are still active: "
                    + ", ".join(active_members)
                )
            kept_paths = self._kept_worktree_paths(team)
            if kept_paths and not discard:
                raise TeamError(
                    "cannot delete the team while teammate worktrees still have changes. "
                    "Kept paths: "
                    + "; ".join(kept_paths)
                    + ". Set discard=true to discard them."
                )
            agent_ids = [member.agent_id for member in team.members]
            team_name_now = team.name
        stop_team_handles(agent_ids)
        with self._lock:
            team = self.active
            if team is None or team.name != team_name_now:
                raise TeamError("no active team to delete")
            active_members = [
                member.name
                for member in team.members
                if member.is_active is not False
            ]
            if active_members:
                raise TeamError(
                    "cannot delete the team while teammates are still active: "
                    + ", ".join(active_members)
                )
            kept_paths = self._kept_worktree_paths(team)
            if kept_paths and not discard:
                raise TeamError(
                    "cannot delete the team while teammate worktrees still have changes. "
                    "Kept paths: "
                    + "; ".join(kept_paths)
                    + ". Set discard=true to discard them."
                )
            if discard or not kept_paths:
                self._remove_member_worktrees(team, discard=True)
            self.registry.clear()
            path = team_dir(self.workspace, team.name)
            if path.exists():
                shutil.rmtree(path)
            self.active = None
            return team

    def _require_active(self) -> AgentTeam:
        if self.active is None:
            raise TeamError("no active team")
        return self.active

    def _allocate_name(self, requested: str) -> str:
        root = teams_root(self.workspace)
        candidate = requested
        suffix = 2
        while (root / candidate).exists():
            extra = str(suffix)
            trimmed = requested[: max(1, 64 - len(extra))]
            candidate = f"{trimmed}{extra}"
            error = validate_team_name(candidate)
            if error:
                raise TeamError(error)
            suffix += 1
        return candidate

    def _write_config(self, team: AgentTeam) -> None:
        path = Path(team.config_path)
        path.write_text(json.dumps(team.to_config(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _kept_worktree_paths(self, team: AgentTeam) -> list[str]:
        kept: list[str] = []
        worktrees = get_worktree_manager(self.workspace)
        for member in team.members:
            slug = member.worktree_name
            path = member.worktree_path
            if not slug and not path:
                continue
            worktree = None
            if slug:
                worktree = worktrees.active.get(slug) or worktrees._load_existing(slug)
            if worktree is None and path:
                head = worktrees.read_worktree_head_sha(path)
                if head and has_worktree_changes(path, worktrees.creation_head(path, head)):
                    kept.append(path)
                continue
            if worktree is None:
                continue
            if has_worktree_changes(worktree.path, worktree.head_commit):
                kept.append(worktree.path)
        return kept

    def _remove_member_worktrees(self, team: AgentTeam, *, discard: bool) -> None:
        worktrees = get_worktree_manager(self.workspace)
        for member in team.members:
            slug = member.worktree_name
            if not slug:
                continue
            try:
                worktrees.remove(slug, discard_changes=discard)
            except WorktreeError:
                if not discard:
                    raise
