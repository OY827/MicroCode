from __future__ import annotations

from typing import Callable

from microcode.tools.registry import ToolRegistry
from microcode.types import ToolCall


def plan_tool_batches(
    calls: list[ToolCall],
    is_safe: Callable[[ToolCall], bool],
) -> list[list[ToolCall]]:
    """Split one model response into ordered batches without reordering calls.

    Adjacent concurrency-safe calls form one parallel batch. Every unsafe call
    gets its own single-call batch. Batch and in-batch order always match the
    model's original call order.
    """

    batches: list[list[ToolCall]] = []
    current: list[ToolCall] | None = None
    for call in calls:
        try:
            safe = bool(is_safe(call))
        except Exception:  # noqa: BLE001 - an unknown declaration stays serial
            safe = False
        if not safe:
            current = None
            batches.append([call])
            continue
        if current is None:
            current = []
            batches.append(current)
        current.append(call)
    return batches


def call_is_concurrency_safe(tools: ToolRegistry, call: ToolCall) -> bool:
    """Adapt ToolRegistry.is_concurrency_safe(name, input) to one ToolCall."""

    name = str(call.get("toolName") or "")
    input_data = call.get("input")
    return tools.is_concurrency_safe(name, input_data if isinstance(input_data, dict) else {})


def tool_call_predicate(tools: ToolRegistry) -> Callable[[ToolCall], bool]:
    """Return a predicate for plan_tool_batches backed by a ToolRegistry."""

    return lambda call: call_is_concurrency_safe(tools, call)
