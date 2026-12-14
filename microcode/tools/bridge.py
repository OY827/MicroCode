from __future__ import annotations

from langchain_core.tools import BaseTool

from microcode.tools.registry import ToolContext, ToolRegistry


def registry_as_langchain_tools(registry: ToolRegistry, context: ToolContext) -> list[BaseTool]:
    """Return the registry's LangChain tools. Execution injects context through ToolRuntime."""

    del context
    return list(registry.list())
