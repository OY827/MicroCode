import pytest


@pytest.fixture(autouse=True)
def _disable_dense_minilm(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Keep pytest off the real MiniLM download/load path."""

    monkeypatch.setenv("MICROCODE_DENSE_MEMORY", "0")
    monkeypatch.setenv("MICROCODE_TURN_TAPE", "0")
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    # evaluation.harness sets this via os.environ and never restores it;
    # registering the key here makes monkeypatch undo that leak per test.
    monkeypatch.delenv("MICROCODE_MEMORY_RERANK", raising=False)


@pytest.fixture(autouse=True)
def _reset_command_catalog() -> None:
    from microcode.commands import catalog
    from microcode.commands.builtins import builtin_registry

    from microcode.hooks.runtime import reset_hooks
    from microcode.skills.activation import reset_activation
    from microcode.skills.loader import reset_loaders

    catalog._BOUND_CWD = None
    catalog._SKILLS_BOUND_FOR = None
    catalog._WARNINGS = []
    builtin_registry().unregister_sources({"project_file", "user_file", "skill"})
    reset_loaders()
    reset_activation()
    reset_hooks()
    yield
    catalog._BOUND_CWD = None
    catalog._SKILLS_BOUND_FOR = None
    catalog._WARNINGS = []
    builtin_registry().unregister_sources({"project_file", "user_file", "skill"})
    reset_loaders()
    reset_activation()
    reset_hooks()
