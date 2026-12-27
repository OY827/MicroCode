from __future__ import annotations

from microcode.tools.agent_tool import make_agent_tool
from microcode.tools.ask_user import ask_user_tool
from microcode.tools.await_job import await_job_tool
from microcode.tools.batch_ops import batch_copy_tool, batch_delete_tool, batch_move_tool
from microcode.tools.code_nav import find_references_tool, find_symbols_tool
from microcode.tools.code_review import code_review_tool
from microcode.tools.edit_file import edit_file_tool
from microcode.tools.file_tree import file_tree_tool
from microcode.tools.git import git_tool
from microcode.tools.grep_files import grep_files_tool
from microcode.tools.list_files import list_files_tool
from microcode.tools.load_skill import load_skill_tool
from microcode.tools.patch_file import patch_file_tool
from microcode.tools.read_file import read_file_tool
from microcode.tools.registry import ToolRegistry
from microcode.tools.run_command import bash_tool
from microcode.tools.task_tools import make_task_tools
from microcode.tools.team_tools import make_team_lifecycle_tools
from microcode.tools.test_runner import test_runner_tool
from microcode.tools.todo_write import todo_write_tool
from microcode.tools.tool_search import make_tool_search
from microcode.tools.web_fetch import web_fetch_tool
from microcode.tools.web_search import web_search_tool
from microcode.tools.write_file import write_file_tool
from microcode.workspace.mcp_catalog import McpCatalog

def builtin_tools() -> list:
    return [
        list_files_tool,
        file_tree_tool,
        read_file_tool,
        grep_files_tool,
        find_symbols_tool,
        find_references_tool,
        code_review_tool,
        edit_file_tool,
        patch_file_tool,
        write_file_tool,
        batch_copy_tool,
        batch_move_tool,
        batch_delete_tool,
        git_tool,
        bash_tool,
        test_runner_tool,
        await_job_tool,
        todo_write_tool,
        ask_user_tool,
        web_fetch_tool,
        web_search_tool,
        load_skill_tool,
        *make_task_tools(),
        *make_team_lifecycle_tools(),
        make_agent_tool(),
    ]


def _builtin_tools() -> list:
    return builtin_tools()


def create_default_tool_registry(cwd: str | None = None) -> ToolRegistry:
    catalog = McpCatalog()
    registry = ToolRegistry([])
    registry.mcp_catalog = catalog
    registry.cwd = str(cwd) if cwd else ""
    for tool in builtin_tools():
        if tool.name == "Agent":
            catalog.add_deferred(tool)
        registry.add(tool)
    registry.add(make_tool_search(catalog, registry))
    if cwd:
        from microcode.tools.agent_tool import refresh_agent_tool

        refresh_agent_tool(registry, cwd)
    return registry


def create_subagent_tool_registry(allowed: frozenset[str] | None) -> ToolRegistry:
    """Tools for a nested agent. Agent is never included, so it cannot recurse."""

    from microcode.agents.filter import build_child_registry

    parent = create_default_tool_registry()
    registry = build_child_registry(parent, definition=None, background=False, agent_type="general")
    if allowed is not None:
        filtered = ToolRegistry([])
        filtered.mcp_catalog = registry.mcp_catalog
        for name, wrapped in registry._tools.items():
            if name in allowed:
                filtered._tools[name] = wrapped
        return filtered
    return registry


def create_explore_tool_registry() -> ToolRegistry:
    from microcode.agents.filter import build_child_registry
    from microcode.agents.loader import get_loader

    definition = get_loader(".").get("explore")
    return build_child_registry(
        create_default_tool_registry(),
        definition=definition,
        background=False,
        agent_type="explore",
    )


def create_fork_tool_registry(tools: ToolRegistry, *, plan_only: bool = False) -> ToolRegistry:
    """Main-session tools for a fork skill, minus nested agents. Plan-only stays read-only."""

    from microcode.agents.filter import build_skill_hook_registry

    return build_skill_hook_registry(tools, plan_only=plan_only)
