from __future__ import annotations

import os
import subprocess
from pathlib import Path

GIT_TIMEOUT = 60


def git_env() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = ""
    return env


def run_git(
    args: list[str],
    cwd: str | Path,
    *,
    timeout: int = GIT_TIMEOUT,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        env=git_env(),
        check=False,
    )


def is_git_repo(cwd: str | Path) -> bool:
    try:
        completed = run_git(["rev-parse", "--is-inside-work-tree"], cwd)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0 and completed.stdout.strip() == "true"
