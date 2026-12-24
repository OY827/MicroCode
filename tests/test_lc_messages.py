from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from microcode.model.messages import agent_step_from_ai_message, to_langchain_messages


def test_transcript_round_trip_roles() -> None:
    converted = to_langchain_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "list files"},
            {
                "role": "assistant_tool_call",
                "toolUseId": "1",
                "toolName": "list_files",
                "input": {"path": "."},
            },
            {
                "role": "tool_result",
                "toolUseId": "1",
                "toolName": "list_files",
                "content": "a.py",
                "isError": False,
            },
            {"role": "assistant", "content": "done"},
        ]
    )
    assert isinstance(converted[0], SystemMessage)
    assert converted[0].content == "sys"
    assert isinstance(converted[1], HumanMessage)
    assert isinstance(converted[2], AIMessage)
    assert converted[2].tool_calls[0]["name"] == "list_files"
    assert converted[2].tool_calls[0]["args"] == {"path": "."}
    assert converted[2].tool_calls[0]["id"] == "1"
    assert isinstance(converted[3], ToolMessage)
    assert converted[3].content == "a.py"
    assert converted[3].tool_call_id == "1"
    assert converted[4].content == "done"


def test_consecutive_tool_calls_share_one_ai_message() -> None:
    converted = to_langchain_messages(
        [
            {
                "role": "assistant_tool_call",
                "toolUseId": "1",
                "toolName": "echo",
                "input": {"text": "a"},
            },
            {
                "role": "assistant_tool_call",
                "toolUseId": "2",
                "toolName": "echo",
                "input": {"text": "b"},
            },
        ]
    )
    assert len(converted) == 1
    assert [call["id"] for call in converted[0].tool_calls] == ["1", "2"]


def test_ai_message_text_becomes_assistant_step() -> None:
    step = agent_step_from_ai_message(
        AIMessage(content="hello", usage_metadata={"input_tokens": 3, "output_tokens": 2, "total_tokens": 5})
    )
    assert step.type == "assistant"
    assert step.content == "hello"
    assert step.usage is not None
    assert step.usage.input_tokens == 3
    assert step.usage.output_tokens == 2


def test_ai_message_tool_calls_become_tool_step() -> None:
    step = agent_step_from_ai_message(
        AIMessage(
            content="looking",
            tool_calls=[{"name": "read_file", "args": {"path": "a.txt"}, "id": "call_1", "type": "tool_call"}],
        )
    )
    assert step.type == "tool_calls"
    assert step.content == "looking"
    assert step.calls == [{"id": "call_1", "toolName": "read_file", "input": {"path": "a.txt"}}]


def test_langchain_messages_round_trip_tool_pairs() -> None:
    from microcode.model.messages import chat_messages_from_langchain

    original = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant_tool_call",
            "toolUseId": "1",
            "toolName": "list_files",
            "input": {"path": "."},
        },
        {
            "role": "tool_result",
            "toolUseId": "1",
            "toolName": "list_files",
            "content": "a.py",
            "isError": False,
        },
        {"role": "assistant", "content": "done"},
    ]
    assert chat_messages_from_langchain(to_langchain_messages(original)) == original


def test_thinking_blocks_round_trip_with_the_tool_call() -> None:
    thinking = [{"type": "thinking", "thinking": "look around", "signature": "sig-1"}]
    original = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant_tool_call",
            "toolUseId": "1",
            "toolName": "list_files",
            "input": {},
            "thinking": thinking,
        },
        {
            "role": "tool_result",
            "toolUseId": "1",
            "toolName": "list_files",
            "content": "a.py",
            "isError": False,
        },
        {
            "role": "assistant_tool_call",
            "toolUseId": "2",
            "toolName": "read_file",
            "input": {"path": "a.py"},
        },
        {
            "role": "tool_result",
            "toolUseId": "2",
            "toolName": "read_file",
            "content": "print(1)",
            "isError": False,
        },
    ]
    converted = to_langchain_messages(original)
    assert len(converted) == 4
    assert converted[1].content == thinking
    assert [call["id"] for call in converted[1].tool_calls] == ["1", "2"]
    from microcode.model.messages import chat_messages_from_langchain

    assert chat_messages_from_langchain(converted) == original


def test_thinking_on_an_assistant_reply_is_kept() -> None:
    from microcode.model.messages import chat_messages_from_langchain

    thinking = [{"type": "thinking", "thinking": "done thinking", "signature": "sig-2"}]
    original = [{"role": "assistant", "content": "done", "thinking": thinking}]
    assert chat_messages_from_langchain(to_langchain_messages(original)) == original


def test_ai_message_keeps_thinking_and_drops_stream_fields() -> None:
    step = agent_step_from_ai_message(
        AIMessage(
            content=[
                {
                    "type": "thinking",
                    "thinking": "plan",
                    "signature": "sig",
                    "index": 0,
                },
                {"type": "tool_use", "id": "1", "name": "list_files", "input": {}},
            ],
            tool_calls=[{"name": "list_files", "args": {}, "id": "1", "type": "tool_call"}],
        )
    )
    assert step.thinking == [{"type": "thinking", "thinking": "plan", "signature": "sig"}]
    assert step.calls[0]["toolName"] == "list_files"


def test_consecutive_plain_user_messages_are_merged() -> None:
    converted = to_langchain_messages(
        [
            {"role": "user", "content": "summary of earlier work"},
            {"role": "user", "content": "continue"},
            {"role": "assistant", "content": "ok"},
        ]
    )
    assert len(converted) == 2
    assert isinstance(converted[0], HumanMessage)
    assert converted[0].content == "summary of earlier work\ncontinue"
    assert converted[1].content == "ok"


def test_tool_result_is_not_merged_into_user_text() -> None:
    converted = to_langchain_messages(
        [
            {"role": "user", "content": "read it"},
            {
                "role": "tool_result",
                "toolUseId": "1",
                "toolName": "read_file",
                "content": "print(1)",
                "isError": False,
            },
            {"role": "user", "content": "continue"},
        ]
    )
    assert isinstance(converted[0], HumanMessage)
    assert converted[0].content == "read it"
    assert isinstance(converted[1], ToolMessage)
    assert converted[1].content == "print(1)"
    assert isinstance(converted[2], HumanMessage)
    assert converted[2].content == "continue"


def test_error_tool_result_marks_status() -> None:
    converted = to_langchain_messages(
        [
            {
                "role": "tool_result",
                "toolUseId": "9",
                "content": "nope",
                "isError": True,
            }
        ]
    )
    assert isinstance(converted[0], ToolMessage)
    assert converted[0].status == "error"
