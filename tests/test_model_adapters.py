from io import BytesIO

from microcode.model.anthropic import (
    anthropic_messages_url,
    consume_anthropic_stream,
    parse_anthropic_response,
    to_anthropic_messages,
)
from microcode.model.api import iter_sse_or_json
from microcode.model.config import ModelConfig, resolve_protocol
from microcode.model.factory import create_model_adapter
from microcode.model.openai import consume_openai_stream, openai_chat_url, parse_openai_response, to_openai_messages
from microcode.tools.registry import ToolRegistry


def test_create_model_adapter_selects_anthropic(monkeypatch) -> None:
    config = ModelConfig(
        api_key="sk-test",
        base_url="https://api.deepseek.com/anthropic",
        model="deepseek-v4-pro",
    )
    seen: dict = {}

    def fake_build(got, protocol: str):
        seen["protocol"] = protocol
        seen["model"] = got.model
        return object()

    monkeypatch.setattr("microcode.model.factory._build_chat_model", fake_build)
    from microcode.model.langchain import LangChainModelAdapter

    adapter = create_model_adapter(config, ToolRegistry([]))
    assert isinstance(adapter, LangChainModelAdapter)
    assert seen == {"protocol": "anthropic", "model": "deepseek-v4-pro"}
    assert anthropic_messages_url(config.base_url) == (
        "https://api.deepseek.com/anthropic/v1/messages"
    )


def test_openai_url_and_protocol() -> None:
    config = ModelConfig(
        api_key="sk-test",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
    )
    assert resolve_protocol(config) == "openai"
    assert openai_chat_url(config.base_url) == "https://api.deepseek.com/v1/chat/completions"


def test_to_anthropic_messages_groups_tool_roundtrip() -> None:
    system, converted = to_anthropic_messages(
        [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "list files"},
            {
                "role": "assistant_tool_call",
                "toolUseId": "1",
                "toolName": "list_files",
                "input": {},
            },
            {
                "role": "tool_result",
                "toolUseId": "1",
                "toolName": "list_files",
                "content": "file a.py",
                "isError": False,
            },
        ]
    )
    assert system == "sys"
    assert converted[0]["role"] == "user"
    assert converted[1]["role"] == "assistant"
    assert converted[1]["content"][0]["type"] == "tool_use"
    assert converted[2]["role"] == "user"
    assert converted[2]["content"][0]["type"] == "tool_result"


def test_parse_anthropic_tool_use() -> None:
    step = parse_anthropic_response(
        {
            "content": [
                {"type": "thinking", "thinking": "plan"},
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "list_files",
                    "input": {"path": "."},
                },
            ]
        }
    )
    assert step.type == "tool_calls"
    assert step.calls[0]["toolName"] == "list_files"
    assert step.calls[0]["input"] == {"path": "."}
    assert step.thinking == [{"type": "thinking", "thinking": "plan"}]


def test_parse_anthropic_text() -> None:
    step = parse_anthropic_response({"content": [{"type": "text", "text": "hello"}]})
    assert step.type == "assistant"
    assert step.content == "hello"


def test_parse_openai_tool_calls() -> None:
    step = parse_openai_response(
        {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "function": {
                                    "name": "read_file",
                                    "arguments": '{"path": "README.md"}',
                                },
                            }
                        ],
                    }
                }
            ]
        }
    )
    assert step.type == "tool_calls"
    assert step.calls[0]["toolName"] == "read_file"
    assert step.calls[0]["input"] == {"path": "README.md"}


def test_to_openai_messages_includes_tool_result() -> None:
    converted = to_openai_messages(
        [
            {"role": "user", "content": "read it"},
            {
                "role": "assistant_tool_call",
                "toolUseId": "1",
                "toolName": "read_file",
                "input": {"path": "a.txt"},
            },
            {
                "role": "tool_result",
                "toolUseId": "1",
                "content": "hi",
            },
        ]
    )
    assert converted[1]["tool_calls"][0]["id"] == "1"
    assert converted[2]["role"] == "tool"
    assert converted[2]["content"] == "hi"


class _FakeResponse:
    def __init__(self, raw: bytes) -> None:
        self._buf = BytesIO(raw)

    def readline(self) -> bytes:
        return self._buf.readline()

    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)


def test_iter_sse_or_json_parses_events() -> None:
    raw = (
        b"event: content_block_delta\n"
        b'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hi"}}\n'
        b"\n"
        b"data: [DONE]\n"
        b"\n"
    )
    events = list(iter_sse_or_json(_FakeResponse(raw)))
    assert events == [
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hi"}}
    ]


def test_iter_sse_or_json_accepts_plain_json() -> None:
    raw = b'{"type":"message","content":[{"type":"text","text":"hello"}]}'
    events = list(iter_sse_or_json(_FakeResponse(raw)))
    assert events[0]["type"] == "message"
    assert events[0]["content"][0]["text"] == "hello"


def test_private_api_host_is_detected(monkeypatch) -> None:
    from microcode.model.factory import host_is_private

    assert host_is_private("http://10.67.0.251/v1")
    assert host_is_private("http://127.0.0.1:8000/v1")
    monkeypatch.setattr(
        "microcode.model.factory.socket.getaddrinfo",
        lambda *_args, **_kwargs: [(None, None, None, None, ("10.1.2.3", 0))],
    )
    assert host_is_private("https://agi.example.edu/v1")
    monkeypatch.setattr(
        "microcode.model.factory.socket.getaddrinfo",
        lambda *_args, **_kwargs: [(None, None, None, None, ("1.2.3.4", 0))],
    )
    assert host_is_private("https://api.example.com/v1") is False


def test_listed_public_host_connects_directly(monkeypatch) -> None:
    from microcode.model.factory import connects_directly

    monkeypatch.setenv("MICROCODE_DIRECT_HOSTS", " AGI.Tongji.edu.cn , huggingface.co ")
    monkeypatch.setattr(
        "microcode.model.factory.socket.getaddrinfo",
        lambda *_args, **_kwargs: [(None, None, None, None, ("1.2.3.4", 0))],
    )
    assert connects_directly("https://agi.tongji.edu.cn/v1")
    assert connects_directly("https://huggingface.co")
    monkeypatch.setenv("MICROCODE_DIRECT_HOSTS", "agi.tongji.edu.cn")
    assert connects_directly("https://huggingface.co") is False


def test_listed_host_skips_system_proxy(monkeypatch) -> None:
    from microcode.model.factory import _openai_chat

    captured: dict = {}

    class _FakeChat:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    monkeypatch.setenv("MICROCODE_DIRECT_HOSTS", "agi.example.edu")
    monkeypatch.setattr("microcode.model.factory.host_is_private", lambda _url: False)
    monkeypatch.setattr("microcode.model.factory._load_openai_chat", lambda: _FakeChat)
    _openai_chat(
        ModelConfig(
            api_key="sk-o",
            base_url="https://agi.example.edu/v1",
            model="demo",
            max_tokens=32,
        )
    )
    assert captured["http_client"].trust_env is False
    assert captured["http_socket_options"] == ()


def test_private_openai_host_skips_system_proxy(monkeypatch) -> None:
    from microcode.model.factory import _openai_chat

    captured: dict = {}

    class _FakeChat:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    monkeypatch.setattr("microcode.model.factory._load_openai_chat", lambda: _FakeChat)
    monkeypatch.setattr("microcode.model.factory.host_is_private", lambda _url: True)
    _openai_chat(
        ModelConfig(
            api_key="sk-o",
            base_url="https://agi.example.edu/v1",
            model="demo",
            max_tokens=32,
        )
    )
    assert captured["http_client"].trust_env is False
    assert captured["http_async_client"].trust_env is False


def test_chat_builders_pass_provider_urls(monkeypatch) -> None:
    from microcode.model.factory import _anthropic_chat, _openai_chat, anthropic_sdk_base, openai_sdk_base

    captured: dict = {}

    class _FakeChat:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    monkeypatch.setattr("microcode.model.factory._load_anthropic_chat", lambda: _FakeChat)
    monkeypatch.setattr("microcode.model.factory._load_openai_chat", lambda: _FakeChat)

    anthropic = ModelConfig(
        api_key="sk-a",
        base_url="https://api.deepseek.com/anthropic/v1/messages",
        model="deepseek-v4-pro",
        max_tokens=100,
    )
    _anthropic_chat(anthropic)
    assert captured["model"] == "deepseek-v4-pro"
    assert captured["anthropic_api_key"] == "sk-a"
    assert captured["anthropic_api_url"] == "https://api.deepseek.com/anthropic"
    assert captured["max_tokens"] == 100
    assert anthropic_sdk_base(anthropic.base_url) == "https://api.deepseek.com/anthropic"

    captured.clear()
    openai = ModelConfig(
        api_key="sk-o",
        base_url="https://api.deepseek.com/v1/chat/completions",
        model="deepseek-chat",
        max_tokens=200,
    )
    _openai_chat(openai)
    assert captured["model"] == "deepseek-chat"
    assert captured["api_key"] == "sk-o"
    assert captured["base_url"] == "https://api.deepseek.com/v1"
    assert captured["max_tokens"] == 200
    assert openai_sdk_base(openai.base_url) == "https://api.deepseek.com/v1"


def test_consume_anthropic_stream_text_and_tools() -> None:
    deltas: list[str] = []
    step = consume_anthropic_stream(
        [
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "Looking"},
            },
            {
                "type": "content_block_start",
                "index": 1,
                "content_block": {"type": "tool_use", "id": "toolu_1", "name": "list_files", "input": {}},
            },
            {
                "type": "content_block_delta",
                "index": 1,
                "delta": {"type": "input_json_delta", "partial_json": '{"path":"."}'},
            },
        ],
        deltas.append,
    )
    assert deltas == ["Looking"]
    assert step.type == "tool_calls"
    assert step.content == "Looking"
    assert step.calls[0]["toolName"] == "list_files"
    assert step.calls[0]["input"] == {"path": "."}


def test_consume_openai_stream_text() -> None:
    deltas: list[str] = []
    step = consume_openai_stream(
        [
            {"choices": [{"delta": {"content": "Hel"}}]},
            {"choices": [{"delta": {"content": "lo"}}]},
        ],
        deltas.append,
    )
    assert deltas == ["Hel", "lo"]
    assert step.type == "assistant"
    assert step.content == "Hello"


def test_consume_openai_stream_tool_calls() -> None:
    step = consume_openai_stream(
        [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "function": {"name": "read_file", "arguments": ""},
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "function": {"arguments": '{"path":"a.txt"}'}}
                            ]
                        }
                    }
                ]
            },
        ]
    )
    assert step.type == "tool_calls"
    assert step.calls[0]["id"] == "call_1"
    assert step.calls[0]["toolName"] == "read_file"
    assert step.calls[0]["input"] == {"path": "a.txt"}
