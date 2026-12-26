from __future__ import annotations

import os
from pathlib import Path

from microcode.agents.models import AgentDef, AgentSource, normalize_agent_type
from microcode.agents.parser import AgentParseError, parse_agent_markdown

AGENTS_DIRNAME = "agents"
_LOADERS: dict[str, "AgentLoader"] = {}


def user_agents_dir() -> Path:
    override = (os.environ.get("MICROCODE_HOME") or "").strip()
    root = Path(override) if override else Path.home() / ".microcode"
    return root / AGENTS_DIRNAME


def builtin_agents_dir() -> Path:
    return Path(__file__).resolve().parent / "builtins"


def verification_enabled() -> bool:
    value = (os.environ.get("MICROCODE_ENABLE_VERIFICATION_AGENT") or "").strip().lower()
    return value in {"1", "true", "yes", "on"}


class AgentLoader:
    def __init__(self, cwd: str | Path) -> None:
        self.cwd = str(Path(cwd).resolve())
        self.project_dir = Path(self.cwd) / ".microcode" / AGENTS_DIRNAME
        self.user_dir = user_agents_dir()
        self.builtin_dir = builtin_agents_dir()
        self._defs: dict[str, AgentDef] = {}
        self._cache: dict[str, AgentDef] = {}
        self._loaded = False
        self.warnings: list[str] = []

    def load_all(self) -> dict[str, AgentDef]:
        seen: dict[str, AgentDef] = {}
        warnings: list[str] = []
        for item in self._scan_directory(self.builtin_dir, "builtin", self.builtin_dir, warnings):
            seen[item.agent_type] = item
        for item in self._scan_directory(self.user_dir, "user", self.user_dir, warnings):
            seen[item.agent_type] = item
        for item in self._scan_directory(self.project_dir, "project", self.project_dir, warnings):
            seen[item.agent_type] = item
        if not verification_enabled():
            seen.pop("verification", None)
        self._defs = seen
        self._cache = dict(seen)
        self._loaded = True
        self.warnings = warnings
        return seen

    def get(self, name: str) -> AgentDef | None:
        cleaned = normalize_agent_type(name)
        if not cleaned:
            return None
        if not self._loaded:
            self.load_all()
        current = self._defs.get(cleaned)
        if current is None:
            self.load_all()
            current = self._defs.get(cleaned)
        if current is None:
            return None
        if current.file_path is None:
            return current
        try:
            fresh = self._reparse(current)
            self._defs[cleaned] = fresh
            self._cache[cleaned] = fresh
            return fresh
        except (AgentParseError, OSError, UnicodeDecodeError):
            return self._cache.get(cleaned, current)

    def catalog(self) -> list[AgentDef]:
        self.load_all()
        return [self._defs[name] for name in sorted(self._defs, key=str.lower)]

    def names(self) -> list[str]:
        return [item.agent_type for item in self.catalog()]

    def _scan_directory(
        self,
        root: Path,
        source: AgentSource,
        include_root: Path,
        warnings: list[str],
    ) -> list[AgentDef]:
        if not root.is_dir():
            return []
        try:
            resolved_root = root.resolve()
            entries = sorted(resolved_root.iterdir(), key=lambda item: item.name.lower())
        except OSError:
            return []
        found: list[AgentDef] = []
        for entry in entries:
            if not entry.is_file() or entry.suffix.lower() != ".md":
                continue
            try:
                resolved = entry.resolve()
                resolved.relative_to(resolved_root)
                raw = resolved.read_text(encoding="utf-8")
                parsed = parse_agent_markdown(
                    raw,
                    source_path=resolved,
                    source=source,
                    root=include_root.resolve() if include_root.exists() else resolved_root,
                )
            except (AgentParseError, OSError, UnicodeDecodeError, ValueError) as error:
                warnings.append(f"Skipped agent definition {entry.name}: {error}")
                continue
            found.append(parsed)
        return found

    def _reparse(self, current: AgentDef) -> AgentDef:
        path = current.file_path
        if path is None:
            return current
        if current.source == "project":
            root = self.project_dir
        elif current.source == "user":
            root = self.user_dir
        else:
            root = self.builtin_dir
        raw = path.read_text(encoding="utf-8")
        return parse_agent_markdown(
            raw,
            source_path=path,
            source=current.source,
            root=root.resolve() if root.exists() else path.parent,
        )


def get_loader(cwd: str | Path) -> AgentLoader:
    key = str(Path(cwd).resolve())
    loader = _LOADERS.get(key)
    if loader is None or loader.user_dir != user_agents_dir():
        loader = AgentLoader(cwd)
        _LOADERS[key] = loader
    return loader


def reset_loaders() -> None:
    _LOADERS.clear()
