from __future__ import annotations

import copy
from typing import Any

FORK_BOILERPLATE = """<fork_boilerplate>
You are a forked worker that inherited the parent conversation.
Hard rules:
- You cannot Fork again and you cannot call Agent.
- Do not ask the user questions.
- Use tools directly.
- Stay inside the assigned task scope.
- Start the final report with Scope:
</fork_boilerplate>"""

PLACEHOLDER_RESULT = "Tool call interrupted before a result was recorded."


def history_has_fork_boilerplate(messages: list[dict[str, Any]]) -> bool:
    for message in messages:
        if "<fork_boilerplate>" in str(message.get("content") or ""):
            return True
    return False


def build_fork_messages(
    parent_messages: list[dict[str, Any]],
    *,
    prompt: str,
    description: str,
) -> list[dict[str, Any]]:
    child = copy.deepcopy(parent_messages)
    child = _fill_placeholder_results(child)
    child.append({"role": "user", "content": FORK_BOILERPLATE})
    task = prompt.strip() or description.strip()
    child.append({"role": "user", "content": task})
    return child


def _fill_placeholder_results(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pending: dict[str, str] = {}
    filled: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        if role == "assistant_tool_call":
            tool_id = str(message.get("toolUseId") or "")
            pending[tool_id] = str(message.get("toolName") or "")
        elif role == "tool_result":
            pending.pop(str(message.get("toolUseId") or ""), None)
        filled.append(message)
    for tool_id, tool_name in pending.items():
        filled.append(
            {
                "role": "tool_result",
                "toolUseId": tool_id,
                "toolName": tool_name,
                "content": PLACEHOLDER_RESULT,
            }
        )
    return filled
