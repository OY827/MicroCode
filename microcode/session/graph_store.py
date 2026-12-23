from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.sqlite import SqliteSaver

from microcode.model.messages import chat_messages_from_langchain
from microcode.types import ChatMessage


def checkpoint_path(cwd: str) -> Path:
    """SQLite file that holds one LangGraph thread per session id."""

    return Path(cwd) / ".microcode" / "graph.sqlite"


class AsyncCompatSaver(BaseCheckpointSaver[str]):
    """Expose a sync checkpointer to async graph calls without a new driver.

    `SqliteSaver` only implements the sync methods. The default graph path now
    uses `ainvoke` / `aget_state`, so those calls run the existing SQLite
    methods in a worker thread. No extra package is required.
    """

    def __init__(self, inner: BaseCheckpointSaver) -> None:
        super().__init__(serde=inner.serde)
        self._inner = inner

    @property
    def config_specs(self) -> list:
        return list(self._inner.config_specs)

    def get_next_version(self, current: str | None, channel: None) -> str:
        return self._inner.get_next_version(current, channel)

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return self._inner.get_tuple(config)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        return self._inner.list(config, filter=filter, before=before, limit=limit)

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return self._inner.put(config, checkpoint, metadata, new_versions)

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        self._inner.put_writes(config, writes, task_id, task_path)

    def delete_thread(self, thread_id: str) -> None:
        self._inner.delete_thread(thread_id)

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await asyncio.to_thread(self._inner.get_tuple, config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        items = await asyncio.to_thread(
            lambda: list(self._inner.list(config, filter=filter, before=before, limit=limit))
        )
        for item in items:
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return await asyncio.to_thread(
            self._inner.put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        await asyncio.to_thread(self._inner.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        await asyncio.to_thread(self._inner.delete_thread, thread_id)


def async_checkpointer(checkpointer: Any) -> Any:
    """Return a saver whose async methods work with the current sync SQLite store."""

    if checkpointer is None or isinstance(checkpointer, AsyncCompatSaver):
        return checkpointer
    if isinstance(checkpointer, SqliteSaver):
        return AsyncCompatSaver(checkpointer)
    aget_tuple = getattr(type(checkpointer), "aget_tuple", None)
    if aget_tuple is None or aget_tuple is BaseCheckpointSaver.aget_tuple:
        return AsyncCompatSaver(checkpointer)
    return checkpointer


@contextmanager
def open_graph_saver(cwd: str) -> Iterator[SqliteSaver]:
    path = checkpoint_path(cwd)
    path.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(path)) as saver:
        yield saver


def delete_graph_thread(cwd: str, thread_id: str) -> None:
    """Drop LangGraph checkpoints for one session. No-op when this workspace has none."""

    if not thread_id or not checkpoint_path(cwd).is_file():
        return
    with open_graph_saver(cwd) as saver:
        saver.delete_thread(thread_id)


def load_thread_messages(cwd: str, thread_id: str) -> list[ChatMessage] | None:
    """Return the saved transcript for a session, or None when this thread has no graph yet."""

    if not thread_id or not checkpoint_path(cwd).is_file():
        return None
    with open_graph_saver(cwd) as saver:
        saved = saver.get_tuple({"configurable": {"thread_id": thread_id}})
    if saved is None:
        return None
    raw = (saved.checkpoint or {}).get("channel_values", {}).get("messages")
    if not raw:
        return None
    return chat_messages_from_langchain(list(raw))
