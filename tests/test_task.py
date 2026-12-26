from pathlib import Path

from microcode.agent.loop import run_agent_turn
from microcode.model.mock import MockModelAdapter
from microcode.tools.registry import ToolContext
from microcode.tools import create_default_tool_registry, create_subagent_tool_registry
from microcode.agents.models import READ_ONLY_TOOLS
from microcode.types import AgentStep, ChatMessage


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0
        self.seen: list[list[ChatMessage]] = []

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        self.seen.append(list(messages))
        step = self._steps[self.calls]
        self.calls += 1
        return step


def _discover(tools, cwd: str) -> None:
    tools.execute("ToolSearch", {"query": "select:Agent"}, ToolContext(cwd=cwd))


def test_subagent_registry_never_nests() -> None:
    names = {tool.name for tool in create_subagent_tool_registry(None).list()}
    assert "write_file" in names
    assert "Agent" not in names
    assert "task" not in names
    assert "explore" not in names


def test_plan_registry_is_read_only() -> None:
    names = {tool.name for tool in create_subagent_tool_registry(READ_ONLY_TOOLS).list()}
    assert names == {
        "list_files",
        "file_tree",
        "read_file",
        "grep_files",
        "find_symbols",
        "find_references",
        "ToolSearch",
    }


def test_task_plan_returns_nested_summary(tmp_path: Path) -> None:
    (tmp_path / "auth.py").write_text("def login():\n    pass\n", encoding="utf-8")
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "p1", "toolName": "list_files", "input": {}}],
            ),
            AgentStep(type="assistant", content="Recommend reading auth.py first."),
        ]
    )
    events: list[str] = []
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    result = tools.execute(
        "Agent",
        {"description": "plan login", "prompt": "How should we change login?", "subagent_type": "plan"},
        ToolContext(
            cwd=str(tmp_path),
            model=model,
            on_tool_start=lambda name, _args: events.append(name),
        ),
    )
    assert result.ok
    assert result.output == "Recommend reading auth.py first."
    assert events == ["plan/list_files"]
    assert "Plan" in str(model.seen[0][0]["content"])


def test_task_general_can_write_without_polluting_parent(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "s", "toolName": "ToolSearch", "input": {"query": "select:Agent"}}],
            ),
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "Agent",
                        "input": {
                            "description": "add note",
                            "prompt": "create notes.txt",
                            "subagent_type": "general",
                        },
                    }
                ],
            ),
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "g1",
                        "toolName": "write_file",
                        "input": {"path": "notes.txt", "content": "hello\n"},
                    }
                ],
            ),
            AgentStep(type="assistant", content="Created notes.txt."),
            AgentStep(type="assistant", content="The note is in place."),
        ]
    )
    messages = run_agent_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=[{"role": "user", "content": "add a note"}],
        cwd=str(tmp_path),
    )
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "hello\n"
    tool_results = [item for item in messages if item.get("role") == "tool_result"]
    assert tool_results[-1]["toolName"] == "Agent"
    assert tool_results[-1]["content"] == "Created notes.txt."
    assert messages[-1]["content"] == "The note is in place."
    assert not any(item.get("toolName") == "write_file" for item in messages)


def test_task_rejects_unknown_type(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    result = tools.execute(
        "Agent",
        {"description": "x", "prompt": "x", "subagent_type": "reviewer"},
        ToolContext(cwd=str(tmp_path), model=ScriptedModel([])),
    )
    assert not result.ok
    assert "subagent_type" in result.output or "Unknown" in result.output


def test_subagent_uses_independent_compact_state(tmp_path: Path, monkeypatch) -> None:
    captured: dict = {}

    def fake_run_graph_turn(**kwargs):
        captured.update(kwargs)
        return [{"role": "assistant", "content": "isolated summary"}]

    monkeypatch.setattr("microcode.agent.graph.run_graph_turn", fake_run_graph_turn)
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    result = tools.execute(
        "Agent",
        {"description": "plan login", "prompt": "How should we change login?", "subagent_type": "plan"},
        ToolContext(cwd=str(tmp_path), model=ScriptedModel([])),
    )
    assert result.ok
    assert result.output == "isolated summary"
    assert captured["replacement_state"] is not None
    assert captured["recovery_state"] is not None
    assert captured["compact_breaker"] is not None
    captured["replacement_state"].replacements["parent"] = "nope"
    other = type(captured["replacement_state"])()
    assert "parent" not in other.replacements


def test_mock_task_explore(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    messages = run_agent_turn(
        model=MockModelAdapter(),
        tools=create_default_tool_registry(),
        messages=[{"role": "user", "content": "discover-agent explore What files are here?"}],
        cwd=str(tmp_path),
    )
    tool_results = [item for item in messages if item.get("role") == "tool_result"]
    assert any(item.get("toolName") == "Agent" for item in tool_results)
    assert "notes.txt" in tool_results[-1]["content"]
    assert not any(item.get("toolName") == "list_files" for item in messages)
