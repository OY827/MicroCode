"""Repeated abnormal tool-call detection shared by the graph and loop engines."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping

LOOP_DETECTED_REASON = "loop_detected"
UNKNOWN_TOOL_THRESHOLD = 3
REPEATED_FAILURE_THRESHOLD = 3
LOOP_DETECTED_MESSAGE = (
    "Stopped early because of repeated abnormal tool calls: "
    "3 consecutive unknown tools or 3 identical failed calls."
)
LOOP_DETECTED_LABEL = "Stopped after repeated abnormal tool calls"


@dataclass(frozen=True)
class LoopGuardState:
    unknown_count: int = 0
    failure_count: int = 0
    failure_signature: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "unknown_count": self.unknown_count,
            "failure_count": self.failure_count,
            "failure_signature": self.failure_signature,
        }


@dataclass(frozen=True)
class LoopGuardOutcome:
    state: LoopGuardState
    triggered: bool = False
    reason: str = ""
    message: str = ""
    detail: str = ""


def initial_guard_state() -> LoopGuardState:
    return LoopGuardState()


def guard_from_dict(raw: Any) -> LoopGuardState:
    """Restore guard counters from TurnState; missing or malformed data starts at zero."""

    if isinstance(raw, LoopGuardState):
        return raw
    if not isinstance(raw, Mapping):
        return LoopGuardState()
    try:
        unknown_count = max(0, int(raw.get("unknown_count") or 0))
        failure_count = max(0, int(raw.get("failure_count") or 0))
    except (TypeError, ValueError):
        return LoopGuardState()
    signature = raw.get("failure_signature") or ""
    return LoopGuardState(
        unknown_count=unknown_count,
        failure_count=failure_count,
        failure_signature=str(signature),
    )


def is_unknown_tool_output(output: Any) -> bool:
    """Only the registry's unknown-tool result counts; hidden MCP hints do not."""

    return str(output or "").startswith("Unknown tool:")


def call_signature(tool_name: str, input_data: Any) -> str:
    try:
        payload = json.dumps(input_data, sort_keys=True, ensure_ascii=False)
    except (TypeError, ValueError):
        payload = json.dumps(input_data, sort_keys=True, ensure_ascii=False, default=str)
    return f"{tool_name}:{payload}"


def observe_tool_result(
    state: LoopGuardState,
    *,
    tool_name: str,
    input_data: Any,
    ok: bool,
    output: Any = "",
    is_unknown: bool | None = None,
) -> LoopGuardOutcome:
    """Apply one tool result in model call order and report threshold hits."""

    unknown = bool(not ok and (is_unknown_tool_output(output) if is_unknown is None else is_unknown))
    unknown_count = state.unknown_count + 1 if unknown else 0

    if ok:
        failure_count = 0
        failure_signature = ""
    else:
        signature = call_signature(str(tool_name or ""), input_data)
        if signature == state.failure_signature:
            failure_count = state.failure_count + 1
            failure_signature = signature
        else:
            failure_count = 1
            failure_signature = signature

    next_state = LoopGuardState(
        unknown_count=unknown_count,
        failure_count=failure_count,
        failure_signature=failure_signature,
    )
    if unknown_count >= UNKNOWN_TOOL_THRESHOLD:
        return LoopGuardOutcome(
            state=next_state,
            triggered=True,
            reason=LOOP_DETECTED_REASON,
            message=LOOP_DETECTED_MESSAGE,
            detail="unknown_tool",
        )
    if failure_count >= REPEATED_FAILURE_THRESHOLD:
        return LoopGuardOutcome(
            state=next_state,
            triggered=True,
            reason=LOOP_DETECTED_REASON,
            message=LOOP_DETECTED_MESSAGE,
            detail="repeated_failure",
        )
    return LoopGuardOutcome(state=next_state)
