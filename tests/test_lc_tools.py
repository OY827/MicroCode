from microcode.tools.bridge import registry_as_langchain_tools
from microcode.tools.registry import ToolContext, ToolRegistry
from microcode.tools.read_file import read_file_tool
from microcode.tools.write_file import write_file_tool


def test_langchain_tool_reads_file(tmp_path) -> None:
    target = tmp_path / "note.txt"
    target.write_text("hello file", encoding="utf-8")
    registry = ToolRegistry([read_file_tool])
    tools = registry_as_langchain_tools(registry, ToolContext(cwd=str(tmp_path)))
    assert tools[0].name == "read_file"
    result = registry.execute("read_file", {"path": "note.txt"}, ToolContext(cwd=str(tmp_path)))
    assert result.ok
    assert "hello file" in result.output


def test_langchain_tool_rejects_write(tmp_path) -> None:
    registry = ToolRegistry([write_file_tool])
    registry_as_langchain_tools(registry, ToolContext(cwd=str(tmp_path)))
    result = registry.execute(
        "write_file",
        {"path": "out.txt", "content": "nope"},
        ToolContext(cwd=str(tmp_path), on_approve=lambda _summary: False),
    )
    assert not result.ok
    assert "rejected" in result.output.lower()
    assert not (tmp_path / "out.txt").exists()


def test_langchain_tool_writes_after_approval(tmp_path) -> None:
    registry = ToolRegistry([write_file_tool])
    result = registry.execute(
        "write_file",
        {"path": "out.txt", "content": "yes\n"},
        ToolContext(cwd=str(tmp_path), on_approve=lambda _summary: True),
    )
    assert result.ok
    assert (tmp_path / "out.txt").read_text(encoding="utf-8") == "yes\n"
    assert result.output
