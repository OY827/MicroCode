from __future__ import annotations

import os
from difflib import unified_diff
from pathlib import Path

from microcode.tools.registry import ToolContext, ToolResult
from microcode.workspace.paths import relative_workspace_path, resolve_tool_path

PROTECTED_NAMES = {".env"}
DENY_WRITE_FILES = {
    ".microcode/permissions.local.yaml",
    ".microcode/permissions.yaml",
    ".microcode/mcp.json",
    ".microcode/hooks.yaml",
    ".microcode/hooks.local.yaml",
}
DENY_WRITE_SKILLS = ".microcode/skills"
DENY_WRITE_AGENTS = ".microcode/agents"
PREVIEW_LINE_LIMIT = 80


def _deny_key(path: str) -> str:
    text = path.replace("\\", "/")
    return text.casefold() if os.name == "nt" else text


def protected_write_path(cwd: str, target: Path) -> str | None:
    """Return the workspace-relative path when a built-in write must refuse it."""

    try:
        rel = relative_workspace_path(cwd, target)
    except ValueError:
        rel = target.name
    if target.name in PROTECTED_NAMES:
        return rel
    key = _deny_key(rel)
    deny_files = {_deny_key(item) for item in DENY_WRITE_FILES}
    skills = _deny_key(DENY_WRITE_SKILLS)
    agents = _deny_key(DENY_WRITE_AGENTS)
    if key in deny_files or key == skills or key.startswith(skills + "/") or key == agents or key.startswith(agents + "/"):
        return rel
    return None


def apply_file_change(
    context: ToolContext,
    input_path: str,
    new_content: str,
    *,
    tool: str = "write_file",
) -> ToolResult:
    target = resolve_tool_path(context, input_path)
    blocked = protected_write_path(context.cwd, target)
    if blocked:
        return ToolResult(ok=False, output=f"Refusing to write protected path: {blocked}")

    old_content = ""
    existed = target.exists()
    if existed:
        if target.is_dir():
            return ToolResult(ok=False, output=f"Path is a directory: {input_path}")
        try:
            old_content = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return ToolResult(ok=False, output=f"File {input_path} appears to be binary.")
        except OSError as error:
            return ToolResult(ok=False, output=str(error))

    if old_content == new_content:
        return ToolResult(ok=True, output=f"No changes for {input_path}")

    preview = render_unified_diff(input_path, old_content, new_content)
    if context.on_write_preview:
        context.on_write_preview(input_path, preview)
    relpath = relative_workspace_path(context.cwd, target)
    revised = context.revise_write(
        input_path, new_content, preview, kind="write", key=relpath, tool=tool
    )
    if revised is None:
        return ToolResult(ok=False, output=context.reject_text(f"write to {input_path}"))
    edited = revised != new_content
    new_content = revised
    if edited:
        preview = render_unified_diff(input_path, old_content, new_content)

    if context.checkpoint is not None:
        context.checkpoint.record_target(
            context.cwd,
            target,
            existed=existed,
            content=old_content,
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new_content, encoding="utf-8")
    action = "Updated" if existed else "Created"
    note = " edited before write" if edited else ""
    return ToolResult(
        ok=True,
        output=f"{action} {input_path} ({len(new_content)} chars){note}\n\n{preview}",
    )


def render_unified_diff(
    path: str,
    old_content: str,
    new_content: str,
    *,
    max_lines: int = PREVIEW_LINE_LIMIT,
) -> str:
    diff = list(
        unified_diff(
            old_content.splitlines(),
            new_content.splitlines(),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            lineterm="",
        )
    )
    if not diff:
        return "(no textual diff)"
    if max_lines > 0 and len(diff) > max_lines:
        omitted = len(diff) - max_lines
        diff = diff[:max_lines] + [f"... ({omitted} more diff lines omitted)"]
    return "\n".join(diff)


def load_text_file(target: Path, input_path: str) -> str:
    if not target.exists():
        raise FileNotFoundError(f"File does not exist: {input_path}")
    if target.is_dir():
        raise IsADirectoryError(f"Path is a directory: {input_path}")
    return target.read_text(encoding="utf-8")
