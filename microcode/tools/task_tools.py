from __future__ import annotations

import json

from microcode.agents.tasks import get_task_manager
from microcode.tools.registry import ToolResult, make_tool


def _control_cwd(context) -> str:
    if hasattr(context, "control_root"):
        return context.control_root()
    return str(getattr(context, "control_cwd", "") or context.cwd)


def _task_payload(task) -> dict:
    return {
        "id": task.id,
        "name": task.name,
        "agent_type": task.agent_type,
        "status": task.status,
        "background": task.background,
        "result": task.result,
        "error": task.error,
    }


def make_task_tools():
    def list_run(_input, context):
        tasks = [_task_payload(item) for item in get_task_manager(_control_cwd(context)).list()]
        return ToolResult(ok=True, output=json.dumps(tasks, ensure_ascii=False))

    def get_run(input_data, context):
        task_id = str(input_data.get("id") or input_data.get("task_id") or "").strip()
        if not task_id:
            raise ValueError("id is required")
        task = get_task_manager(_control_cwd(context)).get(task_id)
        if task is None:
            return ToolResult(ok=False, output=f"Unknown task: {task_id}")
        return ToolResult(ok=True, output=json.dumps(_task_payload(task), ensure_ascii=False))

    def create_run(input_data, context):
        name = str(input_data.get("name") or "task").strip() or "task"
        agent_type = str(input_data.get("agent_type") or "general").strip() or "general"
        task = get_task_manager(_control_cwd(context)).create(
            name=name,
            agent_type=agent_type,
            background=True,
        )
        task.status = str(input_data.get("status") or "pending")
        return ToolResult(ok=True, output=json.dumps(_task_payload(task), ensure_ascii=False))

    def update_run(input_data, context):
        task_id = str(input_data.get("id") or input_data.get("task_id") or "").strip()
        if not task_id:
            raise ValueError("id is required")
        fields = {}
        for key in ("name", "status", "result", "error"):
            if key in input_data and input_data[key] is not None:
                fields[key] = input_data[key]
        task = get_task_manager(_control_cwd(context)).update(task_id, **fields)
        if task is None:
            return ToolResult(ok=False, output=f"Unknown task: {task_id}")
        return ToolResult(ok=True, output=json.dumps(_task_payload(task), ensure_ascii=False))

    return [
        make_tool(
            name="TaskList",
            description="List background sub-agent tasks.",
            input_schema={"type": "object", "properties": {}},
            validator=lambda value: value if isinstance(value, dict) else {},
            run=list_run,
        ),
        make_tool(
            name="TaskGet",
            description="Get one background sub-agent task by id.",
            input_schema={
                "type": "object",
                "properties": {"id": {"type": "string"}, "task_id": {"type": "string"}},
            },
            validator=lambda value: value if isinstance(value, dict) else {},
            run=get_run,
        ),
        make_tool(
            name="TaskCreate",
            description="Create a background task record.",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "agent_type": {"type": "string"},
                    "status": {"type": "string"},
                },
            },
            validator=lambda value: value if isinstance(value, dict) else {},
            run=create_run,
        ),
        make_tool(
            name="TaskUpdate",
            description="Update a background task record.",
            input_schema={
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "task_id": {"type": "string"},
                    "name": {"type": "string"},
                    "status": {"type": "string"},
                    "result": {"type": "string"},
                    "error": {"type": "string"},
                },
            },
            validator=lambda value: value if isinstance(value, dict) else {},
            run=update_run,
        ),
    ]
