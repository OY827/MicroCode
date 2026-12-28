from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

NOTIFY_LIMIT = 5000
_MANAGERS: dict[str, "TaskManager"] = {}
_LOCK = threading.Lock()


@dataclass
class AgentTask:
    id: str
    name: str
    agent_type: str
    status: str = "running"
    background: bool = False
    result: str = ""
    error: str = ""
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    thread: threading.Thread | None = None
    cancel: Any = None
    notified: bool = False
    session_id: str = ""

    def duration_seconds(self) -> float:
        end = self.finished_at if self.finished_at is not None else time.time()
        return max(0.0, end - self.started_at)


class TaskManager:
    def __init__(self, cwd: str) -> None:
        self.cwd = cwd
        self._lock = threading.Lock()
        self._tasks: dict[str, AgentTask] = {}
        self.foreground_id: str | None = None
        self.background_requested = threading.Event()

    def create(
        self,
        *,
        name: str,
        agent_type: str,
        background: bool,
        cancel: Any = None,
        session_id: str = "",
    ) -> AgentTask:
        task = AgentTask(
            id=uuid.uuid4().hex[:12],
            name=name or agent_type or "fork",
            agent_type=agent_type or "fork",
            background=background,
            cancel=cancel,
            session_id=str(session_id or ""),
        )
        with self._lock:
            self._tasks[task.id] = task
            if not background:
                self.foreground_id = task.id
                self.background_requested.clear()
        return task

    def get(self, task_id: str) -> AgentTask | None:
        with self._lock:
            return self._tasks.get(task_id)

    def list(self) -> list[AgentTask]:
        with self._lock:
            return list(self._tasks.values())

    def update(self, task_id: str, **fields: Any) -> AgentTask | None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return None
            for key, value in fields.items():
                if hasattr(task, key):
                    setattr(task, key, value)
            return task

    def mark_background(self, task_id: str) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return
            task.background = True
            if self.foreground_id == task_id:
                self.foreground_id = None

    def request_background(self) -> bool:
        with self._lock:
            if not self.foreground_id:
                return False
            self.background_requested.set()
            return True

    def complete(self, task_id: str, *, result: str = "", error: str = "") -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return
            task.result = result
            task.error = error
            task.status = "failed" if error else "completed"
            task.finished_at = time.time()
            if self.foreground_id == task_id:
                self.foreground_id = None

    def pending_notifications(self) -> list[AgentTask]:
        with self._lock:
            return [
                task
                for task in self._tasks.values()
                if task.background and task.status in {"completed", "failed"} and not task.notified
            ]

    def mark_notified(self, task_id: str) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is not None:
                task.notified = True

    def running_background(self) -> list[AgentTask]:
        with self._lock:
            return [
                task
                for task in self._tasks.values()
                if task.background and task.status == "running"
            ]

    def wait_for_background(self, timeout: float | None = None) -> None:
        deadline = None if timeout is None else time.time() + timeout
        while True:
            running = self.running_background()
            if not running:
                return
            if deadline is not None and time.time() >= deadline:
                return
            time.sleep(0.02)

    def stop_foreground(self) -> None:
        with self._lock:
            task_id = self.foreground_id
            task = self._tasks.get(task_id) if task_id else None
        if task is None:
            return
        cancel = task.cancel
        if cancel is not None and hasattr(cancel, "cancel"):
            cancel.cancel()
        self.complete(task.id, error="Interrupted by user.")


def get_task_manager(cwd: str) -> TaskManager:
    key = cwd
    with _LOCK:
        manager = _MANAGERS.get(key)
        if manager is None:
            manager = TaskManager(cwd)
            _MANAGERS[key] = manager
        return manager


def reset_task_managers() -> None:
    with _LOCK:
        _MANAGERS.clear()


def format_task_notification(task: AgentTask) -> str:
    body = task.error or task.result or ""
    text = (
        "<task-notification>\n"
        f"id: {task.id}\n"
        f"name: {task.name}\n"
        f"status: {task.status}\n"
        f"duration_seconds: {task.duration_seconds():.3f}\n"
        f"input_tokens: {task.input_tokens}\n"
        f"output_tokens: {task.output_tokens}\n"
        f"result: {body}\n"
        "</task-notification>"
    )
    if len(text) > NOTIFY_LIMIT:
        return text[:NOTIFY_LIMIT]
    return text


def inject_pending_notifications(cwd: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    manager = get_task_manager(cwd)
    pending = manager.pending_notifications()
    updated = list(messages)
    if pending:
        for task in pending:
            updated.append({"role": "user", "content": format_task_notification(task)})
            manager.mark_notified(task.id)
    from microcode.teams.coordinator import inject_coordinator_prompt
    from microcode.teams.messaging import inject_team_notifications

    return inject_coordinator_prompt(cwd, inject_team_notifications(cwd, updated))
