from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal, NotRequired, Protocol, TypedDict


class ChatMessage(TypedDict, total=False):
    """One item in the conversation the model sees each turn."""

    role: Literal[
        "system",
        "user",
        "assistant",
        "assistant_tool_call",
        "tool_result",
    ]
    content: str
    toolUseId: str
    toolName: str
    input: Any
    isError: bool
    thinking: list[dict[str, Any]]


class ToolCall(TypedDict):
    id: str
    toolName: str
    input: Any
    thinking: NotRequired[list[dict[str, Any]]]


@dataclass(slots=True)
class TokenUsage:
    """Tokens the API reported for one model call. Missing when the provider omitted usage."""

    input_tokens: int = 0
    output_tokens: int = 0


class AgentEvent(TypedDict, total=False):
    """One process event from the default graph turn."""

    type: Literal[
        "user_message",
        "thinking",
        "text",
        "tool_start",
        "tool_output",
        "tool_result",
        "final",
        "error",
        "stop",
        "usage",
    ]
    text: str
    name: str
    input: Any
    output: str
    is_error: bool
    reason: str
    detail: str
    model: str
    input_tokens: int
    output_tokens: int
    total_input_tokens: int
    total_output_tokens: int
    calls: int
    estimated: bool
    duration_ms: int


@dataclass(slots=True)
class AgentStep:
    """What the model decided to do this round: talk, or call tools."""

    type: Literal["assistant", "tool_calls"]
    content: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    usage: TokenUsage | None = None
    thinking: list[dict[str, Any]] = field(default_factory=list)
    stop_reason: str | None = None


class ModelAdapter(Protocol):
    """Anything that can take messages and return the next step.

    A real LLM adapter and a mock adapter both implement this.
    The agent loop never cares which one it is.
    """

    def next(
        self,
        messages: list[ChatMessage],
        on_text_delta: Callable[[str], None] | None = None,
        on_thinking_delta: Callable[[str], None] | None = None,
    ) -> AgentStep: ...

    async def anext(
        self,
        messages: list[ChatMessage],
        on_text_delta: Callable[[str], None] | None = None,
        on_thinking_delta: Callable[[str], None] | None = None,
    ) -> AgentStep: ...
