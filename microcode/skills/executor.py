from __future__ import annotations

from typing import Any

from microcode.skills.activation import activate_skill
from microcode.skills.loader import get_loader
from microcode.skills.parser import SkillDef, substitute_arguments
from microcode.types import ChatMessage

FORK_MAX_STEPS = 20
FORK_RECENT_COUNT = 5
FORK_SUMMARY_CHARS = 200


def render_skill_body(skill: SkillDef, arguments: str) -> str:
    return substitute_arguments(skill.prompt_body, arguments)


def format_skill_tool_result(skill: SkillDef, body: str) -> str:
    path = str(skill.source_path) if skill.source_path is not None else ""
    return "\n".join(
        [
            f"SKILL: {skill.name}",
            f"PATH: {path}",
            "",
            body,
        ]
    )


def next_inline_call_id(name: str, messages: list[ChatMessage]) -> str:
    prefix = f"skill-inline-{name}-"
    count = 0
    for message in messages:
        if message.get("role") != "assistant_tool_call":
            continue
        tool_id = str(message.get("toolUseId") or "")
        if tool_id.startswith(prefix):
            count += 1
    return f"{prefix}{count + 1}"


def build_inline_messages(
    *,
    cwd: str,
    user_text: str,
    skill: SkillDef,
    arguments: str,
    messages: list[ChatMessage],
) -> list[ChatMessage]:
    body = render_skill_body(skill, arguments)
    output = format_skill_tool_result(skill, body)
    call_id = next_inline_call_id(skill.name, messages)
    activate_skill(cwd, skill.name, output)
    return [
        {"role": "user", "content": user_text},
        {
            "role": "assistant_tool_call",
            "toolUseId": call_id,
            "toolName": "load_skill",
            "input": {"name": skill.name},
        },
        {
            "role": "tool_result",
            "toolUseId": call_id,
            "toolName": "load_skill",
            "content": output,
        },
    ]


def load_skill_for_command(cwd: str, name: str) -> SkillDef | None:
    return get_loader(cwd).get(name)


FORK_SYSTEM_PROMPT = (
    "You are executing a skill in an isolated conversation. "
    "Follow the skill instructions and return the final result. "
    "Do not spawn another sub-agent."
)


def message_body(message: ChatMessage) -> str:
    return str(message.get("content") or "").strip()


def recent_context_messages(messages: list[ChatMessage]) -> list[ChatMessage]:
    chosen: list[ChatMessage] = []
    for message in messages:
        role = message.get("role")
        if role in {"system", "tool_result"}:
            continue
        if not message_body(message):
            continue
        chosen.append({"role": role, "content": message_body(message)})
    return chosen[-FORK_RECENT_COUNT:]


def full_context_summary(messages: list[ChatMessage]) -> str:
    lines: list[str] = []
    for message in messages:
        if message.get("role") == "system":
            continue
        body = message_body(message)
        if not body:
            continue
        clipped = body[:FORK_SUMMARY_CHARS]
        lines.append(f"{message.get('role')}: {clipped}")
    if not lines:
        return ""
    return "Main conversation summary:\n" + "\n".join(lines)


def build_fork_messages(
    *,
    skill: SkillDef,
    arguments: str,
    history: list[ChatMessage],
) -> list[ChatMessage]:
    child: list[ChatMessage] = [{"role": "system", "content": FORK_SYSTEM_PROMPT}]
    if skill.context == "recent":
        child.extend(recent_context_messages(history))
    elif skill.context == "full":
        summary = full_context_summary(history)
        if summary:
            child.append({"role": "user", "content": summary})
    child.append({"role": "user", "content": render_skill_body(skill, arguments)})
    return child


def last_assistant_text(messages: list[ChatMessage]) -> str:
    for message in reversed(messages):
        if message.get("role") == "assistant" and message_body(message):
            return message_body(message)
    return ""


def activate_fork_skill(cwd: str, skill: SkillDef, arguments: str) -> str:
    body = render_skill_body(skill, arguments)
    output = format_skill_tool_result(skill, body)
    activate_skill(cwd, skill.name, output)
    return output


def run_fork_skill(
    *,
    skill: SkillDef,
    arguments: str,
    history: list[ChatMessage],
    model: Any,
    tools: Any,
    cwd: str,
    plan_only: bool = False,
    permission_mode: str = "ask",
    on_tool_start=None,
    on_tool_result=None,
    on_write_preview=None,
    on_approve=None,
    on_revise_write=None,
    checkpoint=None,
    permissions=None,
    todos=None,
    jobs=None,
    tape=None,
    cancel=None,
) -> str:
    from microcode.agents.executor import _nested_context, run_skill_or_hook_agent

    activate_fork_skill(cwd, skill, arguments)
    summary = run_skill_or_hook_agent(
        messages=build_fork_messages(skill=skill, arguments=arguments, history=history),
        context=_nested_context(
            cwd=cwd,
            model=model,
            permission_mode=permission_mode,
            plan_only=plan_only,
            on_tool_start=on_tool_start,
            on_tool_result=on_tool_result,
            on_write_preview=on_write_preview,
            on_approve=on_approve,
            on_revise_write=on_revise_write,
            checkpoint=checkpoint,
            permissions=permissions,
            todos=todos,
            jobs=jobs,
            tape=tape,
            cancel=cancel,
        ),
        parent_tools=tools,
        max_steps=FORK_MAX_STEPS,
        plan_only=plan_only,
        permission_mode=permission_mode,
        prefix=f"skill:{skill.name}",
    )
    return summary or "Fork skill finished without a reply."


async def arun_fork_skill(
    *,
    skill: SkillDef,
    arguments: str,
    history: list[ChatMessage],
    model: Any,
    tools: Any,
    cwd: str,
    plan_only: bool = False,
    permission_mode: str = "ask",
    on_tool_start=None,
    on_tool_result=None,
    on_write_preview=None,
    on_approve=None,
    on_revise_write=None,
    checkpoint=None,
    permissions=None,
    todos=None,
    jobs=None,
    tape=None,
    cancel=None,
) -> str:
    from microcode.agents.executor import _nested_context, arun_skill_or_hook_agent

    activate_fork_skill(cwd, skill, arguments)
    summary = await arun_skill_or_hook_agent(
        messages=build_fork_messages(skill=skill, arguments=arguments, history=history),
        context=_nested_context(
            cwd=cwd,
            model=model,
            permission_mode=permission_mode,
            plan_only=plan_only,
            on_tool_start=on_tool_start,
            on_tool_result=on_tool_result,
            on_write_preview=on_write_preview,
            on_approve=on_approve,
            on_revise_write=on_revise_write,
            checkpoint=checkpoint,
            permissions=permissions,
            todos=todos,
            jobs=jobs,
            tape=tape,
            cancel=cancel,
        ),
        parent_tools=tools,
        max_steps=FORK_MAX_STEPS,
        plan_only=plan_only,
        permission_mode=permission_mode,
        prefix=f"skill:{skill.name}",
    )
    return summary or "Fork skill finished without a reply."
