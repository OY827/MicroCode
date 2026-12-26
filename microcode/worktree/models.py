from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


class WorktreeError(Exception):
    """Raised when a worktree operation cannot complete."""


@dataclass
class Worktree:
    name: str
    path: str
    branch: str
    based_on: str
    head_commit: str
    created: datetime = field(default_factory=datetime.now)
    owner: str = "agent"


@dataclass
class WorktreeChanges:
    uncommitted: int = 0
    new_commits: int = 0

    @property
    def dirty(self) -> bool:
        return self.uncommitted > 0 or self.new_commits > 0
