from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any

from microcode.memory.store import (
    INDEX_BYTE_LIMIT,
    INDEX_LINE_LIMIT,
    LEVELS,
    MEMORY_TYPES,
    ProjectMemory,
)
from microcode.types import ChatMessage

LOGGER = logging.getLogger(__name__)

TRIGGER_EVERY_N_TURNS = 5
TRIGGER_KEYWORDS = ("记住", "记忆", "别忘", "remember", "memo")
RECENT_MESSAGE_LIMIT = 20
RECENT_CLIP = 1_500

_counts: dict[tuple[str, str], int] = {}
_counts_lock = threading.Lock()
_workspace_locks: dict[str, threading.Lock] = {}
_workspace_locks_lock = threading.Lock()
_threads: list[threading.Thread] = []
_tasks: list[asyncio.Task] = []


def _workspace_key(workspace: str | Path) -> str:
    try:
        return str(Path(workspace).expanduser().resolve())
    except OSError:
        return str(workspace)


def _lock_for(workspace: str | Path) -> threading.Lock:
    key = _workspace_key(workspace)
    with _workspace_locks_lock:
        lock = _workspace_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _workspace_locks[key] = lock
        return lock


def reset_trigger_state() -> None:
    with _counts_lock:
        _counts.clear()


def has_trigger_keyword(user_text: str) -> bool:
    lowered = str(user_text or "").lower()
    return any(keyword.lower() in lowered for keyword in TRIGGER_KEYWORDS)


def should_trigger(user_text: str, turn_count: int) -> bool:
    return has_trigger_keyword(user_text) or turn_count >= TRIGGER_EVERY_N_TURNS


def note_completed_turn(
    workspace: str | Path,
    session_id: str,
    user_text: str,
    *,
    success: bool = True,
) -> bool:
    """Increment this session's turn count; return True when an update is due."""

    if not success:
        return False
    key = (_workspace_key(workspace), session_id or "")
    with _counts_lock:
        count = _counts.get(key, 0) + 1
        if should_trigger(user_text, count):
            _counts[key] = 0
            return True
        _counts[key] = count
    return False


def _clip(text: object, limit: int = RECENT_CLIP) -> str:
    value = str(text or "")
    if len(value) <= limit:
        return value
    return value[:limit] + "\n...[truncated]"


def _conversation_snapshot(messages: list[ChatMessage]) -> str:
    rows: list[str] = []
    for message in list(messages)[-RECENT_MESSAGE_LIMIT:]:
        role = str(message.get("role") or "")
        if role == "system":
            continue
        if role == "assistant_tool_call":
            rows.append(f"assistant tool_call: {_clip(json.dumps(message.get('input') or {}, ensure_ascii=False), 400)}")
        elif role == "tool_result":
            rows.append(f"tool result: {_clip(message.get('content'), 400)}")
        else:
            rows.append(f"{role}: {_clip(message.get('content'))}")
    return "\n".join(rows)


def _extract_json_array(text: str) -> list[Any] | None:
    stripped = str(text or "").strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped).strip()
    try:
        parsed = json.loads(stripped)
        return parsed if isinstance(parsed, list) else None
    except json.JSONDecodeError:
        pass
    start = stripped.find("[")
    end = stripped.rfind("]")
    if start == -1 or end <= start:
        return None
    try:
        parsed = json.loads(stripped[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, list) else None


def _ask_model(model: Any, prompt: str) -> str:
    """Call the same provider without tool definitions. Returns '' on failure."""

    messages = [
        {"role": "system", "content": "You maintain long-term memory notes. Respond with JSON only."},
        {"role": "user", "content": prompt},
    ]
    caller = getattr(model, "next_without_tools", None)
    if not callable(caller):
        # Custom adapters that predate tool-free calls still expose next(); no
        # tool registry is attached to the memory request itself.
        caller = getattr(model, "next", None)
    if not callable(caller):
        raise TypeError("model has no tool-free completion method")
    step = caller(messages)
    content = getattr(step, "content", None)
    if content is None and isinstance(step, dict):
        content = step.get("content")
    return str(content or "")


def _can_call_model(model: Any) -> bool:
    return callable(getattr(model, "next_without_tools", None)) or callable(
        getattr(model, "next", None)
    )


def _can_call_model_async(model: Any) -> bool:
    return (
        _can_call_model(model)
        or callable(getattr(model, "anext_without_tools", None))
        or callable(getattr(model, "anext", None))
    )


async def _ask_model_async(model: Any, prompt: str) -> str:
    messages = [
        {"role": "system", "content": "You maintain long-term memory notes. Respond with JSON only."},
        {"role": "user", "content": prompt},
    ]
    caller = getattr(model, "anext_without_tools", None)
    if not callable(caller):
        caller = getattr(model, "anext", None)
    if not callable(caller):
        return await asyncio.to_thread(_ask_model, model, prompt)
    step = await caller(messages)
    content = getattr(step, "content", None)
    if content is None and isinstance(step, dict):
        content = step.get("content")
    return str(content or "")


def _update_prompt(index_text: str, conversation: str) -> str:
    types = " / ".join(MEMORY_TYPES)
    return (
        "Review the recent conversation and update long-term memory.\n"
        "Return ONLY a JSON array of operations. Empty array means no change.\n"
        "Each operation: {action: create|update|delete, level: project|user, "
        "type: one of " + types + ", filename, title, description, content}.\n"
        "The complete existing index is provided; use it to avoid duplicates.\n"
        "Project index and user index are separated by a blank line.\n\n"
        f"Existing indexes:\n{index_text or '(empty)'}\n\n"
        f"Recent conversation:\n{conversation}"
    )


def _merge_prompt(level: str, index_text: str) -> str:
    return (
        f"The {level} memory index exceeds {INDEX_LINE_LIMIT} lines or "
        f"{INDEX_BYTE_LIMIT} bytes.\n"
        "Return ONLY a JSON array of update/delete operations that merge or "
        "evict entries so it fits.\n"
        f"Existing {level} index:\n{index_text}"
    )


def run_memory_update(
    memory: ProjectMemory,
    model: Any,
    messages: list[ChatMessage],
    *,
    cwd: str | None = None,
) -> list[dict]:
    """Synchronous update body. Silent on failure; never retries."""

    del cwd
    lock = _lock_for(memory.workspace)
    with lock:
        try:
            snapshot = _conversation_snapshot(messages)
            index_text = memory.index_text()
            prompt = _update_prompt(index_text, snapshot)
            raw = _ask_model(model, prompt)
            operations = _extract_json_array(raw)
            if operations is None:
                LOGGER.warning("memory update returned no JSON array")
                return []
            applied = memory.apply_operations(operations) if operations else []
            for level in memory.overflow_levels():
                level_index = memory.read_index(level)
                try:
                    raw_merge = _ask_model(model, _merge_prompt(level, level_index))
                    merge_ops = _extract_json_array(raw_merge)
                    if merge_ops:
                        applied.extend(memory.apply_operations(merge_ops))
                except Exception as error:  # noqa: BLE001 - maintenance never breaks chat
                    LOGGER.warning("memory index merge failed: %s", error)
                memory.truncate_index(level)
            return applied
        except Exception as error:  # noqa: BLE001 - updates never affect chat
            LOGGER.warning("memory update failed: %s", error)
            return []


async def run_memory_update_async(
    memory: ProjectMemory,
    model: Any,
    messages: list[ChatMessage],
    *,
    cwd: str | None = None,
) -> list[dict]:
    """Async update body for loop-bound async model adapters."""

    del cwd
    lock = _lock_for(memory.workspace)
    await asyncio.to_thread(lock.acquire)
    try:
        snapshot = _conversation_snapshot(messages)
        index_text = memory.index_text()
        prompt = _update_prompt(index_text, snapshot)
        raw = await _ask_model_async(model, prompt)
        operations = _extract_json_array(raw)
        if operations is None:
            LOGGER.warning("memory update returned no JSON array")
            return []
        applied = memory.apply_operations(operations) if operations else []
        for level in memory.overflow_levels():
            level_index = memory.read_index(level)
            try:
                raw_merge = await _ask_model_async(model, _merge_prompt(level, level_index))
                merge_ops = _extract_json_array(raw_merge)
                if merge_ops:
                    applied.extend(memory.apply_operations(merge_ops))
            except Exception as error:  # noqa: BLE001 - maintenance never breaks chat
                LOGGER.warning("memory index merge failed: %s", error)
            memory.truncate_index(level)
        return applied
    except Exception as error:  # noqa: BLE001 - updates never affect chat
        LOGGER.warning("memory update failed: %s", error)
        return []
    finally:
        lock.release()


def _snapshot_messages(messages: list[ChatMessage]) -> list[ChatMessage]:
    return [dict(message) for message in list(messages)[-RECENT_MESSAGE_LIMIT:]]


def start_update_thread(
    memory: ProjectMemory,
    model: Any,
    messages: list[ChatMessage],
    *,
    cwd: str | None = None,
) -> threading.Thread | None:
    if not _can_call_model(model):
        return None
    snapshot = _snapshot_messages(messages)
    thread = threading.Thread(
        target=run_memory_update,
        args=(memory, model, snapshot),
        kwargs={"cwd": cwd},
        daemon=True,
        name="microcode-memory-update",
    )
    _threads.append(thread)
    thread.start()
    return thread


def start_update_task(
    memory: ProjectMemory,
    model: Any,
    messages: list[ChatMessage],
    *,
    cwd: str | None = None,
) -> asyncio.Task | None:
    if not _can_call_model_async(model):
        return None
    snapshot = _snapshot_messages(messages)
    # Prefer tool-free methods. Sync adapters (including LangChain's
    # next_without_tools) run in a worker thread; async-only scripted adapters
    # run through anext in the current event loop.
    use_async = callable(getattr(model, "anext_without_tools", None)) or (
        not callable(getattr(model, "next_without_tools", None))
        and callable(getattr(model, "anext", None))
    )

    async def runner() -> list[dict]:
        if use_async:
            return await run_memory_update_async(memory, model, snapshot, cwd=cwd)
        return await asyncio.to_thread(run_memory_update, memory, model, snapshot, cwd=cwd)

    try:
        task = asyncio.get_running_loop().create_task(runner())
    except RuntimeError:
        start_update_thread(memory, model, messages, cwd=cwd)
        return None
    _tasks.append(task)
    return task


def after_turn(
    memory: ProjectMemory | None,
    model: Any,
    messages: list[ChatMessage],
    *,
    session_id: str = "",
    user_text: str = "",
    success: bool = True,
    async_mode: bool = False,
    cwd: str | None = None,
) -> bool:
    """Record one completed turn and schedule an async update when due."""

    if memory is None:
        return False
    due = note_completed_turn(
        memory.workspace,
        session_id,
        user_text,
        success=success,
    )
    if not due:
        return False
    if async_mode:
        start_update_task(memory, model, messages, cwd=cwd)
    else:
        start_update_thread(memory, model, messages, cwd=cwd)
    return True


def wait_for_updates(timeout: float = 10.0) -> None:
    """Test helper: join tracked background update threads."""

    for thread in list(_threads):
        if thread.is_alive():
            thread.join(timeout)


def pending_update_count() -> int:
    return sum(1 for thread in _threads if thread.is_alive())
