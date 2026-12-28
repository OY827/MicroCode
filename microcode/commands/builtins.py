from __future__ import annotations

from microcode.commands.registry import Command, CommandRegistry, CommandType

# Types follow spec 08. Handlers stay in repl / shortcuts for this task.
_BUILTINS: tuple[Command, ...] = (
    Command("help", "Show local commands", CommandType.LOCAL, aliases=("h", "?"), usage="/help"),
    Command("status", "Snapshot of this chat", CommandType.LOCAL, aliases=("s",), usage="/status"),
    Command("replay", "Replay this chat or a saved id", CommandType.LOCAL, usage="/replay"),
    Command("tape", "Show the turn tape (model and tools)", CommandType.LOCAL, usage="/tape "),
    Command("fixture", "Save this chat as an offline pytest replay", CommandType.LOCAL, usage="/fixture"),
    Command("model", "Show or switch the model", CommandType.LOCAL_UI, usage="/model "),
    Command("cost", "Tokens and estimated spend", CommandType.LOCAL, usage="/cost"),
    Command("clear", "Save this chat and start a new session", CommandType.LOCAL_UI, usage="/clear"),
    Command("session", "Show or switch saved sessions", CommandType.LOCAL_UI, usage="/session [list|resume|new|delete]"),
    Command("resume", "Resume a saved session", CommandType.LOCAL_UI, usage="/resume [id]"),
    Command("sessions", "List recent saved sessions", CommandType.LOCAL, usage="/sessions"),
    Command("memory", "Show project and user memory indexes", CommandType.LOCAL, usage="/memory"),
    Command("skills", "List, inspect, or reload local skills", CommandType.LOCAL, usage="/skills"),
    Command("hooks", "List, inspect, or reload hooks", CommandType.LOCAL, usage="/hooks"),
    Command("mcp", "Show configured MCP servers", CommandType.LOCAL, usage="/mcp"),
    Command("permissions", "Show remembered allow rules", CommandType.LOCAL, usage="/permissions"),
    Command("todos", "Show the in-memory task list", CommandType.LOCAL, usage="/todos"),
    Command("jobs", "Show background shell jobs", CommandType.LOCAL, usage="/jobs"),
    Command("bg", "Move the current foreground sub-agent to the background", CommandType.LOCAL, usage="/bg"),
    Command("readiness", "Local checkup, no network", CommandType.LOCAL, usage="/readiness"),
    Command("init", "Scan the repo for how to test", CommandType.LOCAL, usage="/init"),
    Command("compact", "Summarize older turns", CommandType.LOCAL, aliases=("c",), usage="/compact"),
    Command("undo", "Restore the last write group", CommandType.LOCAL, usage="/undo"),
    Command("redo", "Re-apply the last undo or rewind", CommandType.LOCAL, usage="/redo"),
    Command("checkpoints", "List rewind checkpoints", CommandType.LOCAL, usage="/checkpoints"),
    Command("rewind-preview", "Show what a rewind would restore", CommandType.LOCAL, usage="/rewind-preview "),
    Command("rewind", "Restore files from a checkpoint", CommandType.LOCAL, usage="/rewind "),
    Command("mode", "Show or set permission mode", CommandType.LOCAL, usage="/mode "),
    Command("plan", "Show or set plan-only", CommandType.LOCAL_UI, aliases=("p",), usage="/plan "),
    Command("do", "Close plan-only", CommandType.LOCAL_UI, usage="/do"),
    Command("review", "Review the current git diff", CommandType.PROMPT, usage="/review "),
    Command("collapse", "Collapse expanded tool output", CommandType.LOCAL_UI, usage="/collapse"),
    Command("ls", "List one folder (no model)", CommandType.LOCAL, usage="/ls ", shortcut=True, source="shortcut"),
    Command("tree", "Show a directory tree (no model)", CommandType.LOCAL, usage="/tree ", shortcut=True, source="shortcut"),
    Command("grep", "Search files (no model)", CommandType.LOCAL, usage="/grep ", shortcut=True, source="shortcut"),
    Command("read", "Read a file (no model)", CommandType.LOCAL, usage="/read ", shortcut=True, source="shortcut"),
    Command("write", "Create or overwrite a file", CommandType.LOCAL, usage="/write ", shortcut=True, source="shortcut"),
    Command("edit", "Replace one unique string", CommandType.LOCAL, usage="/edit ", shortcut=True, source="shortcut"),
    Command("patch", "Several replacements in one file", CommandType.LOCAL, usage="/patch ", shortcut=True, source="shortcut"),
    Command("copy", "Copy a file or folder", CommandType.LOCAL, usage="/copy ", shortcut=True, source="shortcut"),
    Command("move", "Rename or move", CommandType.LOCAL, usage="/move ", shortcut=True, source="shortcut"),
    Command("delete", "Delete a file or folder", CommandType.LOCAL, usage="/delete ", shortcut=True, source="shortcut"),
    Command("cmd", "Run a shell command (no model)", CommandType.LOCAL, usage="/cmd ", shortcut=True, source="shortcut"),
    Command("git", "Inspect or commit git", CommandType.LOCAL, usage="/git ", shortcut=True, source="shortcut"),
    Command("exit", "Leave the session", CommandType.LOCAL, aliases=("quit",), usage="/exit"),
)


def build_default_registry() -> CommandRegistry:
    registry = CommandRegistry()
    for command in _BUILTINS:
        registry.register(command)
    return registry


_DEFAULT_REGISTRY: CommandRegistry | None = None


def builtin_registry() -> CommandRegistry:
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = build_default_registry()
    return _DEFAULT_REGISTRY


def default_registry() -> CommandRegistry:
    registry = builtin_registry()
    from microcode.commands.catalog import refresh_bound_commands

    refresh_bound_commands(registry)
    return registry
