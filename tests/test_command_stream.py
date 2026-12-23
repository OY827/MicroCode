import os
import subprocess
import threading
import time
from pathlib import Path

from microcode.agent.cancel import TurnCancel
from microcode.agent.loop import INTERRUPTED_MESSAGE, run_agent_turn
from microcode.session.jobs import JobStore
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext
from microcode.types import AgentStep, ChatMessage

STREAM_SCRIPT = """\
import time
print("stream-one", flush=True)
time.sleep(1)
print("stream-two", flush=True)
"""

SLEEPER_SCRIPT = """\
import os
import time
from pathlib import Path
Path("pid.txt").write_text(str(os.getpid()), encoding="utf-8")
print("sleeper-started", flush=True)
time.sleep(30)
"""


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        step = self._steps[min(self.calls, len(self._steps) - 1)]
        self.calls += 1
        return step


def _write_script(tmp_path: Path, name: str, body: str) -> None:
    (tmp_path / name).write_text(body, encoding="utf-8")


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        completed = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True,
            text=True,
            check=False,
        )
        return str(pid) in completed.stdout
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _wait_for_pid(tmp_path: Path, timeout: float = 5) -> int:
    deadline = time.time() + timeout
    path = tmp_path / "pid.txt"
    while time.time() < deadline:
        if path.is_file():
            text = path.read_text(encoding="utf-8").strip()
            if text.isdigit():
                return int(text)
        time.sleep(0.05)
    raise AssertionError("sleeper did not write pid.txt")


def _command_turn(tmp_path: Path, command: str, *, timeout: int | None = None, cancel=None, events=None):
    payload: dict = {"command": command}
    if timeout is not None:
        payload["timeout"] = timeout
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "run_command", "input": payload}],
            ),
            AgentStep(type="assistant", content="done"),
        ]
    )
    store = JobStore()
    try:
        return run_agent_turn(
            model=model,
            tools=create_default_tool_registry(),
            messages=[{"role": "user", "content": "run"}],
            cwd=str(tmp_path),
            permission_mode="yes",
            jobs=store,
            cancel=cancel,
            on_event=None if events is None else events.append,
        )
    finally:
        store.kill_all()


def test_foreground_command_streams_before_exit(tmp_path: Path) -> None:
    _write_script(tmp_path, "stream_demo.py", STREAM_SCRIPT)
    chunks: list[str] = []
    finished = threading.Event()

    def on_output(text: str) -> None:
        chunks.append(text)

    tools = create_default_tool_registry()
    context = ToolContext(cwd=str(tmp_path), permission_mode="yes", on_tool_output=on_output)
    box: dict = {}

    def run() -> None:
        try:
            box["result"] = tools.execute(
                "run_command",
                {"command": "python stream_demo.py", "timeout": 10},
                context,
            )
        finally:
            finished.set()

    worker = threading.Thread(target=run)
    worker.start()
    deadline = time.time() + 3
    while time.time() < deadline and "stream-one" not in "".join(chunks):
        time.sleep(0.05)
    assert "stream-one" in "".join(chunks)
    assert not finished.is_set()
    worker.join(timeout=5)
    result = box["result"]
    assert result.ok
    assert "stream-one" in result.output
    assert "stream-two" in result.output
    assert "exit_code: 0" in result.output


def test_graph_emits_command_output_before_final_summary(tmp_path: Path) -> None:
    _write_script(tmp_path, "stream_demo.py", STREAM_SCRIPT)
    events: list[dict] = []
    messages = _command_turn(tmp_path, "python stream_demo.py", timeout=10, events=events)
    outputs = [item["text"] for item in events if item.get("type") == "tool_output"]
    joined = "".join(outputs)
    assert "stream-one" in joined
    assert "stream-two" in joined
    result = next(item for item in events if item.get("type") == "tool_result")
    assert "exit_code: 0" in result["output"]
    assert messages[-1]["content"] == "done"


def test_foreground_command_cancel_kills_process(tmp_path: Path) -> None:
    _write_script(tmp_path, "sleeper.py", SLEEPER_SCRIPT)
    token = TurnCancel()
    events: list[dict] = []

    def cancel_soon() -> None:
        _wait_for_pid(tmp_path)
        token.cancel()

    threading.Thread(target=cancel_soon, daemon=True).start()
    messages = _command_turn(
        tmp_path,
        "python sleeper.py",
        timeout=20,
        cancel=token,
        events=events,
    )
    pid = _wait_for_pid(tmp_path)
    deadline = time.time() + 5
    while time.time() < deadline and _pid_alive(pid):
        time.sleep(0.05)
    assert not _pid_alive(pid)
    assert messages[-1]["content"] == INTERRUPTED_MESSAGE
    assert next(item for item in events if item["type"] == "stop")["reason"] == "cancelled"


def test_foreground_command_timeout_kills_process(tmp_path: Path) -> None:
    _write_script(tmp_path, "sleeper.py", SLEEPER_SCRIPT)
    tools = create_default_tool_registry()
    result = tools.execute(
        "run_command",
        {"command": "python sleeper.py", "timeout": 1},
        ToolContext(cwd=str(tmp_path), permission_mode="yes"),
    )
    pid = _wait_for_pid(tmp_path)
    assert not result.ok
    assert "timed out after 1 seconds" in result.output
    assert "Interrupted by user." not in result.output
    assert not _pid_alive(pid)


def test_await_job_streams_output_and_cancel_kills_process(tmp_path: Path) -> None:
    _write_script(tmp_path, "stream_demo.py", STREAM_SCRIPT.replace("time.sleep(1)", "time.sleep(8)"))
    tools = create_default_tool_registry()
    store = JobStore()
    started = tools.execute(
        "run_command",
        {"command": "python stream_demo.py", "background": True},
        ToolContext(cwd=str(tmp_path), jobs=store, permission_mode="yes"),
    )
    job_id = started.output.split()[1]
    chunks: list[str] = []
    token = TurnCancel()
    context = ToolContext(
        cwd=str(tmp_path),
        jobs=store,
        permission_mode="yes",
        cancel=token,
        on_tool_output=chunks.append,
    )

    def cancel_soon() -> None:
        deadline = time.time() + 4
        while time.time() < deadline and "stream-one" not in "".join(chunks):
            time.sleep(0.05)
        token.cancel()

    threading.Thread(target=cancel_soon, daemon=True).start()
    cancelled = False
    try:
        tools.execute("await_job", {"job_id": job_id, "timeout": 10}, context)
    except BaseException as error:
        cancelled = type(error).__name__ == "TurnCancelled"
    job = store.get(job_id)
    assert job is not None
    deadline = time.time() + 5
    while time.time() < deadline and job.running():
        time.sleep(0.05)
    try:
        assert "stream-one" in "".join(chunks)
        assert cancelled
        assert not job.running()
    finally:
        store.kill_all()


def test_background_job_survives_until_later_await(tmp_path: Path) -> None:
    store = JobStore()
    start_model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "run_command",
                        "input": {
                            "command": 'python -c "import time, pathlib; time.sleep(2); pathlib.Path(\'done.txt\').write_text(\'ok\', encoding=\'utf-8\')"',
                            "background": True,
                        },
                    }
                ],
            ),
            AgentStep(type="assistant", content="started"),
        ]
    )
    try:
        started = run_agent_turn(
            model=start_model,
            tools=create_default_tool_registry(),
            messages=[{"role": "user", "content": "start"}],
            cwd=str(tmp_path),
            permission_mode="yes",
            jobs=store,
        )
        assert started[-1]["content"] == "started"
        job = store.get("job_1")
        assert job is not None
        assert job.running()

        token = TurnCancel()

        class SlowModel:
            def next(self, messages, on_text_delta=None) -> AgentStep:
                time.sleep(1.5)
                return AgentStep(type="assistant", content="should not run")

        def cancel_soon() -> None:
            time.sleep(0.2)
            token.cancel()

        threading.Thread(target=cancel_soon, daemon=True).start()
        cancelled = run_agent_turn(
            model=SlowModel(),
            tools=create_default_tool_registry(),
            messages=[{"role": "user", "content": "cancel"}],
            cwd=str(tmp_path),
            permission_mode="yes",
            jobs=store,
            cancel=token,
        )
        assert cancelled[-1]["content"] == INTERRUPTED_MESSAGE
        collected = create_default_tool_registry().execute(
            "await_job",
            {"job_id": "job_1", "timeout": 10},
            ToolContext(cwd=str(tmp_path), jobs=store, permission_mode="yes"),
        )
        assert collected.ok
        assert (tmp_path / "done.txt").read_text(encoding="utf-8") == "ok"
    finally:
        store.kill_all()


def test_await_job_timeout_still_running(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    store = JobStore()
    context = ToolContext(cwd=str(tmp_path), jobs=store, permission_mode="yes")
    tools.execute(
        "run_command",
        {"command": 'python -c "import time; time.sleep(30)"', "background": True},
        context,
    )
    try:
        result = tools.execute("await_job", {"job_id": "job_1", "timeout": 1}, context)
        job = store.get("job_1")
        assert job is not None
        assert not result.ok
        assert "still running" in result.output
        assert job.running()
    finally:
        store.kill_all()
