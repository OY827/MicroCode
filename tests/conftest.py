import pytest


@pytest.fixture(autouse=True)
def _disable_dense_minilm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep pytest off the real MiniLM download/load path."""

    monkeypatch.setenv("MICROCODE_DENSE_MEMORY", "0")
    monkeypatch.setenv("MICROCODE_TURN_TAPE", "0")
    # evaluation.harness sets this via os.environ and never restores it;
    # registering the key here makes monkeypatch undo that leak per test.
    monkeypatch.delenv("MICROCODE_MEMORY_RERANK", raising=False)
