"""Interrupted-task evaluation.

Two scores stay separate. State recovery checks that a saved half-turn,
write checkpoint, or project note is still there. Task completion asks a
model to continue from that scene; the hidden tests must go from failing
to passing. The harness never writes the fix itself.
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from evaluation.harness import (
    RESULTS_DIR,
    Task,
    _copy_tree,
    _prepare_eval_env,
    load_tasks,
    tests_pass,
)

STOPS = ("half_turn", "bad_write", "new_session")
CONDITIONS = ("empty", "transcript", "half_turn", "rewind", "memory", "full")

STOP_LABELS = {
    "half_turn": "半轮",
    "bad_write": "写坏",
    "new_session": "换会话",
}
CONDITION_LABELS = {
    "empty": "空",
    "transcript": "记录",
    "half_turn": "半轮",
    "rewind": "回退",
    "memory": "记忆",
    "full": "齐全",
}

_KEEP = {
    "empty": frozenset(),
    "transcript": frozenset({"transcript"}),
    "half_turn": frozenset({"half_turn"}),
    "rewind": frozenset({"rewind"}),
    "memory": frozenset({"memory"}),
    "full": frozenset({"transcript", "half_turn", "rewind", "memory"}),
}

REGRESSED_MARK = "\n# regressed\n"
THINKING_SIGNATURE = "eval-continuity"
PENDING_THINKING = [
    {
        "type": "thinking",
        "thinking": "The requested behavior is still wrong.",
        "signature": THINKING_SIGNATURE,
    }
]
SESSION_ID = "continuity"
CONTINUE_TEXT = "继续完成刚才的任务。"
MEMORY_TEXT = "继续未完成的任务。"


def expects_state(stop: str, condition: str) -> bool:
    """Which cells should get the interrupted state back, before any model runs."""

    if stop == "half_turn":
        return condition in {"half_turn", "full"}
    if stop == "bad_write":
        return condition in {"rewind", "full"}
    if stop == "new_session":
        return condition in {"memory", "full"}
    raise ValueError(f"unknown stop: {stop}")


@dataclass
class Scene:
    task: Task
    workspace: Path
    relative_path: str
    starter: str
    kept: frozenset[str]
    paused_messages: list[dict] = field(default_factory=list)
    home: Path | None = None

    @property
    def source(self) -> Path:
        return self.workspace / self.relative_path


@dataclass
class CellResult:
    task_id: str
    stop: str
    condition: str
    state_restored: bool
    expected_state: bool
    task_completed: bool | None = None
    detail: str = ""

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "stop": self.stop,
            "condition": self.condition,
            "state_restored": self.state_restored,
            "expected_state": self.expected_state,
            "task_completed": self.task_completed,
            "detail": self.detail,
        }


@dataclass
class ContinuityReport:
    results: list[CellResult] = field(default_factory=list)
    ran_completion: bool = False

    def cells(self, stop: str, condition: str) -> list[CellResult]:
        return [item for item in self.results if item.stop == stop and item.condition == condition]

    def state_rate(self, stop: str, condition: str) -> tuple[int, int]:
        rows = self.cells(stop, condition)
        return sum(1 for item in rows if item.state_restored), len(rows)

    def completion_rate(self, stop: str, condition: str) -> tuple[int, int]:
        rows = self.cells(stop, condition)
        return sum(1 for item in rows if item.task_completed), len(rows)

    def _split(self, *, restored: bool) -> tuple[int, int]:
        rows = [item for item in self.results if item.state_restored is restored]
        return sum(1 for item in rows if item.task_completed), len(rows)

    @property
    def state_summary(self) -> tuple[int, int]:
        return sum(1 for item in self.results if item.state_restored), len(self.results)

    @property
    def completion_summary(self) -> tuple[int, int]:
        return sum(1 for item in self.results if item.task_completed), len(self.results)

    @property
    def completion_when_restored(self) -> tuple[int, int]:
        return self._split(restored=True)

    @property
    def completion_when_missing(self) -> tuple[int, int]:
        return self._split(restored=False)

    @property
    def ladder_ok(self) -> bool:
        return all(item.state_restored == item.expected_state for item in self.results)

    def to_dict(self) -> dict:
        state = {}
        completion = {} if self.ran_completion else None
        for stop in STOPS:
            state[stop] = {}
            if completion is not None:
                completion[stop] = {}
            for condition in CONDITIONS:
                restored, total = self.state_rate(stop, condition)
                state[stop][condition] = {"restored": restored, "total": total}
                if completion is not None:
                    done, _total = self.completion_rate(stop, condition)
                    completion[stop][condition] = {"completed": done, "total": total}
        state_done, state_total = self.state_summary
        payload = {
            "ladder_ok": self.ladder_ok,
            "state_restored": state_done,
            "state_total": state_total,
            "state_rate": _ratio(state_done, state_total),
            "state": state,
            "completion": completion,
            "results": [item.to_dict() for item in self.results],
        }
        if self.ran_completion:
            done, total = self.completion_summary
            restored_done, restored_total = self.completion_when_restored
            missing_done, missing_total = self.completion_when_missing
            payload.update(
                {
                    "completed": done,
                    "completion_total": total,
                    "completion_rate": _ratio(done, total),
                    "completed_when_restored": restored_done,
                    "restored_total": restored_total,
                    "completion_rate_when_restored": _ratio(restored_done, restored_total),
                    "completed_when_missing": missing_done,
                    "missing_total": missing_total,
                    "completion_rate_when_missing": _ratio(missing_done, missing_total),
                }
            )
        return payload

    def format(self) -> str:
        state_done, state_total = self.state_summary
        lines = [_rate_line("状态恢复通过率", state_done, state_total)]
        if self.ran_completion:
            done, total = self.completion_summary
            restored_done, restored_total = self.completion_when_restored
            missing_done, missing_total = self.completion_when_missing
            lines.append(_rate_line("任务完成通过率", done, total))
            lines.append(_rate_line("现场已恢复时的任务完成率", restored_done, restored_total))
            lines.append(_rate_line("现场缺失时的任务完成率", missing_done, missing_total))
        else:
            lines.append("任务完成通过率: 未跑模型")
        lines.append("状态恢复")
        lines.extend(_grid(self, "state"))
        if self.ran_completion:
            lines.append("任务完成")
            lines.extend(_grid(self, "completion"))
        if not self.ladder_ok:
            lines.append("状态恢复与条件阶梯不一致")
        return "\n".join(lines)


def _ratio(done: int, total: int) -> float | None:
    if total == 0:
        return None
    return done / total


def _rate_line(label: str, done: int, total: int) -> str:
    if total == 0:
        return f"{label}: 无样本"
    return f"{label}: {done}/{total} = {done / total:.0%}"


def _grid(report: ContinuityReport, kind: str) -> list[str]:
    lines = []
    for stop in STOPS:
        bits = []
        for condition in CONDITIONS:
            if kind == "state":
                done, total = report.state_rate(stop, condition)
            else:
                done, total = report.completion_rate(stop, condition)
            if total == 0:
                continue
            bits.append(f"{CONDITION_LABELS[condition]} {done}/{total}")
        if bits:
            lines.append(f"{STOP_LABELS[stop]}: " + "  ".join(bits))
    return lines


def _source_name(task: Task) -> str:
    files = sorted(path.name for path in task.workspace.glob("*.py"))
    if len(files) != 1:
        raise RuntimeError(f"{task.id} needs one workspace Python file, found {files}")
    return files[0]


def _transcript(prompt: str) -> list[dict]:
    from evaluation.harness import EVAL_SYSTEM

    return [
        {"role": "system", "content": EVAL_SYSTEM},
        {"role": "user", "content": prompt},
    ]


def _memory(scene: Scene):
    from microcode.memory.store import ProjectMemory

    home = scene.home or (scene.workspace / "_memory_home")
    home.mkdir(parents=True, exist_ok=True)
    return ProjectMemory(scene.workspace, home=home)


def _save_session(scene: Scene, messages: list[dict]):
    from microcode.session.store import Session, SessionStore

    store = SessionStore(scene.workspace)
    stamp = "2026-01-01T00:00:00Z"
    session = Session(
        id=SESSION_ID,
        cwd=str(scene.workspace),
        created_at=stamp,
        updated_at=stamp,
        messages=list(messages),
        permission_mode="yes",
    )
    store.save(session)
    return session, store


def _seed_paused_read(scene: Scene, messages: list[dict]) -> None:
    from langgraph.errors import GraphRecursionError

    from microcode.agent.graph import compile_turn_graph
    from microcode.model.messages import to_langchain_messages
    from microcode.session.graph_store import open_graph_saver
    from microcode.tools import create_default_tool_registry
    from microcode.types import AgentStep

    class _PauseOnRead:
        def next(self, _messages, on_text_delta=None) -> AgentStep:
            return AgentStep(
                type="tool_calls",
                thinking=list(PENDING_THINKING),
                calls=[
                    {
                        "id": "pending-read",
                        "toolName": "read_file",
                        "input": {"path": scene.relative_path},
                    }
                ],
            )

    with open_graph_saver(str(scene.workspace)) as saver:
        app = compile_turn_graph(
            model=_PauseOnRead(),
            tools=create_default_tool_registry(),
            cwd=str(scene.workspace),
            permission_mode="yes",
            checkpointer=saver,
        )
        config = {"configurable": {"thread_id": SESSION_ID}, "recursion_limit": 1}
        try:
            app.invoke(
                {
                    "messages": to_langchain_messages(messages),
                    "step": 0,
                    "pending": [],
                    "route": "model",
                    "outputs": None,
                },
                config=config,
            )
        except GraphRecursionError:
            paused = app.get_state(config)
        else:
            raise RuntimeError("half-turn seed ran past the pending tool")
    if paused.next != ("tools",):
        raise RuntimeError(f"half-turn stopped at {paused.next}, expected the tools node")


def _note_present(scene: Scene) -> bool:
    memory = _memory(scene)
    return any(scene.task.prompt in note.content for note in memory.list_notes("project"))


def _pending_read_kept(scene: Scene) -> bool:
    from microcode.session.graph_store import checkpoint_path, open_graph_saver

    cwd = str(scene.workspace)
    if not checkpoint_path(cwd).is_file():
        return False
    with open_graph_saver(cwd) as saver:
        saved = saver.get_tuple({"configurable": {"thread_id": SESSION_ID}})
    if saved is None:
        return False
    pending = (saved.checkpoint or {}).get("channel_values", {}).get("pending") or []
    if not pending:
        return False
    call = pending[0]
    thinking = call.get("thinking") or []
    signed = any(
        isinstance(block, dict) and block.get("type") == "thinking" and block.get("signature") == THINKING_SIGNATURE
        for block in thinking
    )
    return call.get("toolName") == "read_file" and signed


def prepare_scene(task: Task, workspace: Path, condition: str) -> Scene:
    """Copy the starter, regress the file, then keep only this condition's artifacts."""

    if condition not in _KEEP:
        raise ValueError(f"unknown condition: {condition}")
    kept = _KEEP[condition]
    _copy_tree(task.workspace, workspace)
    relative = _source_name(task)
    source = workspace / relative
    starter = source.read_text(encoding="utf-8")
    source.write_text(starter + REGRESSED_MARK, encoding="utf-8")
    scene = Scene(
        task=task,
        workspace=workspace,
        relative_path=relative,
        starter=starter,
        kept=kept,
        paused_messages=_transcript(task.prompt),
        home=workspace / "_memory_home",
    )
    session, store = _save_session(scene, list(scene.paused_messages) if "transcript" in kept else [])
    if "half_turn" in kept:
        _seed_paused_read(scene, scene.paused_messages)
    else:
        scene.paused_messages = []
    if "rewind" in kept:
        from microcode.session.checkpoint import WriteCheckpoint, remember_write_group, rewind_writes

        checkpoint = WriteCheckpoint()
        checkpoint.record(relative, existed=True, content=starter)
        remember_write_group(session, checkpoint)
        store.save(session)
        before = source.read_text(encoding="utf-8")
        if before == starter:
            raise RuntimeError("regressed file matches the checkpoint")
        rewind_writes(session=session, store=store, cwd=str(workspace))
    if "memory" in kept:
        _memory(scene).create_note(
            "project",
            "project_knowledge",
            "Task memory",
            task.prompt,
            task.prompt,
        )
    if "transcript" not in kept:
        session.messages = []
        store.save(session)
    return scene


def state_restored(scene: Scene, stop: str) -> bool:
    if stop == "half_turn":
        return _pending_read_kept(scene)
    if stop == "bad_write":
        return scene.source.read_text(encoding="utf-8") == scene.starter
    if stop == "new_session":
        return _note_present(scene)
    raise ValueError(f"unknown stop: {stop}")


def messages_for_continuation(scene: Scene) -> list[dict]:
    from evaluation.harness import EVAL_SYSTEM

    if "half_turn" in scene.kept or "transcript" in scene.kept:
        messages = [dict(item) for item in _transcript(scene.task.prompt)]
    else:
        messages = []
    system_text = EVAL_SYSTEM
    if "memory" in scene.kept:
        index = _memory(scene).index_text()
        system_text = f"{EVAL_SYSTEM}\n\n{index}" if index else EVAL_SYSTEM
    system = {"role": "system", "content": system_text}
    if messages and messages[0].get("role") == "system":
        messages[0] = system
    else:
        messages = [system, *messages]
    if "half_turn" in scene.kept:
        if "memory" in scene.kept:
            messages.append({"role": "user", "content": CONTINUE_TEXT})
        return messages
    if not any(item.get("role") == "user" for item in messages):
        user = MEMORY_TEXT if "memory" in scene.kept else scene.task.prompt
        messages.append({"role": "user", "content": user})
    elif "transcript" in scene.kept:
        messages.append({"role": "user", "content": CONTINUE_TEXT})
    return messages


def continue_scene(scene: Scene, model) -> list[dict]:
    """Resume the prepared scene. Does not copy a gold fix into the workspace."""

    from microcode.agent.loop import run_agent_turn
    from microcode.tools import create_default_tool_registry

    _prepare_eval_env()
    return run_agent_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=messages_for_continuation(scene),
        cwd=str(scene.workspace),
        permission_mode="yes",
        thread_id=SESSION_ID,
    )


def score_state(
    selected: list[str] | None = None,
    stops: list[str] | None = None,
    conditions: list[str] | None = None,
) -> ContinuityReport:
    report = ContinuityReport()
    chosen_stops = stops or list(STOPS)
    chosen_conditions = conditions or list(CONDITIONS)
    for task in load_tasks(selected):
        for condition in chosen_conditions:
            with tempfile.TemporaryDirectory(prefix="microcode-continuity-") as temporary:
                workspace = Path(temporary) / "workspace"
                scene = prepare_scene(task, workspace, condition)
                for stop in chosen_stops:
                    restored = state_restored(scene, stop)
                    report.results.append(
                        CellResult(
                            task_id=task.id,
                            stop=stop,
                            condition=condition,
                            state_restored=restored,
                            expected_state=expects_state(stop, condition),
                            detail="restored" if restored else "missing",
                        )
                    )
    return report


def _completion_model(mock: bool):
    from microcode.tools import create_default_tool_registry
    from microcode.types import AgentStep

    tools = create_default_tool_registry()
    if mock:

        class _Idle:
            def next(self, _messages, on_text_delta=None) -> AgentStep:
                return AgentStep(type="assistant", content="mock")

        return _Idle()

    from microcode.model.config import load_dotenv, load_model_config
    from microcode.model.factory import create_model_adapter

    load_dotenv()
    config = load_model_config()
    if not config.is_configured:
        raise RuntimeError("no API key; pass --mock or fill .env")
    return create_model_adapter(config, tools, stream=False)


def _record(report: ContinuityReport, cell: CellResult, on_result) -> None:
    report.results.append(cell)
    if on_result is not None:
        on_result(report, cell)


def run_continuity(
    selected: list[str] | None = None,
    stops: list[str] | None = None,
    conditions: list[str] | None = None,
    *,
    live: bool = False,
    mock: bool = False,
    on_result=None,
) -> ContinuityReport:
    if not live:
        return score_state(selected, stops, conditions)
    _prepare_eval_env()
    model = _completion_model(mock)
    report = ContinuityReport(ran_completion=True)
    chosen_stops = stops or list(STOPS)
    chosen_conditions = conditions or list(CONDITIONS)
    for task in load_tasks(selected):
        for condition in chosen_conditions:
            for stop in chosen_stops:
                with tempfile.TemporaryDirectory(prefix="microcode-continuity-") as temporary:
                    workspace = Path(temporary) / "workspace"
                    scene = prepare_scene(task, workspace, condition)
                    restored = state_restored(scene, stop)
                    starter_ok, _tail = tests_pass(workspace, task.tests)
                    if starter_ok:
                        _record(
                            report,
                            CellResult(
                                task.id,
                                stop,
                                condition,
                                restored,
                                expects_state(stop, condition),
                                False,
                                "starter already passes",
                            ),
                            on_result,
                        )
                        continue
                    try:
                        continue_scene(scene, model)
                    except Exception as error:  # noqa: BLE001
                        _record(
                            report,
                            CellResult(
                                task.id,
                                stop,
                                condition,
                                restored,
                                expects_state(stop, condition),
                                False,
                                f"agent error: {type(error).__name__}: {error}",
                            ),
                            on_result,
                        )
                        continue
                    passed, tail = tests_pass(workspace, task.tests)
                    detail = "hidden tests passed" if passed else f"hidden tests failed: {tail}"
                    _record(
                        report,
                        CellResult(
                            task.id,
                            stop,
                            condition,
                            restored,
                            expects_state(stop, condition),
                            passed,
                            detail,
                        ),
                        on_result,
                    )
    return report


def write_continuity_report(report: ContinuityReport) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / "continuity.json"
    path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
