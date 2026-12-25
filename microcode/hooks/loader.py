from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from microcode.hooks.conditions import ConditionParseError, parse_condition
from microcode.hooks.events import VALID_ACTIONS, VALID_EVENTS
from microcode.hooks.models import Action, Hook

HOOKS_NAME = "hooks.yaml"
HOOKS_LOCAL_NAME = "hooks.local.yaml"
DEFAULT_TIMEOUT = 30
MAX_TIMEOUT = 120
_REQUIRED = {
    "command": "command",
    "prompt": "message",
    "http": "url",
    "agent": "prompt",
}


@dataclass
class LoadedHooks:
    hooks: list[Hook] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    mtimes: dict[str, float] = field(default_factory=dict)


def user_hooks_path() -> Path:
    override = (os.environ.get("MICROCODE_HOME") or "").strip()
    root = Path(override) if override else Path.home() / ".microcode"
    return root / HOOKS_NAME


def project_hooks_path(cwd: str | Path) -> Path:
    return Path(cwd) / ".microcode" / HOOKS_NAME


def local_hooks_path(cwd: str | Path) -> Path:
    return Path(cwd) / ".microcode" / HOOKS_LOCAL_NAME


def hook_config_paths(cwd: str | Path) -> list[tuple[str, Path]]:
    return [
        ("user", user_hooks_path()),
        ("project", project_hooks_path(cwd)),
        ("local", local_hooks_path(cwd)),
    ]


def load_hooks(cwd: str | Path) -> LoadedHooks:
    merged: dict[str, Hook] = {}
    skipped: list[str] = []
    mtimes: dict[str, float] = {}
    for source, path in hook_config_paths(cwd):
        mtimes[str(path)] = path.stat().st_mtime if path.is_file() else 0.0
        loaded, warnings = _load_file(path, source)
        skipped.extend(warnings)
        for hook in loaded:
            merged[hook.id] = hook
    return LoadedHooks(hooks=list(merged.values()), skipped=skipped, mtimes=mtimes)


def configs_changed(cwd: str | Path, previous: dict[str, float]) -> bool:
    current = {
        str(path): path.stat().st_mtime if path.is_file() else 0.0
        for _source, path in hook_config_paths(cwd)
    }
    return current != previous


def _load_file(path: Path, source: str) -> tuple[list[Hook], list[str]]:
    if not path.is_file():
        return [], []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        return [], [f"{path}: {error}"]
    if raw is None:
        return [], []
    items = raw.get("hooks") if isinstance(raw, dict) else raw
    if items is None:
        return [], []
    if not isinstance(items, list):
        return [], [f"{path}: hooks must be a list"]
    hooks: list[Hook] = []
    skipped: list[str] = []
    for index, item in enumerate(items, start=1):
        try:
            hooks.append(_parse_hook(item, source, str(path), index))
        except ValueError as error:
            skipped.append(str(error))
    return hooks, skipped


def _parse_hook(item: Any, source: str, path: str, index: int) -> Hook:
    if not isinstance(item, dict):
        raise ValueError(f"{path}: hook #{index} must be a mapping")
    hook_id = str(item.get("id") or "").strip()
    label = f"{path}: {hook_id or f'hook #{index}'}"
    if not hook_id:
        raise ValueError(f"{label}: missing id")
    event = str(item.get("event") or "").strip()
    if event not in VALID_EVENTS:
        raise ValueError(f"{label}: invalid event")
    action_raw = item.get("action")
    if not isinstance(action_raw, dict):
        raise ValueError(f"{label}: missing action")
    action_type = str(action_raw.get("type") or "").strip()
    if action_type not in VALID_ACTIONS:
        raise ValueError(f"{label}: invalid action type")
    required = _REQUIRED[action_type]
    if not str(action_raw.get(required) or "").strip():
        raise ValueError(f"{label}: {action_type} requires {required}")
    reject = bool(item.get("reject"))
    async_exec = bool(item.get("async"))
    if reject and event != "pre_tool_use":
        raise ValueError(f"{label}: reject can only be used with pre_tool_use")
    if async_exec and event == "pre_tool_use":
        raise ValueError(f"{label}: async cannot be used with pre_tool_use")
    timeout = action_raw.get("timeout", DEFAULT_TIMEOUT)
    try:
        timeout_value = int(timeout)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label}: timeout must be a positive integer") from error
    if timeout_value < 1:
        raise ValueError(f"{label}: timeout must be a positive integer")
    timeout_value = min(timeout_value, MAX_TIMEOUT)
    headers = action_raw.get("headers") or {}
    if headers and not isinstance(headers, dict):
        raise ValueError(f"{label}: headers must be a mapping")
    condition = None
    raw_if = item.get("if")
    if raw_if:
        try:
            condition = parse_condition(str(raw_if))
        except ConditionParseError as error:
            raise ValueError(f"{label}: condition error: {error}") from error
    action = Action(
        type=action_type,
        command=str(action_raw.get("command") or ""),
        message=str(action_raw.get("message") or ""),
        url=str(action_raw.get("url") or ""),
        method=str(action_raw.get("method") or "POST"),
        body=str(action_raw.get("body") or ""),
        headers={str(key): str(value) for key, value in dict(headers).items()},
        prompt=str(action_raw.get("prompt") or ""),
        timeout=timeout_value,
    )
    return Hook(
        id=hook_id,
        event=event,
        action=action,
        source=source,
        path=path,
        condition=condition,
        reject=reject,
        once=bool(item.get("once")),
        async_exec=async_exec,
    )
