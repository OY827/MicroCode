from __future__ import annotations

import secrets

WORKTREE_NOTICE_TEMPLATE = """[WORKTREE CONTEXT]
You are currently working in an isolated Git Worktree: {wt_path}
The parent agent's working directory is: {parent_cwd}
Paths from the parent conversation point at the parent working directory. Translate them into this worktree and re-read files before editing.
[/WORKTREE CONTEXT]
"""


def generate_worktree_name() -> str:
    return f"agent-{secrets.token_hex(4)}"


def build_worktree_notice(parent_cwd: str, wt_path: str) -> str:
    return WORKTREE_NOTICE_TEMPLATE.format(wt_path=wt_path, parent_cwd=parent_cwd)
