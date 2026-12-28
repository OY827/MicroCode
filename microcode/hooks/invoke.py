from __future__ import annotations

from typing import Any

from microcode.hooks.runtime import current_runtime, fire, get_runtime, reject_tool
from microcode.tools.registry import ToolContext, ToolRegistry, ToolResult

WRITE_TOOLS = {
    "write_file",
    "edit_file",
    "patch_file",
    "batch_copy",
    "batch_move",
    "batch_delete",
}


def invoke_tool(
    tools: ToolRegistry,
    tool_name: str,
    input_data: Any,
    context: ToolContext,
    *,
    plan_only: bool = False,
) -> ToolResult:
    if tool_name == "run_command":
        tool_name = "Bash"
    catalog = tools.mcp_catalog
    if catalog is not None and catalog.is_hidden(tool_name):
        if catalog.is_mcp_tool(tool_name):
            return ToolResult(
                ok=False,
                output=(
                    f"MCP tool {tool_name} is not discovered. "
                    f"Call ToolSearch with query 'select:{tool_name}' first."
                ),
            )
        return ToolResult(
            ok=False,
            output=(
                f"{tool_name} is not discovered. "
                f"Call ToolSearch with query 'select:{tool_name}' first."
            ),
        )
    if tools.find(tool_name) is None:
        return ToolResult(ok=False, output=f"Unknown tool: {tool_name}")

    args = input_data if isinstance(input_data, dict) else {}
    from microcode.agents.runtime import current_turn
    from microcode.agents.filter import explore_command_allowed

    turn = current_turn()
    nested_block = _blocked_nested_team_tool(tool_name, turn, context)
    if nested_block is not None:
        return nested_block
    if turn.get("nested") and str(turn.get("agent_type") or "") == "explore":
        if tool_name in {"Bash", "git"} and not explore_command_allowed(tool_name, args):
            return ToolResult(ok=False, output=f"Explore cannot run this {tool_name} call.")
    plan_block = _blocked_by_teammate_plan(tool_name, args, context)
    if plan_block is not None:
        return plan_block
    blocked = _blocked_before_hooks(tool_name, args, context, plan_only=plan_only)
    if blocked is not None:
        return blocked

    from microcode.agents.runtime import bind_turn

    bind_turn(tools=tools, plan_only=plan_only)
    control_cwd = context.control_root() if hasattr(context, "control_root") else context.cwd
    runtime = current_runtime() or get_runtime(control_cwd)
    runtime.tape = context.tape
    runtime.tools = tools
    runtime.permissions = context.permissions
    runtime.permission_mode = context.permission_mode
    runtime.plan_only = plan_only
    runtime.model = context.model
    rejected = reject_tool(tool_name, args, runtime)
    if rejected:
        return ToolResult(ok=False, output=rejected)

    result = tools.execute(tool_name, input_data, context)
    fire(
        "post_tool_use",
        cwd=control_cwd,
        runtime=runtime,
        tool_name=tool_name,
        tool_args=args,
        error="" if result.ok else result.output,
    )
    if result.ok and tool_name in WRITE_TOOLS:
        fire(
            "file_change",
            cwd=control_cwd,
            runtime=runtime,
            tool_name=tool_name,
            tool_args=args,
            file_path=str(args.get("path") or args.get("destination") or ""),
        )
    return result


def _blocked_nested_team_tool(tool_name: str, turn: dict, context: ToolContext) -> ToolResult | None:
    if not turn.get("nested") or turn.get("teammate_id"):
        return None
    from microcode.agents.models import TASK_TOOLS, TEAM_LEAD_TOOLS

    if tool_name in TEAM_LEAD_TOOLS:
        return ToolResult(ok=False, output=f"Nested agents cannot call {tool_name}.")
    if tool_name in TASK_TOOLS:
        control = context.control_root() if hasattr(context, "control_root") else context.cwd
        from microcode.teams.manager import get_team_manager

        if get_team_manager(control).has_active_team():
            return ToolResult(ok=False, output=f"Nested agents cannot call {tool_name} while a team is active.")
    return None


def _blocked_by_teammate_plan(tool_name: str, args: dict, context: ToolContext) -> ToolResult | None:
    from microcode.agents.models import READ_ONLY_TOOLS, TASK_TOOLS, WRITE_TOOLS
    from microcode.agents.runtime import current_turn
    from microcode.teams.manager import get_team_manager
    from microcode.workspace.guard import is_safe_command

    turn = current_turn()
    teammate_id = str(turn.get("teammate_id") or "").strip()
    if not teammate_id:
        return None
    control = context.control_root() if hasattr(context, "control_root") else context.cwd
    member = get_team_manager(control).find_member(teammate_id)
    required = bool(turn.get("plan_mode_required") or (member.plan_mode_required if member else False))
    approved = bool(member.plan_approved) if member is not None else bool(turn.get("plan_approved"))
    if not required or approved:
        return None
    if tool_name in READ_ONLY_TOOLS or tool_name in TASK_TOOLS or tool_name in {"SendMessage", "load_skill", "ToolSearch"}:
        return None
    if tool_name in WRITE_TOOLS:
        return ToolResult(
            ok=False,
            output="plan_mode_required: wait for Lead plan_approval_response before changing files.",
        )
    if tool_name == "Bash" and is_safe_command(str(args.get("command") or "")):
        return None
    if tool_name == "git" and str(args.get("action") or "").strip() in {"status", "diff", "log"}:
        return None
    if tool_name in {"web_search", "web_fetch", "todo_write"}:
        return None
    return ToolResult(
        ok=False,
        output="plan_mode_required: wait for Lead plan_approval_response before running non-read-only commands.",
    )


def _blocked_before_hooks(
    tool_name: str,
    args: dict,
    context: ToolContext,
    *,
    plan_only: bool,
) -> ToolResult | None:
    from microcode.session.permissions import normalize_permission_mode, tool_subject
    from microcode.agents.models import PLAN_ONLY_AGENT_TYPES, READ_ONLY_TOOLS, normalize_agent_type

    if plan_only and tool_name == "TeamCreate":
        from microcode.session.plan import blocked_plan_output

        return ToolResult(
            ok=False,
            output=blocked_plan_output({"toolName": tool_name, "input": args}),
        )
    if plan_only and tool_name == "Agent":
        agent_type = normalize_agent_type(str(args.get("subagent_type") or ""))
        background = bool(args.get("run_in_background"))
        teammate_name = str(args.get("name") or "").strip()
        if teammate_name and agent_type not in PLAN_ONLY_AGENT_TYPES:
            from microcode.session.plan import blocked_plan_output

            return ToolResult(
                ok=False,
                output=blocked_plan_output({"toolName": tool_name, "input": args}),
            )
        if background or agent_type not in PLAN_ONLY_AGENT_TYPES:
            from microcode.session.plan import blocked_plan_output

            return ToolResult(
                ok=False,
                output=blocked_plan_output({"toolName": tool_name, "input": args}),
            )
        return None
    if plan_only and tool_name not in READ_ONLY_TOOLS:
        from microcode.session.plan import blocked_plan_output

        return ToolResult(
            ok=False,
            output=blocked_plan_output({"toolName": tool_name, "input": args}),
        )
    if normalize_permission_mode(context.permission_mode) == "read" and tool_name not in READ_ONLY_TOOLS:
        return ToolResult(ok=False, output=f"Read-only mode: {tool_name} blocked this session.")
    if context.permissions is None:
        return None
    kind, key = _permission_target(tool_name, args)
    if not key:
        return None
    decided_tool, subject = tool_subject(kind, key, tool_name)
    decided = context.permissions.decide(decided_tool, subject)
    if decided.error:
        return ToolResult(ok=False, output=decided.error)
    if decided.effect == "deny":
        return ToolResult(ok=False, output=f"Permission denied by {decided.layer} rule")
    return None


def _permission_target(tool_name: str, args: dict) -> tuple[str, str]:
    if tool_name in WRITE_TOOLS:
        path = str(args.get("path") or args.get("destination") or "")
        return "write", path
    if tool_name == "Bash":
        return "command", str(args.get("command") or "")
    return "command", ""
