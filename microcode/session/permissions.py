from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

Kind = Literal["write", "command"]
Effect = Literal["allow", "deny"]
PermissionMode = Literal["ask", "yes", "read"]
PERMISSION_MODES = ("ask", "yes", "read")
DEFAULT_PERMISSION_MODE = "ask"

_RULE_RE = re.compile(
    r"^(?:(?P<deny>deny)\s*:\s*)?(?P<tool>[A-Za-z_][A-Za-z0-9_]*)\((?P<pattern>.*)\)$"
)
_WRITE_TOOLS = {
    "write_file",
    "edit_file",
    "patch_file",
    "batch_copy",
    "batch_move",
    "batch_delete",
}


@dataclass(frozen=True)
class Rule:
    tool: str
    pattern: str
    effect: Effect
    raw: str


@dataclass
class LayerLoad:
    name: str
    path: Path
    rules: list[Rule] = field(default_factory=list)
    error: str | None = None
    readonly: bool = False


@dataclass
class Decision:
    effect: Effect | None = None
    error: str | None = None
    layer: str | None = None


def user_home() -> Path:
    override = (os.environ.get("MICROCODE_HOME") or "").strip()
    if override:
        return Path(override)
    return Path.home() / ".microcode"


def parse_rule(text: str) -> Rule:
    raw = str(text).strip()
    match = _RULE_RE.fullmatch(raw)
    if match is None:
        raise ValueError(f"invalid rule: {raw}")
    tool = match.group("tool")
    effect: Effect = "deny" if match.group("deny") else "allow"
    pattern = match.group("pattern")
    from microcode.workspace.mcp_wrapper import canonical_mcp_rule_tool

    canonical = canonical_command_rule_tool(canonical_mcp_rule_tool(tool))
    rendered = f"deny: {canonical}({pattern})" if effect == "deny" else f"{canonical}({pattern})"
    return Rule(tool=canonical, pattern=pattern, effect=effect, raw=rendered)


def canonical_command_rule_tool(tool: str) -> str:
    """Map the command tool onto Bash. Saved run_command(...) rules still match."""

    if tool in {"run_command", "Bash", "bash"}:
        return "Bash"
    return tool


def pattern_matches(pattern: str, text: str) -> bool:
    if "*" not in pattern and "?" not in pattern:
        return pattern == text
    parts: list[str] = []
    for char in pattern:
        if char == "*":
            parts.append(".*")
        elif char == "?":
            parts.append(".")
        else:
            parts.append(re.escape(char))
    return re.fullmatch("".join(parts), text, flags=re.DOTALL) is not None


def match_layer(rules: list[Rule], tool: str, subject: str) -> Effect | None:
    matched_allow = False
    for rule in rules:
        if canonical_command_rule_tool(rule.tool) != canonical_command_rule_tool(tool):
            continue
        if not pattern_matches(rule.pattern, subject):
            continue
        if rule.effect == "deny":
            return "deny"
        if ("*" in rule.pattern or "?" in rule.pattern) and _allow_blocked_by_shell_control(subject):
            continue
        matched_allow = True
    return "allow" if matched_allow else None


def load_yaml_rules(path: Path, layer: str) -> LayerLoad:
    loaded = LayerLoad(name=layer, path=path, readonly=layer in {"project", "user"})
    if not path.is_file():
        return loaded
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as error:
        loaded.error = f"Invalid {layer} permission file {path}: {error}"
        return loaded
    if data is None:
        return loaded
    if not isinstance(data, dict):
        loaded.error = f"Invalid {layer} permission file {path}: expected a mapping"
        return loaded
    raw_rules = data.get("rules") or []
    if not isinstance(raw_rules, list):
        loaded.error = f"Invalid {layer} permission file {path}: rules must be a list"
        return loaded
    try:
        loaded.rules = [parse_rule_item(item) for item in raw_rules]
    except ValueError as error:
        loaded.error = f"Invalid {layer} permission file {path}: {error}"
    return loaded


def parse_rule_item(item: object) -> Rule:
    if isinstance(item, str):
        return parse_rule(item)
    if isinstance(item, dict) and set(item) == {"deny"} and isinstance(item.get("deny"), str):
        return parse_rule(f"deny: {item['deny']}")
    raise ValueError(f"invalid rule: {item}")


def dump_rules(rules: list[Rule]) -> str:
    payload = {"rules": [rule.raw for rule in rules]}
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


class PermissionStore:
    """Layered allow/deny rules for this workspace."""

    def __init__(self, root: str | Path, session: Any = None) -> None:
        path = Path(root)
        if path.suffix in {".json", ".yaml", ".yml"}:
            self.cwd = path.parent.parent if path.parent.name == ".microcode" else path.parent
        else:
            self.cwd = path
        self.session = session
        self.session_store: Any = None
        self.path = self.local_path

    @property
    def local_path(self) -> Path:
        return self.cwd / ".microcode" / "permissions.local.yaml"

    @property
    def project_path(self) -> Path:
        return self.cwd / ".microcode" / "permissions.yaml"

    @property
    def user_path(self) -> Path:
        return user_home() / "permissions.yaml"

    @property
    def json_path(self) -> Path:
        return self.cwd / ".microcode" / "permissions.json"

    @property
    def session_path(self) -> Path | None:
        if self.session is None:
            return None
        return self.cwd / ".microcode" / "sessions" / f"{self.session.id}.json"

    @property
    def writes(self) -> list[str]:
        return [
            rule.pattern
            for rule in self._local_rules()
            if rule.effect == "allow" and rule.tool in _WRITE_TOOLS
        ]

    @property
    def commands(self) -> list[str]:
        return [
            rule.pattern
            for rule in self._local_rules()
            if rule.effect == "allow" and rule.tool not in _WRITE_TOOLS
        ]

    def bind_session(self, session: Any, store: Any = None) -> None:
        self.session = session
        if store is not None:
            self.session_store = store

    def is_allowed(self, kind: Kind, key: str) -> bool:
        tool, subject = tool_subject(kind, key)
        decision = self.decide(tool, subject)
        return decision.error is None and decision.effect == "allow"

    def allow(self, kind: Kind, key: str) -> bool:
        tool, subject = tool_subject(kind, key)
        return self.add_local_rule(tool, subject, "allow")

    def add_local_rule(self, tool: str, subject: str, effect: Effect = "allow") -> bool:
        rules = self._local_rules()
        raw = f"deny: {tool}({subject})" if effect == "deny" else f"{tool}({subject})"
        if any(rule.raw == raw for rule in rules):
            return False
        rules.append(parse_rule(raw))
        self._write_local(rules)
        return True

    def add_session_rule(self, tool: str, subject: str, effect: Effect = "allow") -> bool:
        if self.session is None:
            return False
        raw = f"deny: {tool}({subject})" if effect == "deny" else f"{tool}({subject})"
        current = list(getattr(self.session, "permission_rules", None) or [])
        if raw in current:
            return False
        current.append(raw)
        self.session.permission_rules = current
        self._save_session()
        return True

    def remember(self, tool: str, subject: str, persist: str | None) -> None:
        if persist == "always":
            self.add_local_rule(tool, subject, "allow")
        elif persist == "session":
            self.add_session_rule(tool, subject, "allow")

    def remove(self, kind: Kind, key: str) -> bool:
        tool, subject = tool_subject(kind, key)
        removed = self._remove_matching(self._local_rules(), tool, subject, persist="local")
        if self.session is not None:
            session_rules = self._session_rules()
            if self._remove_matching(session_rules, tool, subject, persist="session"):
                removed = True
        return removed

    def clear(self) -> None:
        self._write_local([])
        if self.session is not None:
            self.session.permission_rules = []
            self._save_session()

    def save(self) -> None:
        self._write_local(self._local_rules())

    def decide(self, tool: str, subject: str) -> Decision:
        self.migrate_json()
        for layer in self.layers():
            if layer.error:
                return Decision(error=layer.error, layer=layer.name)
            effect = match_layer(layer.rules, tool, subject)
            if effect is not None:
                return Decision(effect=effect, layer=layer.name)
        return Decision()

    def layers(self) -> list[LayerLoad]:
        session_path = self.session_path or (self.cwd / ".microcode" / "sessions")
        session_layer = LayerLoad(name="session", path=session_path)
        try:
            session_layer.rules = [parse_rule(item) for item in self._session_rule_texts()]
        except ValueError as error:
            session_layer.error = f"Invalid session permission rules: {error}"
        return [
            load_yaml_rules(self.local_path, "local"),
            session_layer,
            load_yaml_rules(self.project_path, "project"),
            load_yaml_rules(self.user_path, "user"),
        ]

    def format(self) -> str:
        self.migrate_json()
        lines: list[str] = []
        labels = {
            "local": "local",
            "session": "session",
            "project": "project (hand-edited)",
            "user": "user (hand-edited)",
        }
        for layer in self.layers():
            header = f"{labels[layer.name]}: {layer.path}"
            lines.append(header)
            if layer.error:
                lines.append(f"  {layer.error}")
                continue
            if not layer.rules:
                lines.append("  无规则")
                continue
            lines.extend(f"  {rule.raw}" for rule in layer.rules)
        return "\n".join(lines)

    def migrate_json(self) -> None:
        path = self.json_path
        if not path.is_file():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return
        writes = [str(item) for item in data.get("writes") or [] if str(item).strip()]
        commands = [str(item) for item in data.get("commands") or [] if str(item).strip()]
        rules = self._local_rules()
        existing = {rule.raw for rule in rules}
        for item in writes:
            rule = parse_rule(f"write_file({_normalize_key('write', item)})")
            if rule.raw not in existing:
                rules.append(rule)
                existing.add(rule.raw)
        for item in commands:
            tool, subject = migrated_command(item)
            rule = parse_rule(f"{tool}({subject})")
            if rule.raw not in existing:
                rules.append(rule)
                existing.add(rule.raw)
        self._write_local(rules)
        migrated = path.with_name("permissions.json.migrated")
        path.replace(migrated)

    @classmethod
    def load(cls, cwd: str | Path, session: Any = None) -> PermissionStore:
        store = cls(cwd, session=session)
        store.migrate_json()
        return store

    def _local_rules(self) -> list[Rule]:
        loaded = load_yaml_rules(self.local_path, "local")
        if loaded.error:
            return []
        return list(loaded.rules)

    def _session_rule_texts(self) -> list[str]:
        if self.session is None:
            return []
        raw = getattr(self.session, "permission_rules", None) or []
        return [str(item) for item in raw if str(item).strip()]

    def _session_rules(self) -> list[Rule]:
        return [parse_rule(item) for item in self._session_rule_texts()]

    def _write_local(self, rules: list[Rule]) -> None:
        self.local_path.parent.mkdir(parents=True, exist_ok=True)
        self.local_path.write_text(dump_rules(rules), encoding="utf-8")

    def _save_session(self) -> None:
        if self.session is not None and self.session_store is not None:
            self.session_store.save(self.session)

    def _remove_matching(
        self,
        rules: list[Rule],
        tool: str,
        subject: str,
        *,
        persist: str,
    ) -> bool:
        kept = [
            rule
            for rule in rules
            if not (rule.tool == tool and pattern_matches(rule.pattern, subject))
        ]
        if len(kept) == len(rules):
            # Also remove exact raw keys from the old write/command commands.
            kept = [
                rule
                for rule in rules
                if not (rule.pattern == subject and rule.tool == tool)
            ]
        if len(kept) == len(rules):
            return False
        if persist == "local":
            self._write_local(kept)
        elif self.session is not None:
            self.session.permission_rules = [rule.raw for rule in kept]
            self._save_session()
        return True


def tool_subject(kind: Kind, key: str, tool: str | None = None) -> tuple[str, str]:
    subject = _normalize_key(kind, key)
    if tool:
        return canonical_command_rule_tool(tool), subject
    if kind == "write":
        return "write_file", subject
    return migrated_command(subject)


def migrated_command(key: str) -> tuple[str, str]:
    text = key.strip()
    lowered = text.lower()
    if lowered.startswith("web_fetch "):
        return "web_fetch", text[len("web_fetch ") :]
    if lowered.startswith("web_search "):
        return "web_search", text[len("web_search ") :]
    if lowered.startswith("git "):
        return "git", text
    return "Bash", text


def _allow_blocked_by_shell_control(subject: str) -> bool:
    from microcode.workspace.guard import has_shell_control

    return has_shell_control(subject)


def parse_approval(decision: Any) -> tuple[bool, str | None]:
    """Return (allowed, persist). persist is once, session, always, or None."""

    if decision is True:
        return True, "once"
    if decision is False or decision is None:
        return False, None
    text = str(decision).strip().lower()
    if text in {"a", "always"}:
        return True, "always"
    if text in {"s", "session"}:
        return True, "session"
    if text in {"y", "yes", "allow"}:
        return True, "once"
    return False, None


def parse_decision(decision: Any) -> tuple[bool, bool]:
    """Return (allowed, remember). Bool callbacks stay once-only."""

    allowed, persist = parse_approval(decision)
    return allowed, persist == "always"


def normalize_permission_mode(value: object) -> str:
    text = str(value or "").strip().lower()
    return text if text in PERMISSION_MODES else DEFAULT_PERMISSION_MODE


def parse_mode_command(text: str) -> tuple[str, str]:
    """Return (action, mode) for a /mode line."""

    rest = text.strip()[len("/mode") :].strip().lower()
    if not rest:
        return "show", ""
    if rest in PERMISSION_MODES:
        return "set", rest
    return "help", ""


def format_permission_mode(mode: str) -> str:
    current = normalize_permission_mode(mode)
    labels = {
        "ask": "ask — prompt for writes and commands",
        "yes": "yes — auto-approve writes and commands this session",
        "read": "read — block writes and commands this session",
    }
    return f"permission mode: {labels[current]}"


def parse_permissions_command(text: str) -> tuple[str, str, str]:
    """Return (action, kind, key) for a /permissions line."""

    rest = text.strip()[len("/permissions") :].strip()
    if not rest:
        return "show", "", ""
    lowered = rest.lower()
    if lowered == "clear":
        return "clear", "", ""
    if lowered.startswith("remove "):
        payload = rest[7:].strip()
        kind, _, key = payload.partition(" ")
        kind = kind.strip().lower()
        key = key.strip()
        if kind in {"write", "command"} and key:
            return "remove", kind, key
        return "help", "", ""
    return "help", "", ""


def _normalize_key(kind: Kind, key: str) -> str:
    text = key.strip()
    if kind == "write":
        return text.replace("\\", "/")
    return text
