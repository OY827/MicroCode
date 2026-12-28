from __future__ import annotations

from microcode.workspace.guard import refuse_command
from microcode.session.jobs import format_command_output, jobs_from
from microcode.tools.process import emit_tool_output, run_streaming
from microcode.tools.registry import ToolResult, make_tool
from microcode.workspace.paths import resolve_tool_path

DEFAULT_TIMEOUT = 30
MAX_TIMEOUT = 120


def _validate(input_data: dict) -> dict:
    command = input_data.get("command")
    if not isinstance(command, str) or not command.strip():
        raise ValueError("command is required")
    timeout = int(input_data.get("timeout", DEFAULT_TIMEOUT))
    if timeout < 1:
        raise ValueError("timeout must be >= 1")
    cwd = input_data.get("cwd")
    if cwd is not None and not isinstance(cwd, str):
        raise ValueError("cwd must be a string")
    background = input_data.get("background", False)
    if isinstance(background, str):
        background = background.strip().lower() in {"1", "true", "yes"}
    else:
        background = bool(background)
    return {
        "command": command.strip(),
        "timeout": min(timeout, MAX_TIMEOUT),
        "cwd": cwd,
        "background": background,
    }


def _run(input_data: dict, context) -> ToolResult:
    blocked = refuse_command(input_data["command"])
    if blocked:
        return ToolResult(ok=False, output=blocked)

    workdir = context.cwd
    if input_data.get("cwd"):
        workdir = str(resolve_tool_path(context, input_data["cwd"]))

    kind = "background command" if input_data["background"] else "command"
    summary = (
        f"Run {kind} in {workdir} (timeout {input_data['timeout']}s):\n"
        f"{input_data['command']}"
    )
    if not context.approve(summary, kind="command", key=input_data["command"], tool="Bash"):
        return ToolResult(ok=False, output=context.reject_text(f"command: {input_data['command']}"))

    if input_data["background"]:
        job = jobs_from(context).start(input_data["command"], workdir)
        return ToolResult(
            ok=True,
            output=(
                f"started {job.id}\n"
                f"command: {job.command}\n"
                "Use await_job with this id to collect stdout/stderr."
            ),
        )

    try:
        completed = run_streaming(
            command=input_data["command"],
            cwd=workdir,
            timeout=input_data["timeout"],
            cancel=getattr(context, "cancel", None),
            on_output=lambda chunk: emit_tool_output(context, chunk),
        )
    except OSError as error:
        return ToolResult(ok=False, output=str(error))

    if completed.timed_out:
        output = (
            f"Command timed out after {input_data['timeout']} seconds: "
            f"{input_data['command']}"
        )
        kept = format_command_output(completed.stdout.strip(), completed.stderr.strip(), -1)
        if completed.stdout.strip() or completed.stderr.strip():
            output = f"{output}\n{kept}"
        return ToolResult(ok=False, output=output)

    output = format_command_output(
        completed.stdout.strip(), completed.stderr.strip(), int(completed.returncode or 0)
    )
    return ToolResult(ok=completed.returncode == 0, output=output)


bash_tool = make_tool(
    name="Bash",
    description=(
        "Run a shell command in the workspace. Pipes, &&, and redirection are allowed. "
        "The command runs through the platform shell: /bin/sh on POSIX and cmd.exe on Windows. "
        "On Windows use cmd.exe syntax such as dir, type, copy, and del instead of ls, cat, cp, and rm; "
        "use powershell -NoProfile -Command for PowerShell features. "
        "Use this to run tests or scripts after editing files. Default timeout is 30 seconds. "
        "Set background=true to start the command and return a job id immediately; "
        "collect output later with await_job. Destructive git/disk commands are refused."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "command": {"type": "string"},
            "cwd": {"type": ["string", "null"], "default": None},
            "timeout": {"type": "integer", "default": DEFAULT_TIMEOUT},
            "background": {"type": "boolean", "default": False},
        },
        "required": ["command"],
    },
    validator=_validate,
    run=_run,
)
