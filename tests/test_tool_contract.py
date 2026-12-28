from microcode.tools.registry import (
    ToolContext,
    ToolDefinition,
    ToolRegistry,
    ToolResult,
    implements_tool,
)


class EchoTool:
    name = "echo"
    description = "Echo the given text."
    input_schema = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    }

    def run(self, input_data: dict, _context: ToolContext) -> ToolResult:
        return ToolResult(ok=True, output=f"echo:{input_data['text']}")


def test_tool_contract_exposes_name_schema_and_run() -> None:
    tool = EchoTool()
    assert implements_tool(tool)
    assert tool.name == "echo"
    assert tool.description
    assert tool.input_schema["type"] == "object"
    result = tool.run({"text": "hi"}, ToolContext(cwd="."))
    assert result == ToolResult(ok=True, output="echo:hi")
    assert set(ToolResult.__dataclass_fields__) == {"ok", "output"}


def test_tool_definition_implements_contract() -> None:
    tool = ToolDefinition(
        name="echo",
        description="echo tool",
        input_schema={"type": "object"},
        validator=lambda value: value,
        run=lambda input_data, _context: ToolResult(ok=True, output=str(input_data["text"])),
    )
    assert implements_tool(tool)
    result = tool.run({"text": "hi"}, ToolContext(cwd="."))
    assert result.ok
    assert result.output == "hi"


def test_registry_registers_finds_and_lists_tools() -> None:
    registry = ToolRegistry([EchoTool()])
    found = registry.find("echo")
    assert found is not None
    assert found.name == "echo"
    listed = registry.list()
    assert [tool.name for tool in listed] == ["echo"]
    result = registry.execute("echo", {"text": "hi"}, ToolContext(cwd="."))
    assert result.ok
    assert result.output == "echo:hi"


def test_registry_rejects_objects_that_do_not_implement_tool() -> None:
    try:
        ToolRegistry([object()])
    except TypeError as error:
        assert "rejected" in str(error).lower()
    else:
        raise AssertionError("expected TypeError")
    registry = ToolRegistry([])
    try:
        registry.add({"name": "nope"})
    except TypeError as error:
        assert "rejected" in str(error).lower()
    else:
        raise AssertionError("expected TypeError")
    assert registry.find("nope") is None
    assert registry.list() == []


def test_unknown_tool_name_returns_unknown_tool_message() -> None:
    registry = ToolRegistry([EchoTool()])
    result = registry.execute("missing", {}, ToolContext(cwd="."))
    assert not result.ok
    assert result.output == "Unknown tool: missing"


BUILTIN_TOOL_NAMES = {
    "list_files",
    "file_tree",
    "read_file",
    "grep_files",
    "find_symbols",
    "find_references",
    "code_review",
    "edit_file",
    "patch_file",
    "write_file",
    "batch_copy",
    "batch_move",
    "batch_delete",
    "git",
    "Bash",
    "test_runner",
    "await_job",
    "todo_write",
    "ask_user",
    "web_fetch",
    "web_search",
    "load_skill",
    "ToolSearch",
    "TaskList",
    "TaskGet",
    "TaskCreate",
    "TaskUpdate",
    "TeamCreate",
    "TeamDelete",
}


def test_builtin_registry_lists_spec_tool_names() -> None:
    from microcode.tools import create_default_tool_registry
    from microcode.tools.registry import implements_tool
    from microcode.tools.list_files import list_files_tool

    assert implements_tool(list_files_tool)
    names = {tool.name for tool in create_default_tool_registry().list()}
    assert names == BUILTIN_TOOL_NAMES
    assert "Bash" in names
    assert "run_command" not in names
    from microcode.tools.run_command import bash_tool

    assert bash_tool.name == "Bash"
    assert "command" in bash_tool.input_schema["properties"]
    assert "timeout" in bash_tool.input_schema["properties"]
    assert "cwd" in bash_tool.input_schema["properties"]
    assert "background" in bash_tool.input_schema["properties"]
    assert create_default_tool_registry().find("run_command") is None


def test_bash_prompt_and_description_name_the_platform_shell() -> None:
    from microcode.app.main import SYSTEM_PROMPT
    from microcode.tools.run_command import bash_tool

    for text in (bash_tool.description, SYSTEM_PROMPT):
        assert "cmd.exe" in text
        assert "/bin/sh" in text
        assert "dir" in text
        assert "type" in text
        assert "ls" in text
        assert "cat" in text


def test_mcp_cli_adds_connected_tools_to_registry(tmp_path) -> None:
    import sys
    from pathlib import Path

    from microcode.tools import create_default_tool_registry
    from microcode.tools.registry import implements_tool
    from microcode.workspace.mcp import attach_mcp_tools, connect_mcp

    fake_server = Path(__file__).resolve().parent / "fake_mcp_server.py"
    tools = create_default_tool_registry()
    bundle = connect_mcp(
        str(tmp_path),
        {
            "fake": {
                "command": sys.executable,
                "args": ["-u", str(fake_server)],
                "protocol": "newline-json",
            }
        },
    )
    try:
        assert bundle.tools
        for tool in bundle.tools:
            assert implements_tool(tool)
        attach_mcp_tools(tools, bundle)
        tools.execute("ToolSearch", {"query": "select:mcp_fake_echo"}, ToolContext(cwd=str(tmp_path)))
        found = tools.find("mcp_fake_echo")
        assert found is not None
        result = tools.execute("mcp_fake_echo", {"text": "hi"}, ToolContext(cwd=str(tmp_path)))
        assert result.ok
        assert "echo:hi" in result.output
    finally:
        bundle.close()
