from __future__ import annotations

from typing import Any


class McpCatalog:
    """Process-local MCP tools and the discovered-name set."""

    def __init__(self, tools: list[Any] | None = None) -> None:
        self._tools: dict[str, Any] = {}
        self._mcp_names: set[str] = set()
        self.discovered: set[str] = set()
        for tool in tools or []:
            self.add(tool)

    def add(self, tool: Any) -> None:
        name = str(tool.name)
        self._tools[name] = tool
        self._mcp_names.add(name)

    def add_deferred(self, tool: Any) -> None:
        self._tools[str(tool.name)] = tool

    def names(self) -> list[str]:
        return list(self._tools)

    def get(self, name: str) -> Any | None:
        return self._tools.get(name)

    def is_mcp_tool(self, name: str) -> bool:
        return name in self._mcp_names

    def is_hidden(self, name: str) -> bool:
        return name in self._tools and name not in self.discovered

    def undiscovered_names(self) -> list[str]:
        return [name for name in self._tools if name not in self.discovered]

    def mark_discovered(self, names: list[str]) -> None:
        for name in names:
            if name in self._tools:
                self.discovered.add(name)

    def search(self, query: str, *, limit: int = 5) -> list[Any]:
        text = query.strip()
        if text.lower().startswith("select:"):
            wanted = [item.strip() for item in text.split(":", 1)[1].split(",") if item.strip()]
            found = [self._tools[name] for name in wanted if name in self._tools]
            return found[:limit]
        scored: list[tuple[int, str, Any]] = []
        lowered = text.lower()
        words = [word for word in lowered.split() if word]
        for name, tool in self._tools.items():
            score = _score(lowered, words, name, str(getattr(tool, "description", "") or ""))
            if score > 0:
                scored.append((score, name, tool))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [item[2] for item in scored[:limit]]


def _score(query: str, words: list[str], name: str, description: str) -> int:
    score = 0
    name_l = name.lower()
    desc_l = description.lower()
    if query and query in name_l:
        score += 10
    if query and query in desc_l:
        score += 5
    for word in words:
        if word in name_l:
            score += 3
        if word in desc_l:
            score += 1
    return score
