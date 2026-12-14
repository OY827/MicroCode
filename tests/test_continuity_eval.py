from pathlib import Path

from evaluation.continuity import (
    CONDITIONS,
    REGRESSED_MARK,
    STOPS,
    continue_scene,
    expects_state,
    messages_for_continuation,
    prepare_scene,
    score_state,
)
from evaluation.harness import load_tasks
from evaluation.harness import tests_pass as hidden_tests_pass
from microcode.types import AgentStep


def test_state_ladder_matches_each_stop_and_condition() -> None:
    report = score_state()
    assert len(report.results) == len(load_tasks()) * len(STOPS) * len(CONDITIONS)
    assert report.ladder_ok
    restored, total = report.state_summary
    assert (restored, total) == (24, 72)
    for stop in STOPS:
        for condition in CONDITIONS:
            restored, total = report.state_rate(stop, condition)
            assert total == len(load_tasks())
            assert restored == (total if expects_state(stop, condition) else 0)


def test_half_turn_resume_runs_the_pending_read(tmp_path: Path) -> None:
    task = load_tasks(["fix_last_n"])[0]
    scene = prepare_scene(task, tmp_path / "workspace", "half_turn")

    class _Answer:
        def __init__(self) -> None:
            self.seen: list[list[dict]] = []

        def next(self, messages, on_text_delta=None) -> AgentStep:
            self.seen.append(list(messages))
            return AgentStep(type="assistant", content="continued")

    model = _Answer()
    result = continue_scene(scene, model)
    assert any(
        item.get("role") == "tool_result" and REGRESSED_MARK.strip() in str(item.get("content"))
        for item in result
    )
    assert any(item.get("thinking") for item in result)
    assert model.seen
    assert result[-1]["content"] == "continued"


def test_rewind_restores_the_starter_bytes(tmp_path: Path) -> None:
    task = load_tasks(["fix_discount"])[0]
    scene = prepare_scene(task, tmp_path / "workspace", "rewind")
    assert scene.source.read_text(encoding="utf-8") == scene.starter
    assert REGRESSED_MARK not in scene.source.read_text(encoding="utf-8")


def test_memory_condition_hides_the_task_from_the_user_row(tmp_path: Path) -> None:
    task = load_tasks(["fix_label"])[0]
    scene = prepare_scene(task, tmp_path / "workspace", "memory")
    messages = messages_for_continuation(scene)
    assert task.prompt not in [item.get("content") for item in messages if item.get("role") == "user"]
    assert task.prompt in messages[0]["content"]


def test_completion_counts_only_after_the_model_edits(tmp_path: Path) -> None:
    task = load_tasks(["fix_merge_counts"])[0]
    workspace = tmp_path / "workspace"
    scene = prepare_scene(task, workspace, "half_turn")
    gold = (task.gold / scene.relative_path).read_text(encoding="utf-8")

    class _WriteGold:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None) -> AgentStep:
            self.calls += 1
            if self.calls == 1:
                return AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "fix",
                            "toolName": "write_file",
                            "input": {"path": scene.relative_path, "content": gold},
                        }
                    ],
                )
            return AgentStep(type="assistant", content="done")

    continue_scene(scene, _WriteGold())
    passed, tail = hidden_tests_pass(workspace, task.tests)
    assert passed, tail
    assert scene.source.read_text(encoding="utf-8") == gold

    untouched = prepare_scene(task, tmp_path / "untouched", "empty")

    class _Talk:
        def next(self, messages, on_text_delta=None) -> AgentStep:
            return AgentStep(type="assistant", content="not editing")

    continue_scene(untouched, _Talk())
    passed, _tail = hidden_tests_pass(tmp_path / "untouched", task.tests)
    assert not passed
    assert REGRESSED_MARK in untouched.source.read_text(encoding="utf-8")
