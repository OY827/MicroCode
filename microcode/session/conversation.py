from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator, MutableSequence
from typing import Any, Callable, overload

from microcode.types import ChatMessage

LOGGER = logging.getLogger(__name__)


class Conversation(MutableSequence[ChatMessage]):
    """Message list whose append/replace operations notify storage callbacks."""

    def __init__(
        self,
        messages: Iterable[ChatMessage] | None = None,
        *,
        on_append: Callable[[ChatMessage], Any] | None = None,
        on_replace: Callable[[list[ChatMessage]], Any] | None = None,
    ) -> None:
        self._messages: list[ChatMessage] = [dict(message) for message in (messages or [])]
        self.on_append = on_append
        self.on_replace = on_replace

    @property
    def messages(self) -> list[ChatMessage]:
        return self._messages

    def snapshot(self) -> list[ChatMessage]:
        return list(self._messages)

    def __len__(self) -> int:
        return len(self._messages)

    @overload
    def __getitem__(self, index: int) -> ChatMessage: ...

    @overload
    def __getitem__(self, index: slice) -> list[ChatMessage]: ...

    def __getitem__(self, index: int | slice) -> ChatMessage | list[ChatMessage]:
        return self._messages[index]

    def __setitem__(self, index: int | slice, value: Any) -> None:
        self._messages[index] = value
        if isinstance(index, slice):
            self._notify_replace()

    def __delitem__(self, index: int | slice) -> None:
        del self._messages[index]

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Conversation):
            return self._messages == other._messages
        if isinstance(other, list):
            return self._messages == other
        return NotImplemented

    def __repr__(self) -> str:
        return repr(self._messages)

    def insert(self, index: int, value: ChatMessage) -> None:
        self._messages.insert(index, value)
        self._notify_append(value)

    def append(self, value: ChatMessage) -> None:
        self._messages.append(value)
        self._notify_append(value)

    def extend(self, values: Iterable[ChatMessage]) -> None:
        for value in values:
            self.append(value)

    def clear(self) -> None:
        self._messages.clear()

    def replace_messages(self, messages: Iterable[ChatMessage]) -> None:
        replacement = [dict(message) for message in messages]
        self._messages[:] = replacement
        self._notify_replace()

    def append_user(self, content: str) -> ChatMessage:
        message: ChatMessage = {"role": "user", "content": content}
        self.append(message)
        return message

    def append_assistant(self, content: str) -> ChatMessage:
        message: ChatMessage = {"role": "assistant", "content": content}
        self.append(message)
        return message

    def append_tool_result(self, tool_use_id: str, tool_name: str, content: str) -> ChatMessage:
        message: ChatMessage = {
            "role": "tool_result",
            "toolUseId": tool_use_id,
            "toolName": tool_name,
            "content": content,
        }
        self.append(message)
        return message

    def _notify_append(self, message: ChatMessage) -> None:
        if self.on_append is None:
            return
        try:
            self.on_append(message)
        except Exception as error:  # noqa: BLE001 - storage failure never breaks the list
            LOGGER.warning("conversation append callback failed: %s", error)

    def _notify_replace(self) -> None:
        if self.on_replace is None:
            return
        try:
            self.on_replace(list(self._messages))
        except Exception as error:  # noqa: BLE001 - storage failure never breaks the list
            LOGGER.warning("conversation replace callback failed: %s", error)

    def __iter__(self) -> Iterator[ChatMessage]:
        return iter(self._messages)
