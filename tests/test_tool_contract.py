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
