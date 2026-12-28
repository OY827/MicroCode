from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse

from microcode.model.config import ModelConfig, load_model_config, resolve_protocol
from microcode.model.langchain import LangChainModelAdapter
from microcode.model.mock import MockModelAdapter
from microcode.tools.registry import ToolRegistry
from microcode.types import ModelAdapter


def create_model_adapter(
    config: ModelConfig,
    tools: ToolRegistry,
    *,
    stream: bool = True,
    chat_model=None,
) -> ModelAdapter:
    if not config.is_configured:
        return MockModelAdapter()
    protocol = resolve_protocol(config)
    if chat_model is not None:
        chat = chat_model
        chat_factory = None
    else:
        chat = _build_chat_model(config, protocol)
        chat_factory = lambda: _build_chat_model(config, protocol)
    return LangChainModelAdapter(
        chat,
        tools,
        config=config,
        stream=stream,
        chat_factory=chat_factory,
    )


def _build_chat_model(config: ModelConfig, protocol: str):
    if protocol == "anthropic":
        return _anthropic_chat(config)
    return _openai_chat(config)


def direct_hosts() -> set[str]:
    """Hosts listed in MICROCODE_DIRECT_HOSTS. Commas separate names."""

    raw = os.environ.get("MICROCODE_DIRECT_HOSTS") or ""
    hosts: set[str] = set()
    for part in raw.split(","):
        host = part.strip().strip("[]").lower()
        if host:
            hosts.add(host)
    return hosts


def _url_host(base_url: str) -> str:
    return (urlparse(base_url).hostname or "").strip("[]").lower()


def connects_directly(base_url: str) -> bool:
    """True when this API must not use the system proxy.

    Names in MICROCODE_DIRECT_HOSTS always connect directly. A loopback or
    private address does too, which covers a campus name that resolves to 10.x.
    Other hosts, including Hugging Face, keep the system proxy.
    """

    host = _url_host(base_url)
    if host and host in direct_hosts():
        return True
    return host_is_private(base_url)


def host_is_private(base_url: str) -> bool:
    """True when the API host is a loopback or private address.

    A campus gateway often publishes a public name that resolves to 10.x.
    The system proxy would send that name off-campus and the gateway answers
    403. Callers then open the client without trusting the system proxy.
    """

    host = (urlparse(base_url).hostname or "").strip("[]")
    if not host:
        return False
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
        except OSError:
            return False
        addresses = []
        for info in infos:
            try:
                addresses.append(ipaddress.ip_address(info[4][0]))
            except ValueError:
                continue
    return any(ip.is_private or ip.is_loopback for ip in addresses)


def _direct_clients() -> dict:
    """httpx clients that ignore HTTP_PROXY and the Windows system proxy."""

    import httpx

    timeout = httpx.Timeout(600.0, connect=10.0)
    return {
        "http_client": httpx.Client(trust_env=False, timeout=timeout),
        "http_async_client": httpx.AsyncClient(trust_env=False, timeout=timeout),
    }


def _anthropic_chat(config: ModelConfig):
    chat_cls = _load_anthropic_chat()
    kwargs = dict(
        model=config.model,
        anthropic_api_key=config.api_key,
        anthropic_api_url=anthropic_sdk_base(config.base_url),
        max_tokens=config.max_tokens,
    )
    # ChatAnthropic builds its own httpx client and drops an injected one.
    # A campus Anthropic URL still follows the system proxy.
    return chat_cls(**kwargs)


def _openai_chat(config: ModelConfig):
    chat_cls = _load_openai_chat()
    kwargs = dict(
        model=config.model,
        api_key=config.api_key,
        base_url=openai_sdk_base(config.base_url),
        max_tokens=config.max_tokens,
    )
    if connects_directly(config.base_url):
        kwargs["http_socket_options"] = ()
        kwargs.update(_direct_clients())
    return chat_cls(**kwargs)


def _load_anthropic_chat():
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic


def _load_openai_chat():
    from langchain_openai import ChatOpenAI

    return ChatOpenAI


def anthropic_sdk_base(base_url: str) -> str:
    """Base URL for ChatAnthropic. The SDK appends /v1/messages itself."""

    url = base_url.rstrip("/")
    suffix = "/v1/messages"
    if url.endswith(suffix):
        return url[: -len(suffix)]
    return url


def openai_sdk_base(base_url: str) -> str:
    """Base URL for ChatOpenAI. The SDK appends /chat/completions itself."""

    url = base_url.rstrip("/")
    suffix = "/chat/completions"
    if url.endswith(suffix):
        return url[: -len(suffix)]
    return url


def model_label(model: ModelAdapter | None) -> str:
    if model is None:
        return ""
    if type(model).__name__ == "MockModelAdapter":
        return "mock"
    config = getattr(model, "config", None)
    if config is not None:
        return str(getattr(config, "model", "") or type(model).__name__)
    return type(model).__name__


def describe_model(model: ModelAdapter | None) -> str:
    return "\n".join(model_lines(model))


def model_lines(model: ModelAdapter | None) -> list[str]:
    if model is None:
        return ["model: (unknown)"]
    if type(model).__name__ == "MockModelAdapter":
        return ["model: offline mock (not a live network model)"]
    config = getattr(model, "config", None)
    if config is None:
        return [f"model: {type(model).__name__}"]
    protocol = resolve_protocol(config)
    return [
        f"model: {config.model} ({protocol})",
        f"address: {config.base_url}",
    ]


def apply_model_switch(
    current: ModelAdapter,
    tools: ToolRegistry,
    arg: str,
) -> tuple[ModelAdapter, str]:
    """Swap the adapter for this chat. Does not write .env."""

    name = arg.strip()
    stream = bool(getattr(current, "stream", True))
    if not name:
        return current, describe_model(current)
    lowered = name.lower()
    if lowered == "mock":
        return MockModelAdapter(), "Switched to offline mock. Next turn stays in this chat."
    if lowered == "live":
        config = load_model_config()
        if not config.is_configured:
            return current, "No API key in .env. Staying on the current model."
        adapter = create_model_adapter(config, tools, stream=stream)
        return adapter, f"Switched to {config.model} ({resolve_protocol(config)}). Next turn uses this model."

    base = getattr(current, "config", None)
    if base is None or not getattr(base, "is_configured", False):
        base = load_model_config()
    if not getattr(base, "is_configured", False):
        return current, "No API key. Cannot switch to a live model. Use /model mock."
    new_config = ModelConfig(
        api_key=base.api_key,
        base_url=base.base_url,
        model=name,
        max_tokens=base.max_tokens,
        protocol=base.protocol,
    )
    adapter = create_model_adapter(new_config, tools, stream=stream)
    return adapter, f"Switched to {name} ({resolve_protocol(new_config)}). Next turn uses this model."
