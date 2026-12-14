"""Score whether the agent makes a task's hidden tests pass.

A task is complete when its tests fail on the starter code and pass after the
agent's edits. That is the same resolved rule as SWE-bench Lite, on four small
Python fixes that run without Docker.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TASKS_DIR = ROOT / "tasks"
RESULTS_DIR = ROOT / "results"

EVAL_SYSTEM = (
    "You are MicroCode, a local coding agent. "
    "Read the named file, edit it so the requested behavior holds, and stop. "
    "Do not ask the user questions."
)


@dataclass
class Task:
    id: str
    prompt: str
    root: Path

    @property
    def workspace(self) -> Path:
        return self.root / "workspace"

    @property
    def tests(self) -> Path:
        return self.root / "tests"

    @property
    def gold(self) -> Path:
        return self.root / "gold"


@dataclass
class TaskResult:
    task_id: str
    completed: bool
    detail: str

    def to_dict(self) -> dict:
        return {"id": self.task_id, "completed": self.completed, "detail": self.detail}


@dataclass
class Report:
    results: list[TaskResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def completed(self) -> int:
        return sum(1 for item in self.results if item.completed)

    @property
    def rate(self) -> float:
        if not self.results:
            return 0.0
        return self.completed / self.total

    def to_dict(self) -> dict:
        return {
            "completed": self.completed,
            "total": self.total,
            "rate": self.rate,
            "results": [item.to_dict() for item in self.results],
        }

    def format(self) -> str:
        lines = [f"{item.task_id}: {'pass' if item.completed else 'fail'}  {item.detail}" for item in self.results]
        lines.append(f"completion rate: {self.completed}/{self.total} = {self.rate:.0%}")
        return "\n".join(lines)


def load_tasks(selected: list[str] | None = None) -> list[Task]:
    tasks: list[Task] = []
    for path in sorted(TASKS_DIR.glob("*/task.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        task = Task(id=str(data["id"]), prompt=str(data["prompt"]), root=path.parent)
        if selected and task.id not in selected:
            continue
        tasks.append(task)
    if selected:
        found = {task.id for task in tasks}
        missing = [name for name in selected if name not in found]
        if missing:
            raise SystemExit(f"unknown task: {', '.join(missing)}")
    return tasks


def tests_pass(workspace: Path, tests: Path) -> tuple[bool, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(workspace) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", str(tests), "-q", "--tb=line", "-p", "no:cacheprovider"],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    text = (completed.stdout + "\n" + completed.stderr).strip()
    tail = text[-500:] if text else f"exit {completed.returncode}"
    return completed.returncode == 0, tail


def _copy_tree(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)


def _apply_gold(task: Task, workspace: Path) -> None:
    for path in task.gold.glob("*.py"):
        shutil.copyfile(path, workspace / path.name)


def check_tasks(selected: list[str] | None = None) -> Report:
    """Confirm each starter fails and each gold fix passes. Does not call a model."""

    report = Report()
    for task in load_tasks(selected):
        with tempfile.TemporaryDirectory(prefix="microcode-eval-") as temporary:
            workspace = Path(temporary) / "workspace"
            _copy_tree(task.workspace, workspace)
            starter_ok, _starter_tail = tests_pass(workspace, task.tests)
            if starter_ok:
                report.results.append(TaskResult(task.id, False, "starter already passes"))
                continue
            _apply_gold(task, workspace)
            gold_ok, gold_tail = tests_pass(workspace, task.tests)
            if gold_ok:
                report.results.append(TaskResult(task.id, True, "gold passes"))
            else:
                report.results.append(TaskResult(task.id, False, f"gold failed: {gold_tail}"))
    return report


def _prepare_eval_env() -> None:
    os.environ["MICROCODE_DENSE_MEMORY"] = "0"
    os.environ["MICROCODE_TURN_TAPE"] = "0"
    os.environ["MICROCODE_MEMORY_RERANK"] = "0"


def run_agent_on(
    workspace: Path,
    prompt: str,
    *,
    mock: bool,
    system: str | None = None,
    max_steps: int = 20,
) -> str:
    _prepare_eval_env()
    from microcode.app.repl import run_user_turn
    from microcode.model.config import load_dotenv, load_model_config
    from microcode.model.factory import create_model_adapter
    from microcode.model.mock import MockModelAdapter
    from microcode.session.store import SessionStore
    from microcode.tools import create_default_tool_registry

    load_dotenv()
    tools = create_default_tool_registry()
    if mock:
        model = MockModelAdapter()
    else:
        config = load_model_config()
        if not config.is_configured:
            raise RuntimeError("no API key; pass --mock or fill .env")
        model = create_model_adapter(config, tools, stream=False)
    messages = [{"role": "system", "content": EVAL_SYSTEM if system is None else system}]
    store = SessionStore(str(workspace))
    session = store.create(str(workspace), messages)
    session.permission_mode = "yes"
    store.save(session)
    final = run_user_turn(
        model=model,
        tools=tools,
        messages=messages,
        user_text=prompt,
        cwd=str(workspace),
        session=session,
        store=store,
        system_prompt=None,
        max_steps=max_steps,
    )
    last = final[-1] if final else {}
    return str(last.get("content") or "")[:240]


def run_tasks(selected: list[str] | None = None, *, mock: bool = False) -> Report:
    report = Report()
    for task in load_tasks(selected):
        with tempfile.TemporaryDirectory(prefix="microcode-eval-") as temporary:
            workspace = Path(temporary) / "workspace"
            _copy_tree(task.workspace, workspace)
            starter_ok, _starter_tail = tests_pass(workspace, task.tests)
            if starter_ok:
                report.results.append(TaskResult(task.id, False, "starter already passes"))
                continue
            try:
                reply = run_agent_on(workspace, task.prompt, mock=mock)
            except Exception as error:  # noqa: BLE001
                report.results.append(TaskResult(task.id, False, f"agent error: {type(error).__name__}: {error}"))
                continue
            passed, tail = tests_pass(workspace, task.tests)
            if passed:
                report.results.append(TaskResult(task.id, True, "hidden tests passed"))
            else:
                report.results.append(TaskResult(task.id, False, f"hidden tests failed; last reply: {reply}"))
                _ = tail
    return report


def write_report(report: Report) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / "latest.json"
    path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score MicroCode task completion rate.")
    parser.add_argument("--task", action="append", default=[], help="Run one task id. Repeatable.")
    parser.add_argument("--mock", action="store_true", help="Use the offline mock model.")
    parser.add_argument("--check", action="store_true", help="Score the gold fixes. Does not call a model.")
    parser.add_argument("--list", action="store_true", help="List task ids.")
    parser.add_argument(
        "--full",
        action="store_true",
        help="Run every fresh task and every interrupted cell with the model, then print pass rates.",
    )
    parser.add_argument(
        "--continuity",
        action="store_true",
        help="Score interrupted tasks. Without --live this checks saved state only.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="With --continuity, continue each scene with a model and score the hidden tests.",
    )
    parser.add_argument("--stop", action="append", default=[], help="half_turn, bad_write, or new_session.")
    parser.add_argument(
        "--condition",
        action="append",
        default=[],
        help="empty, transcript, half_turn, rewind, memory, or full.",
    )
    args = parser.parse_args(argv)
    selected = args.task or None
    if args.list:
        for task in load_tasks(selected):
            print(task.id)
        return 0
    if args.live and not args.continuity and not args.full:
        print("--live is only used with --continuity")
        return 1
    if args.full or args.continuity:
        from evaluation.continuity import CONDITIONS, STOPS, run_continuity, write_continuity_report

        unknown_stops = [name for name in args.stop if name not in STOPS]
        unknown_conditions = [name for name in args.condition if name not in CONDITIONS]
        if unknown_stops or unknown_conditions:
            print(f"unknown stop or condition: {', '.join([*unknown_stops, *unknown_conditions])}")
            return 1
        live = args.live or args.full
        fresh: Report | None = None
        if args.full:
            fresh = run_tasks(selected, mock=args.mock)
            print(fresh.format())
            print(f"wrote {write_report(fresh)}")

        def _progress(current, _cell) -> None:
            done, total = current.completion_summary if live else current.state_summary
            mark = "pass" if _cell.task_completed else "fail"
            print(
                f"[{len(current.results)}] {_cell.task_id} {_cell.stop} {_cell.condition}: {mark}  {done}/{total}",
                flush=True,
            )
            write_continuity_report(current)

        report = run_continuity(
            selected,
            args.stop or None,
            args.condition or None,
            live=live,
            mock=args.mock,
            on_result=_progress if live else None,
        )
        print(report.format())
        print(f"wrote {write_continuity_report(report)}")
        if fresh is not None:
            print(f"从头完成率: {fresh.completed}/{fresh.total} = {fresh.rate:.0%}")
        return 0 if report.ladder_ok else 1
    report = check_tasks(selected) if args.check else run_tasks(selected, mock=args.mock)
    print(report.format())
    if not args.check:
        print(f"wrote {write_report(report)}")
    if args.check and report.rate != 1.0:
        return 1
    return 0
