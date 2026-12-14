from microcode.model.config import ModelConfig
from microcode.model.langchain import LangChainModelAdapter
from microcode.model.mock import MockModelAdapter
from microcode.model.factory import apply_model_switch, describe_model, model_label
from microcode.tools.registry import ToolRegistry


def test_describe_mock() -> None:
    assert model_label(MockModelAdapter()) == "mock"
    assert "offline mock" in describe_model(MockModelAdapter())


def _live(base_url: str = "https://api.openai.com/v1", model: str = "gpt-4o-mini") -> LangChainModelAdapter:
    return LangChainModelAdapter(
        object(),
        ToolRegistry([]),
        config=ModelConfig(api_key="sk", base_url=base_url, model=model),
        stream=False,
    )


def test_switch_to_mock() -> None:
    next_model, message = apply_model_switch(_live(), ToolRegistry([]), "mock")
    assert isinstance(next_model, MockModelAdapter)
    assert "offline mock" in message


def test_switch_name_reuses_current_endpoint(monkeypatch) -> None:
    built: dict = {}

    def fake_build(config, protocol: str):
        built["config"] = config
        built["protocol"] = protocol
        return object()

    monkeypatch.setattr("microcode.model.factory._build_chat_model", fake_build)
    next_model, message = apply_model_switch(
        _live("https://example.test/v1"),
        ToolRegistry([]),
        "gpt-4o",
    )
    assert isinstance(next_model, LangChainModelAdapter)
    assert next_model.config.model == "gpt-4o"
    assert next_model.config.base_url == "https://example.test/v1"
    assert built["protocol"] == "openai"
    assert built["config"].api_key == "sk"
    assert "gpt-4o" in message


def test_switch_live_uses_configured_model(monkeypatch) -> None:
    built: dict = {}

    def fake_build(config, protocol: str):
        built["config"] = config
        built["protocol"] = protocol
        return object()

    monkeypatch.setattr("microcode.model.factory._build_chat_model", fake_build)
    monkeypatch.setattr(
        "microcode.model.factory.load_model_config",
        lambda: ModelConfig(
            api_key="sk-live",
            base_url="https://api.deepseek.com/anthropic",
            model="deepseek-v4-pro",
        ),
    )
    next_model, message = apply_model_switch(MockModelAdapter(), ToolRegistry([]), "live")
    assert isinstance(next_model, LangChainModelAdapter)
    assert built["protocol"] == "anthropic"
    assert built["config"].model == "deepseek-v4-pro"
    assert "deepseek-v4-pro" in message


def test_switch_without_key_stays_put(monkeypatch) -> None:
    monkeypatch.setattr(
        "microcode.model.factory.load_model_config",
        lambda: ModelConfig(api_key="", base_url="https://api.openai.com/v1", model="gpt-4o-mini"),
    )
    current = MockModelAdapter()
    next_model, message = apply_model_switch(current, ToolRegistry([]), "gpt-4o")
    assert next_model is current
    assert "No API key" in message
