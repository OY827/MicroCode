from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path

EMPTY_TASKS = {"tasks": []}
VALID_STATUSES = {"pending", "in_progress", "completed", "blocked"}
_LOCK = threading.Lock()


def tasks_path(team_path: Path) -> Path:
    return team_path / "tasks.json"


def write_empty_tasks(team_path: Path) -> Path:
    path = tasks_path(team_path)
    path.write_text(json.dumps(EMPTY_TASKS, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def read_tasks(team_path: Path) -> list[dict]:
    path = tasks_path(team_path)
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("team tasks file is unreadable") from exc
    if isinstance(payload, dict):
        items = payload.get("tasks") or []
    elif isinstance(payload, list):
        items = payload
    else:
        raise ValueError("team tasks file is invalid")
    if not isinstance(items, list):
        raise ValueError("team tasks file is invalid")
    return [item for item in items if isinstance(item, dict)]


def write_tasks(team_path: Path, tasks: list[dict]) -> None:
    path = tasks_path(team_path)
    path.write_text(
        json.dumps({"tasks": tasks}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _normalize_ids(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        raise ValueError("dependency ids must be a string or list")
    cleaned: list[str] = []
    for item in items:
        text = str(item or "").strip()
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _append_unique(existing: list[str], added: list[str]) -> list[str]:
    result = list(existing)
    for item in added:
        if item not in result:
            result.append(item)
    return result


class SharedTaskStore:
    def __init__(self, team_path: str | Path) -> None:
        self.team_path = Path(team_path)

    def list(self) -> list[dict]:
        with _LOCK:
            return read_tasks(self.team_path)

    def get(self, task_id: str) -> dict | None:
        wanted = str(task_id or "").strip()
        for item in self.list():
            if str(item.get("id") or "") == wanted:
                return item
        return None

    def create(
        self,
        *,
        title: str,
        owner: str = "",
        status: str = "pending",
        description: str = "",
    ) -> dict:
        status_value = str(status or "pending").strip() or "pending"
        if status_value not in VALID_STATUSES:
            raise ValueError(f"invalid task status: {status_value}")
        task = {
            "id": uuid.uuid4().hex[:8],
            "title": str(title or "task").strip() or "task",
            "status": status_value,
            "owner": str(owner or "").strip(),
            "description": str(description or "").strip(),
            "blocks": [],
            "blocked_by": [],
        }
        with _LOCK:
            tasks = read_tasks(self.team_path)
            tasks.append(task)
            write_tasks(self.team_path, tasks)
        return task

    def update(self, task_id: str, **fields) -> dict | None:
        wanted = str(task_id or "").strip()
        with _LOCK:
            tasks = read_tasks(self.team_path)
            found = None
            for item in tasks:
                if str(item.get("id") or "") != wanted:
                    continue
                if "title" in fields and fields["title"] is not None:
                    item["title"] = str(fields["title"]).strip() or item.get("title") or "task"
                if "name" in fields and fields["name"] is not None and "title" not in fields:
                    item["title"] = str(fields["name"]).strip() or item.get("title") or "task"
                if "status" in fields and fields["status"] is not None:
                    status_value = str(fields["status"]).strip()
                    if status_value not in VALID_STATUSES:
                        raise ValueError(f"invalid task status: {status_value}")
                    item["status"] = status_value
                if "owner" in fields and fields["owner"] is not None:
                    item["owner"] = str(fields["owner"]).strip()
                if "description" in fields and fields["description"] is not None:
                    item["description"] = str(fields["description"]).strip()
                if "addBlocks" in fields and fields["addBlocks"] is not None:
                    item["blocks"] = _append_unique(
                        _normalize_ids(item.get("blocks")),
                        _normalize_ids(fields["addBlocks"]),
                    )
                if "addBlockedBy" in fields and fields["addBlockedBy"] is not None:
                    item["blocked_by"] = _append_unique(
                        _normalize_ids(item.get("blocked_by")),
                        _normalize_ids(fields["addBlockedBy"]),
                    )
                found = item
                break
            if found is None:
                return None
            write_tasks(self.team_path, tasks)
            return found
