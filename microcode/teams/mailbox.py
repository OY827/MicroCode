from __future__ import annotations

import json
import os
import random
import time
from pathlib import Path
from typing import Any

from microcode.teams.models import LEAD_ID, TeamError

LOCK_ATTEMPTS = 10
LOCK_STALE_SECONDS = 10
BACKOFF_MIN_MS = 5
BACKOFF_MAX_MS = 100


def mailbox_dir(team_path: Path) -> Path:
    return team_path / "mailbox"


def mailbox_path(team_path: Path, recipient_id: str) -> Path:
    safe = str(recipient_id or "").strip() or LEAD_ID
    return mailbox_dir(team_path) / f"{safe}.json"


def ensure_mailbox(team_path: Path) -> Path:
    path = mailbox_dir(team_path)
    path.mkdir(parents=True, exist_ok=True)
    lead = mailbox_path(team_path, LEAD_ID)
    if not lead.is_file():
        lead.write_text("[]\n", encoding="utf-8")
    return path


def _lock_path(path: Path) -> Path:
    return path.with_name(path.name + ".lock")


def _acquire_lock(path: Path) -> Path:
    lock = _lock_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    last_error = "mailbox lock failed"
    for _attempt in range(LOCK_ATTEMPTS):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, str(time.time()).encode("utf-8"))
            finally:
                os.close(fd)
            return lock
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
            except OSError:
                age = 0
            if age > LOCK_STALE_SECONDS:
                try:
                    lock.unlink()
                except OSError:
                    pass
            time.sleep(random.randint(BACKOFF_MIN_MS, BACKOFF_MAX_MS) / 1000)
            last_error = "mailbox is locked"
        except OSError as exc:
            last_error = str(exc)
            time.sleep(random.randint(BACKOFF_MIN_MS, BACKOFF_MAX_MS) / 1000)
    raise TeamError(last_error)


def _release_lock(lock: Path) -> None:
    try:
        lock.unlink()
    except OSError:
        return


def _read_messages(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TeamError("mailbox file is unreadable") from exc
    if not isinstance(payload, list):
        raise TeamError("mailbox file is invalid")
    return [item for item in payload if isinstance(item, dict)]


def _write_messages(path: Path, messages: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps(messages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_message(team_path: Path, recipient_id: str, message: dict[str, Any]) -> None:
    path = mailbox_path(team_path, recipient_id)
    lock = _acquire_lock(path)
    try:
        messages = _read_messages(path)
        messages.append(message)
        _write_messages(path, messages)
    finally:
        _release_lock(lock)


def consume_unread(team_path: Path, recipient_id: str) -> list[dict[str, Any]]:
    path = mailbox_path(team_path, recipient_id)
    lock = _acquire_lock(path)
    try:
        messages = _read_messages(path)
        unread = [item for item in messages if not item.get("read")]
        if unread:
            for item in messages:
                if not item.get("read"):
                    item["read"] = True
            _write_messages(path, messages)
        return unread
    finally:
        _release_lock(lock)


def peek_messages(team_path: Path, recipient_id: str) -> list[dict[str, Any]]:
    path = mailbox_path(team_path, recipient_id)
    lock = _acquire_lock(path)
    try:
        return _read_messages(path)
    finally:
        _release_lock(lock)
