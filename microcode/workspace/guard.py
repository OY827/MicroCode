from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

CONTROL_TOKENS = {"|", "||", "&&", ";", "&", ">", "<", ">>"}
_CONTROL_TOKEN_RE = re.compile(r"^(?:\|\|?|&&?|;|&|[<>].*)$")
_DESTROY_RE = re.compile(
    r"^(?:format|mkfs|fdisk|diskpart|dd|shutdown|reboot)\b",
    re.IGNORECASE,
)
_RM_RE = re.compile(r"^rm\b", re.IGNORECASE)
_WIN_DELETE_RE = re.compile(r"^(?:del|erase)\b", re.IGNORECASE)
_WIN_RMDIR_RE = re.compile(r"^(?:rd|rmdir)\b", re.IGNORECASE)
_CHMOD_RE = re.compile(r"^chmod\b", re.IGNORECASE)
_GIT_RE = re.compile(r"^git\b", re.IGNORECASE)
_GIT_RESET_HARD_RE = re.compile(r"\breset\b.*--hard\b|\b--hard\b.*\breset\b", re.IGNORECASE)
_GIT_CLEAN_RE = re.compile(r"\bclean\b", re.IGNORECASE)
_GIT_PUSH_RE = re.compile(r"\bpush\b", re.IGNORECASE)
_GIT_FORCE_RE = re.compile(r"(?:^|\s)(?:--force|-f)(?:\s|$)", re.IGNORECASE)
_POWERSHELL_RE = re.compile(r"^(?:powershell|pwsh)\b", re.IGNORECASE)
_POWERSHELL_ENCODED_RE = re.compile(
    r"(?:^|\s)(?:-enc|-encodedcommand|iex|invoke-expression)(?:\s|$)",
    re.IGNORECASE,
)
_FORK_BOMB_RE = re.compile(r":\s*\(\s*\)\s*\{.*:\s*\|", re.DOTALL)
SAFE_COMMANDS = (
    "ls",
    "dir",
    "pwd",
    "echo",
    "cat",
    "head",
    "tail",
    "wc",
    "whoami",
    "hostname",
    "ver",
    "where",
    "git status",
    "git diff",
    "git log",
    "python --version",
    "python -V",
    "py --version",
    "java -version",
    "java --version",
)
_UNSAFE_MARKERS = ("|", ";", "&&", ">", "$(", "`")


def _strip_wrapping_quotes(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] and token[0] in {'"', "'"}:
        return token[1:-1]
    return token


def split_command_line(command: str) -> list[str]:
    """Split one command into argv. Does not go through a system shell."""

    try:
        return shlex.split(command, posix=True)
    except ValueError:
        if os.name != "nt":
            raise
        try:
            return [_strip_wrapping_quotes(token) for token in shlex.split(command, posix=False)]
        except ValueError:
            return command.split()


def _program_name(token: str) -> str:
    name = Path(str(token).replace("\\", "/")).name.lower()
    if name.endswith(".exe"):
        name = name[:-4]
    if name.endswith(".cmd") or name.endswith(".bat"):
        name = name.rsplit(".", 1)[0]
    return name


def _flags(args: list[str]) -> str:
    return "".join(arg[1:] for arg in args if arg.startswith("-")).lower()


_DESTROY_WORD_RE = re.compile(
    r"\b(?:format|mkfs(?:\.\w+)?|fdisk|diskpart|dd|shutdown|reboot)\b",
    re.IGNORECASE,
)
_PIPE_TO_SHELL_RE = re.compile(
    r"\b(?:curl|wget)\b[\s\S]*\|\s*(?:sudo\s+)?(?:(?:ba)?sh|zsh|dash|ksh|cmd|powershell|pwsh)\b",
    re.IGNORECASE,
)
_DISK_REDIRECT_RE = re.compile(
    r"(?:^|[\s])(?:>>?)\s*(?:/dev/(?:sd|hd|nvme|vd|xvd|mmcblk|disk)\S*"
    r"|/dev/mapper/\S+"
    r"|\\\\\.\\PhysicalDrive\d+"
    r"|PhysicalDrive\d+)",
    re.IGNORECASE,
)
_GIT_CLEAN_CMD_RE = re.compile(r"\bgit(?:\.exe)?\s+clean\b", re.IGNORECASE)
_GIT_PUSH_CMD_RE = re.compile(r"\bgit(?:\.exe)?\s+push\b", re.IGNORECASE)
_SEGMENT_SPLIT_RE = re.compile(r"\s*(?:\|\||&&|[|&;])\s*")


def has_shell_control(command: str) -> bool:
    """True when the line contains spec 05 shell control markers."""

    return any(marker in (command or "") for marker in _UNSAFE_MARKERS)


def refuse_command(command: str) -> str | None:
    """Why this line must not run. None means it may proceed (still asks the user)."""

    raw = (command or "").strip()
    if not raw:
        return "Command is empty."
    if "\n" in raw or "\r" in raw:
        return "Refusing a multi-line command."
    if _FORK_BOMB_RE.search(raw):
        return "Refusing command: fork bomb"
    reason = _dangerous_line(raw)
    if reason:
        return f"Refusing command: {reason}"
    return None


def _dangerous_line(raw: str) -> str | None:
    if _PIPE_TO_SHELL_RE.search(raw):
        return "download piped to a shell"
    if _DISK_REDIRECT_RE.search(raw):
        return "redirect overwrites a disk device"
    destroy = _DESTROY_WORD_RE.search(raw)
    if destroy:
        return f"{destroy.group(0).lower()} can destroy the machine or disk"
    if _rm_rf_on_line(raw):
        return "rm -rf"
    lowered = raw.lower()
    if re.search(r"\b(?:del|erase)\b", raw, re.IGNORECASE) and any(
        flag in lowered for flag in ("/s", "/s/q", "/q/s")
    ):
        return "recursive Windows delete"
    if re.search(r"\b(?:rd|rmdir)\b", raw, re.IGNORECASE) and "/s" in lowered:
        return "recursive Windows rmdir"
    if re.search(r"\bchmod\b", raw, re.IGNORECASE) and "777" in lowered:
        return "chmod 777"
    if re.search(r"\bgit(?:\.exe)?\b", raw, re.IGNORECASE):
        if _GIT_RESET_HARD_RE.search(raw):
            return "git reset --hard"
        if _GIT_CLEAN_CMD_RE.search(raw):
            return "git clean"
        if _GIT_PUSH_CMD_RE.search(raw) and _GIT_FORCE_RE.search(raw):
            return "git push --force"
    if re.search(r"\b(?:powershell|pwsh)\b", raw, re.IGNORECASE) and _POWERSHELL_ENCODED_RE.search(raw):
        return "PowerShell encoded or invoke-expression"
    return None


def _rm_rf_on_line(raw: str) -> bool:
    if not re.search(r"\brm\b", raw, re.IGNORECASE):
        return False
    for segment in _SEGMENT_SPLIT_RE.split(raw):
        try:
            tokens = split_command_line(segment)
        except ValueError:
            tokens = segment.split()
        if not tokens:
            continue
        if _program_name(tokens[0]) != "rm":
            continue
        flags = _flags(tokens[1:])
        if "r" in flags and "f" in flags:
            return True
    return False


def is_safe_command(command: str) -> bool:
    """True when a Bash line matches the built-in read-only whitelist."""

    trimmed = (command or "").strip()
    if not trimmed:
        return False
    if any(marker in trimmed for marker in _UNSAFE_MARKERS):
        return False
    try:
        tokens = split_command_line(trimmed)
    except ValueError:
        return False
    if not tokens:
        return False
    for safe in SAFE_COMMANDS:
        if trimmed == safe or trimmed.startswith(safe + " "):
            return True
    return False


def argv_for(command: str) -> list[str]:
    """Split after refuse_command returned None."""

    return split_command_line(command.strip())
