from pathlib import Path

import pytest

from microcode.app.repl import apply_local_command, handle_local_command
from microcode.commands import (
    Command,
    CommandRegistry,
    CommandType,
    complete,
    default_registry,
    format_help,
    parse_command,
    unknown_slash_command,
)
from microcode.commands.completion import matching_commands
from microcode.tools.registry import ToolRegistry


class _NoCallModel:
    def next(self, _messages, on_text_delta=None):
        raise AssertionError("model must not be called")


def test_parse_command_lowercases_name_and_keeps_args() -> None:
    assert parse_command("/Help Foo Bar") == ("help", "Foo Bar", True)
    assert parse_command("/") == ("", "", True)
    assert parse_command("  /STATUS  ") == ("status", "", True)
    assert parse_command("list files") == ("", "", False)


def test_register_rejects_alias_conflicts() -> None:
    registry = CommandRegistry()
    registry.register(Command("help", "Show help", CommandType.LOCAL, aliases=("h",)))
    with pytest.raises(ValueError, match="conflicts"):
        registry.register(Command("h", "Other", CommandType.LOCAL))
    with pytest.raises(ValueError, match="conflicts"):
        registry.register(Command("status", "Status", CommandType.LOCAL, aliases=("h",)))


def test_find_uses_name_then_alias() -> None:
    registry = default_registry()
    help_command = registry.find("h")
    assert help_command is not None
    assert help_command.name == "help"
    assert registry.find("?") is help_command
    assert registry.find("quit").name == "exit"


def test_complete_matches_alias_and_limits_to_eight() -> None:
    registry = default_registry()
    matches = complete(registry, "/h")
    values = [value for _display, value in matches]
    assert "/help" in values
    slash_matches = complete(registry, "/")
    assert len(slash_matches) <= 8
    names = [command.name for command in matching_commands(registry, "/")]
    assert len(names) == len(set(names))
    assert len(names) <= 8


def test_help_alias_and_unknown_slash_do_not_call_model(tmp_path: Path) -> None:
    listed = apply_local_command(
        "/",
        model=_NoCallModel(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert listed.handled is True
    assert "/help" in listed.output

    aliased = apply_local_command(
        "/h",
        model=_NoCallModel(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert aliased.handled is True
    assert "/help" in aliased.output or "Local commands" in aliased.output

    unknown = apply_local_command(
        "/no-such-cmd",
        model=_NoCallModel(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert unknown.handled is True
    assert "/help" in unknown.output
    assert handle_local_command("/no-such-cmd") is None
    assert handle_local_command("/help status") == "help"
    assert handle_local_command("/s") == "status"
    assert handle_local_command("/quit") == "exit"


def test_existing_commands_have_one_of_three_types() -> None:
    registry = default_registry()
    for command in registry.list_commands(include_hidden=True):
        assert command.type in {CommandType.LOCAL, CommandType.LOCAL_UI, CommandType.PROMPT}
    assert registry.find("read").type == CommandType.LOCAL
    assert registry.find("plan").type == CommandType.LOCAL_UI
    assert registry.find("review").type == CommandType.PROMPT
    assert registry.find("compact").type == CommandType.LOCAL
    assert registry.find("model").type == CommandType.LOCAL_UI
    assert registry.find("session").type == CommandType.LOCAL_UI
    assert registry.find("collapse").type == CommandType.LOCAL_UI
    assert handle_local_command("/review") is None
    assert unknown_slash_command("/review") is None


def test_help_lists_visible_commands_and_shows_alias_details(tmp_path: Path) -> None:
    listed = apply_local_command(
        "/help",
        model=_NoCallModel(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert listed.handled is True
    assert "/help" in listed.output
    assert "/status" in listed.output
    assert "/review" in listed.output

    detail = apply_local_command(
        "/help h",
        model=_NoCallModel(),
        tools=ToolRegistry([]),
        messages=[],
        cwd=str(tmp_path),
    )
    assert detail.handled is True
    assert "/help" in detail.output
    assert "/h" in detail.output
    assert "/?" in detail.output
    assert "description:" in detail.output
    assert "usage:" in detail.output
    assert "usage: /help" in detail.output


def test_hidden_command_is_omitted_from_help_list_but_findable() -> None:
    registry = CommandRegistry()
    registry.register(Command("help", "Show help", CommandType.LOCAL, usage="/help"))
    registry.register(
        Command("secret", "Hidden helper", CommandType.LOCAL, usage="/secret", hidden=True)
    )
    listed = format_help("", registry)
    assert "/help" in listed
    assert "/secret" not in listed
    detail = format_help("secret", registry)
    assert "/secret" in detail
    assert "Hidden helper" in detail
    assert "/secret" in detail.split("usage:", 1)[1]
