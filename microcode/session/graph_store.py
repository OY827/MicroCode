from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from langgraph.checkpoint.sqlite import SqliteSaver

from microcode.model.messages import chat_messages_from_langchain
from microcode.types import ChatMessage


def checkpoint_path(cwd: str) -> Path:
    """SQLite file that holds one LangGraph thread per session id."""

    return Path(cwd) / ".microcode" / "graph.sqlite"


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
