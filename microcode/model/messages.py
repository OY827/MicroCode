from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from microcode.types import AgentStep, ChatMessage, TokenUsage, ToolCall


def to_langchain_messages(messages: list[ChatMessage]) -> list[BaseMessage]:
    """Turn the agent transcript into LangChain messages.

    Consecutive tool-call rows become one AIMessage. A tool result stays its own ToolMessage.
    """

    converted: list[BaseMessage] = []
    for message in messages:
        role = message.get("role")
        if role == "system":
            converted.append(SystemMessage(content=str(message.get("content", ""))))
            continue
        if role == "user":
            text = str(message.get("content", ""))
            if converted and isinstance(converted[-1], HumanMessage):
                previous = converted[-1].content
                previous_text = previous if isinstance(previous, str) else str(previous)
                converted[-1] = HumanMessage(content=f"{previous_text}\n{text}")
            else:
                converted.append(HumanMessage(content=text))
            continue
        if role == "assistant":
            converted.append(AIMessage(content=_ai_content(message)))
            continue
        if role == "assistant_tool_call":
            call = _tool_call(message)
            host = _tool_host(converted, message)
            if host is not None:
                host.tool_calls = [*host.tool_calls, call]
                continue
            converted.append(AIMessage(content=_ai_content(message), tool_calls=[call]))
            continue
        if role == "tool_result":
            converted.append(
                ToolMessage(
                    content=str(message.get("content", "")),
                    tool_call_id=str(message.get("toolUseId", "")),
                    status="error" if message.get("isError") else "success",
                )
            )
    return converted


def chat_messages_from_langchain(messages: list[BaseMessage]) -> list[ChatMessage]:
    """Turn LangChain messages back into the loop transcript.

    An AIMessage with tool calls is followed by one ToolMessage per call. Those pairs
    become assistant_tool_call / tool_result rows, in call order.
    """

    converted: list[ChatMessage] = []
    index = 0
    while index < len(messages):
        message = messages[index]
        if isinstance(message, SystemMessage):
            converted.append({"role": "system", "content": _message_text(message)})
            index += 1
            continue
        if isinstance(message, HumanMessage):
            converted.append({"role": "user", "content": _message_text(message)})
            index += 1
            continue
        if isinstance(message, ToolMessage):
            converted.append(_tool_result_message(message, tool_name=str(getattr(message, "name", "") or "")))
            index += 1
            continue
        if isinstance(message, AIMessage) and message.tool_calls:
            calls = list(message.tool_calls)
            thinking = _thinking_blocks(message)
            index += 1
            for call_index, call in enumerate(calls):
                tool_name = str(call.get("name") or "")
                args = call.get("args") or {}
                if not isinstance(args, dict):
                    args = {}
                row: ChatMessage = {
                    "role": "assistant_tool_call",
                    "toolUseId": str(call.get("id") or ""),
                    "toolName": tool_name,
                    "input": args,
                }
                if call_index == 0 and thinking:
                    row["thinking"] = thinking
                converted.append(row)
                if index < len(messages) and isinstance(messages[index], ToolMessage):
                    converted.append(_tool_result_message(messages[index], tool_name=tool_name))
                    index += 1
            continue
        if isinstance(message, AIMessage):
            converted.append(_assistant_row(_message_text(message), _thinking_blocks(message)))
            index += 1
            continue
        index += 1
    return converted


def agent_step_from_ai_message(message: AIMessage) -> AgentStep:
    """Map one model message back to the loop's assistant-or-tool-calls step."""

    calls: list[ToolCall] = []
    for raw in message.tool_calls or []:
        args = raw.get("args") or {}
        if not isinstance(args, dict):
            args = {}
        calls.append(
            {
                "id": str(raw.get("id") or ""),
                "toolName": str(raw.get("name") or ""),
                "input": args,
            }
        )
    text = _message_text(message)
    usage = _usage_from_message(message)
    thinking = _thinking_blocks(message)
    stop_reason = _stop_reason_from_message(message)
    if calls:
        return AgentStep(
            type="tool_calls",
            content=text,
            calls=calls,
            usage=usage,
            thinking=thinking,
            stop_reason=stop_reason,
        )
    return AgentStep(
        type="assistant",
        content=text.strip(),
        calls=[],
        usage=usage,
        thinking=thinking,
        stop_reason=stop_reason,
    )


def assistant_transcript(content: str, thinking: list | None = None) -> ChatMessage:
    """One assistant row. Thinking blocks stay attached so the next request can replay them."""

    return _assistant_row(content, list(thinking or []))


def calls_carrying_thinking(calls: list[ToolCall], thinking: list | None) -> list[ToolCall]:
    """Copy thinking onto the first call. Later calls in the same reply share that message."""

    copied = [dict(call) for call in calls]
    if thinking and copied:
        copied[0] = {**copied[0], "thinking": list(thinking)}
    return copied


def tool_call_transcript(call: ToolCall) -> ChatMessage:
    row: ChatMessage = {
        "role": "assistant_tool_call",
        "toolUseId": call["id"],
        "toolName": call["toolName"],
        "input": call["input"],
    }
    thinking = call.get("thinking") or []
    if thinking:
        row["thinking"] = list(thinking)
    return row


def _tool_call(message: ChatMessage) -> dict[str, Any]:
    payload = message.get("input") or {}
    if not isinstance(payload, dict):
        payload = {}
    if payload.get("_compacted"):
        # Placeholder metadata is for storage/UI only. Never replay it as tool args,
        # or the next model reply may imitate the marker instead of real arguments.
        payload = {}
    return {
        "name": str(message.get("toolName", "")),
        "args": payload,
        "id": str(message.get("toolUseId", "")),
        "type": "tool_call",
    }


def _is_tool_only(message: AIMessage) -> bool:
    return not _message_text(message).strip()


def _tool_host(converted: list[BaseMessage], message: ChatMessage) -> AIMessage | None:
    """The assistant message this tool call should join.

    Adjacent calls already share one message. A thinking reply that was stored as
    call, result, call, result still has to go out as one assistant message, with
    the thinking block on it, or the API rejects the later tool call.
    """

    if not converted:
        return None
    previous = converted[-1]
    if isinstance(previous, AIMessage) and previous.tool_calls and _is_tool_only(previous):
        if message.get("thinking") and _thinking_blocks(previous):
            return None
        return previous
    if message.get("thinking"):
        return None
    host: AIMessage | None = None
    for item in reversed(converted):
        if isinstance(item, ToolMessage):
            continue
        if isinstance(item, AIMessage) and item.tool_calls and _is_tool_only(item) and _thinking_blocks(item):
            host = item
        break
    return host


def _assistant_row(content: str, thinking: list[dict[str, Any]]) -> ChatMessage:
    row: ChatMessage = {"role": "assistant", "content": content}
    if thinking:
        row["thinking"] = thinking
    return row


def _ai_content(message: ChatMessage) -> str | list:
    """Visible text, with thinking blocks in front when this reply has them."""

    blocks = [dict(block) for block in message.get("thinking") or []]
    text = str(message.get("content") or "")
    if not blocks:
        return text
    if text.strip():
        blocks.append({"type": "text", "text": text})
    return blocks


def _thinking_blocks(message: AIMessage) -> list[dict[str, Any]]:
    content = message.content
    if not isinstance(content, list):
        return []
    blocks: list[dict[str, Any]] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        cleaned = _clean_thinking_block(block)
        if cleaned is not None:
            blocks.append(cleaned)
    return blocks


def _clean_thinking_block(block: dict[str, Any]) -> dict[str, Any] | None:
    kind = block.get("type")
    if kind == "thinking":
        cleaned: dict[str, Any] = {"type": "thinking", "thinking": str(block.get("thinking") or "")}
        signature = block.get("signature")
        if isinstance(signature, str) and signature:
            cleaned["signature"] = signature
        if not cleaned["thinking"] and "signature" not in cleaned:
            return None
        return cleaned
    if kind == "redacted_thinking":
        data = block.get("data")
        if not isinstance(data, str) or not data:
            return None
        return {"type": "redacted_thinking", "data": data}
    return None


def _tool_result_message(message: ToolMessage, *, tool_name: str) -> ChatMessage:
    name = tool_name or str(getattr(message, "name", "") or "")
    return {
        "role": "tool_result",
        "toolUseId": str(message.tool_call_id or ""),
        "toolName": name,
        "content": _message_text(message),
        "isError": getattr(message, "status", None) == "error",
    }


def _message_text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    return ""


def _stop_reason_from_message(message: AIMessage) -> str | None:
    """Read a provider stop reason when LangChain kept one on the message."""

    raw = getattr(message, "response_metadata", None) or {}
    if not isinstance(raw, dict):
        return None
    for key in ("stop_reason", "finish_reason"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _usage_from_message(message: AIMessage) -> TokenUsage | None:
    raw = getattr(message, "usage_metadata", None) or {}
    if not isinstance(raw, dict):
        return None
    input_tokens = int(raw.get("input_tokens") or 0)
    output_tokens = int(raw.get("output_tokens") or 0)
    if input_tokens == 0 and output_tokens == 0:
        return None
    return TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens)
