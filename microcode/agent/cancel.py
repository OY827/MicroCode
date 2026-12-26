from __future__ import annotations

import contextvars
import threading
from collections.abc import Callable
from typing import Any, TypeVar

T = TypeVar("T")

CANCELLED_MESSAGE = "Interrupted by user."


class TurnCancelled(BaseException):
    """The current turn was cancelled. Not a tool failure and not a timeout."""


class TurnCancel:
    """One turn's cancel flag. Surfaces set it; the graph polls it."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self.is_cancelled():
            raise TurnCancelled()


def run_cancellable(cancel: TurnCancel | None, body: Callable[[], T]) -> T:
    """Run body, and stop waiting as soon as this turn is cancelled.

    The worker may finish later. Its late result is ignored once cancel wins.
    """

    if cancel is None:
        return body()
    cancel.raise_if_cancelled()
    box: dict[str, Any] = {}

    def worker() -> None:
        try:
            box["value"] = body()
        except BaseException as error:  # noqa: BLE001
            box["error"] = error

    thread = threading.Thread(target=contextvars.copy_context().run, args=(worker,), daemon=True)
    thread.start()
    while thread.is_alive():
        if cancel.is_cancelled():
            raise TurnCancelled()
        thread.join(0.02)
    if "error" in box:
        raise box["error"]
    return box["value"]


def wait_for_flag(flag: threading.Event, cancel: TurnCancel | None) -> None:
    """Wait until flag is set, or raise when this turn is cancelled."""

    while not flag.wait(0.05):
        if cancel is not None and cancel.is_cancelled():
            raise TurnCancelled()
