import ast
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from evaluation.swebench import (
    MOCK_MODEL_NAME,
    ResolvedReport,
    SweInstance,
    SweInstanceResult,
    SwebenchError,
    begin_prompt,
    build_prompt,
    capture_instances,
    capture_patch,
    load_instances,
    main,
    official_argv,
    prepare_workspace,
    read_resolved,
    patch_touches_tests,
    run_instances,
    select_instances,
    write_predictions,
    write_summary,
)


def _instance(
    instance_id: str,
    repo: str,
    statement: str = "fix it",
    hints: str = "",
    commit: str = "abc",
) -> SweInstance:
    return SweInstance(
        instance_id=instance_id,
        repo=repo,
        base_commit=commit,
        problem_statement=statement,
        hints_text=hints,
        version="1",
    )


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    lines = [json.dumps(row, ensure_ascii=False) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _row(instance_id: str, repo: str = "owner/name") -> dict:
    return {
        "instance_id": instance_id,
        "repo": repo,
        "base_commit": "abc",
        "problem_statement": "fix it",
        "hints_text": "",
        "version": "1",
        "patch": "gold patch " + instance_id,
        "FAIL_TO_PASS": ["test_hidden"],
    }


def test_select_ab_example_is_stable() -> None:
    instances = [
        _instance("a3", "A"),
        _instance("b2", "B"),
        _instance("a1", "A"),
        _instance("b1", "B"),
        _instance("a2", "A"),
    ]
    assert [item.instance_id for item in select_instances(instances, limit=3, seed=0)] == ["a1", "a2", "b1"]
    assert [item.instance_id for item in select_instances(instances, limit=3, seed=1)] == ["a2", "a3", "b2"]
    assert select_instances(instances, limit=3, seed=0) == select_instances(instances, limit=3, seed=0)


def test_select_limit_100_covers_each_repo() -> None:
    instances: list[SweInstance] = []
    for repo_index in range(11):
        repo = f"r{repo_index:02d}"
        for task_index in range(12):
            instances.append(_instance(f"{repo}-{task_index:02d}", repo))

    chosen = select_instances(instances, limit=100, seed=0)
    again = select_instances(list(reversed(instances)), limit=100, seed=0)
    assert [item.instance_id for item in chosen] == [item.instance_id for item in again]
    assert len(chosen) == 100

    counts: dict[str, int] = {}
    for item in chosen:
        counts[item.repo] = counts.get(item.repo, 0) + 1
    assert counts["r00"] == 10
    assert all(count == 9 for repo, count in counts.items() if repo != "r00")
    assert [item.instance_id for item in chosen if item.repo == "r00"] == [f"r00-{index:02d}" for index in range(10)]
    assert [item.instance_id for item in chosen if item.repo == "r05"] == [f"r05-{index:02d}" for index in range(9)]


def test_unknown_instance_id_is_named_and_limit_is_ignored() -> None:
    instances = [_instance("a1", "A"), _instance("b1", "B")]
    with pytest.raises(SwebenchError, match="missing-id"):
        select_instances(instances, instance_ids=["a1", "missing-id"])
    listed = select_instances(instances, instance_ids=["b1", "a1"], limit=1)
    assert [item.instance_id for item in listed] == ["b1", "a1"]
    assert select_instances(instances, instance_ids=["b1"], limit=0) == select_instances(
        instances, instance_ids=["b1"]
    )


def test_load_rejects_duplicate_missing_empty_and_absent(tmp_path: Path) -> None:
    duplicate = tmp_path / "duplicate.jsonl"
    _write_jsonl(duplicate, [_row("same"), _row("same")])
    with pytest.raises(SwebenchError, match=rf"{_path_pattern(duplicate)}: duplicate instance_id: same"):
        load_instances(duplicate)

    missing = tmp_path / "missing.jsonl"
    row = _row("keep-me")
    del row["base_commit"]
    _write_jsonl(missing, [row])
    with pytest.raises(SwebenchError, match=rf"{_path_pattern(missing)}:.*instance_id keep-me: missing field base_commit"):
        load_instances(missing)

    not_object = tmp_path / "list.jsonl"
    not_object.write_text('["nope"]\n', encoding="utf-8")
    with pytest.raises(SwebenchError, match=rf"{_path_pattern(not_object)}:.*not a JSON object"):
        load_instances(not_object)

    empty = tmp_path / "empty.jsonl"
    empty.write_text("\n", encoding="utf-8")
    with pytest.raises(SwebenchError, match=rf"{_path_pattern(empty)}: dataset file is empty"):
        load_instances(empty)

    absent = tmp_path / "absent.jsonl"
    with pytest.raises(SwebenchError, match=rf"{_path_pattern(absent)}: dataset file not found"):
        load_instances(absent)


def test_limit_zero_errors_and_oversized_limit_returns_all() -> None:
    instances = [_instance("b1", "B"), _instance("a2", "A"), _instance("a1", "A")]
    with pytest.raises(SwebenchError, match="limit must be >= 1"):
        select_instances(instances, limit=0)
    chosen = select_instances(instances, limit=99)
    assert [item.instance_id for item in chosen] == ["a1", "a2", "b1"]
    assert select_instances(instances, limit=None) == chosen


def test_load_keeps_required_fields_and_ignores_gold(tmp_path: Path) -> None:
    path = tmp_path / "lite.jsonl"
    _write_jsonl(path, [_row("django__django-1", "django/django")])
    loaded = load_instances(path)
    assert loaded == [
        SweInstance(
            instance_id="django__django-1",
            repo="django/django",
            base_commit="abc",
            problem_statement="fix it",
            hints_text="",
            version="1",
        )
    ]


def test_prompt_hides_gold_and_skips_blank_statement(tmp_path: Path) -> None:
    row = _row("django__django-1", "django/django")
    row["problem_statement"] = "窗口标题显示错误"
    row["hints_text"] = " \n\t"
    row["patch"] = "GOLD_PATCH_MARKER"
    row["test_patch"] = "GOLD_TEST_PATCH_MARKER"
    row["FAIL_TO_PASS"] = ["GOLD_FAIL_TO_PASS_MARKER"]
    row["PASS_TO_PASS"] = ["GOLD_PASS_TO_PASS_MARKER"]
    path = tmp_path / "lite.jsonl"
    _write_jsonl(path, [row])
    prompt = build_prompt(load_instances(path)[0])
    assert "窗口标题显示错误" in prompt
    assert "Hints:" not in prompt
    for marker in (
        "GOLD_PATCH_MARKER",
        "GOLD_TEST_PATCH_MARKER",
        "GOLD_FAIL_TO_PASS_MARKER",
        "GOLD_PASS_TO_PASS_MARKER",
    ):
        assert marker not in prompt
    assert "不要改测试" in prompt

    hinted = build_prompt(_instance("hinted", "A", statement="修复标题", hints="查看 utils.py"))
    assert "Hints:" in hinted
    assert "查看 utils.py" in hinted
    omitted = build_prompt(
        _instance("hinted", "A", statement="修复标题", hints="查看 utils.py"),
        include_hints=False,
    )
    assert "修复标题" in omitted
    assert "Hints:" not in omitted
    assert "查看 utils.py" not in omitted

    calls: list[str] = []
    blank = _instance("blank", "A", statement=" \n\t")
    skipped = begin_prompt(blank, calls.append)
    assert skipped == SweInstanceResult("blank", "", False, "empty problem_statement")
    assert calls == []

    live = _instance("live", "A", statement="修复标题")
    assert begin_prompt(live, calls.append) is None
    assert calls and "修复标题" in calls[0]
    assert "GOLD_PATCH_MARKER" not in calls[0]


def test_predictions_keep_three_keys_and_summary_omits_resolved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "sk-phase2-secret"
    monkeypatch.setenv("MICROCODE_API_KEY", secret)
    monkeypatch.setenv("MICROCODE_BASE_URL", "https://api.deepseek.com/anthropic")
    results = [
        SweInstanceResult("kept", "diff --git a/说明.py b/说明.py\n", False, ""),
        SweInstanceResult("empty", "", False, ""),
        SweInstanceResult("touched", "diff --git a/tests/test_x.py b/tests/test_x.py\n", True, ""),
        SweInstanceResult("blank", "", False, "empty problem_statement"),
    ]
    predictions = tmp_path / "predictions.jsonl"
    write_predictions(results, predictions, model_name=MOCK_MODEL_NAME)
    raw = predictions.read_bytes()
    text = raw.decode("utf-8")
    assert secret not in text
    assert "api.deepseek.com" not in text
    lines = text.splitlines()
    assert text.endswith("\n")
    assert len(lines) == 4
    keys = ["instance_id", "model_name_or_path", "model_patch"]
    parsed = [json.loads(line, object_pairs_hook=list) for line in lines]
    assert [key for key, _value in parsed[1]] == keys
    assert dict(parsed[1])["model_patch"] == ""
    assert dict(parsed[0])["model_name_or_path"] == "microcode-mock"
    assert "说明.py" in dict(parsed[0])["model_patch"]

    summary_path = tmp_path / "summary.json"
    write_summary(
        summary_path,
        dataset=str(tmp_path / "lite.jsonl"),
        seed=0,
        limit=100,
        model_name=MOCK_MODEL_NAME,
        results=results,
    )
    summary_text = summary_path.read_text(encoding="utf-8")
    assert secret not in summary_text
    summary = json.loads(summary_text)
    assert list(summary) == [
        "dataset",
        "seed",
        "limit",
        "model_name_or_path",
        "instances",
        "empty_patches",
        "test_files_touched",
        "errors",
        "error_messages",
    ]
    assert summary["error_messages"] == ["blank: empty problem_statement"]
    assert summary["model_name_or_path"] == "microcode-mock"
    assert summary["instances"] == 4
    assert summary["empty_patches"] == 2
    assert summary["test_files_touched"] == 1
    assert summary["errors"] == 1
    assert "resolved" not in summary


def test_capture_patch_includes_tracked_untracked_and_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []
    real_run = subprocess.run

    def spy(args, **kwargs):
        commands.append([str(part) for part in args])
        return real_run(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    workspace = _git_repo(tmp_path / "edit")
    head = _git_stdout(workspace, "rev-parse", "HEAD")
    (workspace / "tracked.txt").write_text("tracked-after\n", encoding="utf-8")
    (workspace / "new_module.py").write_text("untracked-body\n", encoding="utf-8")
    patch = capture_patch(workspace)
    assert "tracked.txt" in patch
    assert "tracked-after" in patch
    assert "new_module.py" in patch
    assert "untracked-body" in patch
    assert _git_stdout(workspace, "rev-parse", "HEAD") == head
    assert capture_patch(_git_repo(tmp_path / "clean")) == ""
    assert all("config" not in command for command in commands)
    capture_commands = [command for command in commands if "add" in command or "diff" in command]
    assert ["git", "add", "-A"] in capture_commands
    assert ["git", "diff", "--cached", "HEAD"] in capture_commands


def test_test_file_touch_keeps_patch(tmp_path: Path) -> None:
    workspace = _git_repo(tmp_path / "tests-touch")
    test_file = workspace / "tests" / "test_x.py"
    test_file.parent.mkdir()
    test_file.write_text("assert marker\n", encoding="utf-8")
    result = capture_instances([("touch", workspace)])[0]
    assert result.test_files_touched is True
    assert "tests/test_x.py" in result.model_patch
    assert patch_touches_tests("diff --git a/src/contest/latest.py b/src/contest/latest.py\n") is False


def test_capture_patch_omits_agent_store(tmp_path: Path) -> None:
    workspace = _git_repo(tmp_path / "with-store")
    store = workspace / ".microcode"
    store.mkdir()
    (store / "graph.sqlite").write_bytes(b"\0\1\2")
    (store / "sessions").mkdir()
    (store / "sessions" / "latest").write_text("session\n", encoding="utf-8")
    (workspace / "tracked.txt").write_text("tracked-after\n", encoding="utf-8")
    patch = capture_patch(workspace)
    assert "tracked-after" in patch
    assert ".microcode" not in patch
    assert "Binary files" not in patch


def test_binary_diff_records_error_and_continues(tmp_path: Path) -> None:
    binary = _git_repo(tmp_path / "binary")
    (binary / "data.bin").write_bytes(b"\0\1\2")
    text = _git_repo(tmp_path / "text")
    (text / "tracked.txt").write_text("after-text\n", encoding="utf-8")
    results = capture_instances([("binary", binary), ("text", text)])
    assert results[0].model_patch == ""
    assert results[0].error
    assert "Binary" in results[0].error or "binary" in results[0].error
    assert "tracked.txt" in results[1].model_patch
    assert "after-text" in results[1].model_patch


def test_run_instances_keeps_later_patches_when_runner_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    commands = _forbid_github_and_model(monkeypatch)
    bare, commit = _bare_repo(tmp_path)
    called: list[str] = []

    def runner(workspace: Path, prompt: str) -> str:
        called.append(workspace.name)
        assert "GOLD_PATCH_MARKER" not in prompt
        if workspace.name == "second":
            raise RuntimeError("second failed")
        (workspace / "tracked.txt").write_text(f"fixed-{workspace.name}\n", encoding="utf-8")
        return "reply"

    instances = [
        _instance("first", "local/demo", statement="修复 first", commit=commit),
        _instance("second", "local/demo", statement="修复 second", commit=commit),
        _instance("third", "local/demo", statement="修复 third", commit=commit),
        _instance("blank", "local/demo", statement="  \n", commit=commit),
    ]
    results = run_instances(
        instances,
        tmp_path / "work",
        mock=True,
        model_name=MOCK_MODEL_NAME,
        preparer=_local_preparer(bare),
        runner=runner,
    )
    assert "fixed-first" in results[0].model_patch
    assert results[1].model_patch == ""
    assert results[1].error.startswith("RuntimeError:")
    assert "fixed-third" in results[2].model_patch
    assert results[3] == SweInstanceResult("blank", "", False, "empty problem_statement")
    assert called == ["first", "second", "third"]
    assert "sk-phase4-secret" not in results[1].error
    _assert_no_github_clone(commands)


def test_prepare_reuses_checkout_and_discards_local_edits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = _git_repo(tmp_path / "source")
    commit = _git_stdout(source, "rev-parse", "HEAD")
    work = tmp_path / "work"
    target = work / "reuse-me"
    subprocess.run(["git", "clone", str(source), str(target)], check=True, capture_output=True, text=True)
    _git(target, "remote", "set-url", "origin", "https://github.com/local/demo.git")
    (target / "tracked.txt").write_text("dirty\n", encoding="utf-8")
    (target / "scratch.txt").write_text("scratch\n", encoding="utf-8")
    commands = _forbid_github_and_model(monkeypatch)

    got = prepare_workspace(_instance("reuse-me", "local/demo", commit=commit), work)

    assert got == target
    assert (target / "tracked.txt").read_text(encoding="utf-8") == "before\n"
    assert not (target / "scratch.txt").exists()
    assert _git_stdout(target, "rev-parse", "HEAD") == commit
    _assert_no_github_clone(commands)


def test_prepare_copies_a_sibling_checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from evaluation import swebench as swe

    source = _git_repo(tmp_path / "source")
    commit = _git_stdout(source, "rev-parse", "HEAD")
    work = tmp_path / "work"
    sibling = work / "astropy__astropy-12907"
    subprocess.run(["git", "clone", str(source), str(sibling)], check=True, capture_output=True, text=True)
    _git(sibling, "remote", "set-url", "origin", "https://github.com/astropy/astropy.git")
    real_git = swe._git
    clones: list[list[str]] = []

    def local_clone(workspace: Path, args: list[str]) -> str:
        if args and args[0] == "clone":
            clones.append(list(args))
            reference = args[args.index("--reference") + 1]
            destination = Path(workspace) / args[-1]
            subprocess.run(["git", "clone", reference, str(destination)], check=True, capture_output=True, text=True)
            return ""
        if args and args[0] == "fetch":
            raise AssertionError(args)
        return real_git(workspace, args)

    monkeypatch.setattr(swe, "_git", local_clone)
    got = prepare_workspace(_instance("astropy__astropy-14365", "astropy/astropy", commit=commit), work)
    assert got == work / "astropy__astropy-14365"
    assert clones and "--dissociate" in clones[0]
    reference = Path(clones[0][clones[0].index("--reference") + 1])
    assert reference.is_absolute()
    assert reference == sibling.resolve()
    assert "https://github.com/astropy/astropy.git" in clones[0]
    assert _git_stdout(got, "rev-parse", "HEAD") == commit
    assert (sibling / "tracked.txt").is_file()


def test_failed_clone_retries_and_keeps_the_previous_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evaluation import swebench as swe

    work = tmp_path / "work"
    target = work / "inst"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("keep", encoding="utf-8")
    calls: list[list[str]] = []
    real_git = swe._git

    def fail_clone(workspace: Path, args: list[str]) -> str:
        if args and args[0] == "clone":
            calls.append(list(args))
            raise SwebenchError(f"{workspace}: git clone failed: early EOF")
        return real_git(workspace, args)

    monkeypatch.setattr(swe, "_git", fail_clone)
    monkeypatch.setattr(swe, "_pause_before_retry", lambda _attempt: None)
    with pytest.raises(SwebenchError, match="early EOF"):
        prepare_workspace(_instance("inst", "local/demo", commit="abc"), work)
    assert len(calls) == 3
    assert (target / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert not (work / ".inst.partial").exists()


def test_missing_repository_is_not_retried(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from evaluation import swebench as swe

    calls: list[int] = []
    real_git = swe._git

    def fail_clone(workspace: Path, args: list[str]) -> str:
        if args and args[0] == "clone":
            calls.append(1)
            raise SwebenchError(f"{workspace}: git clone failed: repository not found")
        return real_git(workspace, args)

    monkeypatch.setattr(swe, "_git", fail_clone)
    monkeypatch.setattr(swe, "_pause_before_retry", lambda _attempt: None)
    with pytest.raises(SwebenchError, match="repository not found"):
        prepare_workspace(_instance("inst", "local/demo", commit="abc"), tmp_path / "work")
    assert calls == [1]


def test_run_instances_prints_the_prepare_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def fail(_instance: SweInstance, _destination: Path) -> Path:
        raise SwebenchError("checkout failed")

    results = run_instances(
        [_instance("only", "local/demo")],
        tmp_path / "work",
        mock=True,
        model_name=MOCK_MODEL_NAME,
        preparer=fail,
        runner=_deny_runner,
    )
    assert results[0].error == "SwebenchError: checkout failed"
    assert "only failed: SwebenchError: checkout failed" in capsys.readouterr().err


def test_prepare_and_capture_errors_stay_on_one_instance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    commands = _forbid_github_and_model(monkeypatch)
    bare, commit = _bare_repo(tmp_path)

    def runner(workspace: Path, _prompt: str) -> str:
        if workspace.name == "binary":
            (workspace / "data.bin").write_bytes(b"\0\1\2")
            return "bin"
        (workspace / "tracked.txt").write_text("kept-going\n", encoding="utf-8")
        return "ok"

    instances = [
        _instance("missing", "local/demo", statement="坏提交", commit="missing-commit"),
        _instance("binary", "local/demo", statement="二进制", commit=commit),
        _instance("later", "local/demo", statement="继续", commit=commit),
    ]
    results = run_instances(
        instances,
        tmp_path / "work",
        mock=False,
        model_name=MOCK_MODEL_NAME,
        preparer=_local_preparer(bare),
        runner=runner,
    )
    assert results[0].model_patch == ""
    assert results[0].error
    assert results[1].model_patch == ""
    assert "binary" in results[1].error
    assert "kept-going" in results[2].model_patch
    _assert_no_github_clone(commands)


def test_cli_requires_an_action_and_rejects_run_with_mock(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2
    assert main(["--run", "--mock"]) == 2
    err = capsys.readouterr().err
    assert "--run and --mock cannot be used together" in err


def test_cli_list_and_write_ids_match_select(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dataset = tmp_path / "lite.jsonl"
    _write_jsonl(
        dataset,
        [
            _row("b2", "B"),
            _row("a1", "A"),
            _row("b1", "B"),
        ],
    )
    code = main(["--dataset", str(dataset), "--list", "--limit", "100", "--seed", "0"], runner=_deny_runner)
    assert code == 0
    listed = capsys.readouterr().out.splitlines()
    expected = [
        item.instance_id
        for item in select_instances(load_instances(dataset), limit=100, seed=0)
    ]
    assert listed == expected
    ids_path = tmp_path / "ids.txt"
    assert main(["--dataset", str(dataset), "--limit", "100", "--seed", "0", "--write-ids", str(ids_path)]) == 0
    assert ids_path.read_text(encoding="utf-8").splitlines() == expected


def test_cli_unknown_id_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dataset = tmp_path / "lite.jsonl"
    _write_jsonl(dataset, [_row("a1", "A")])
    ids_path = tmp_path / "ids.txt"
    ids_path.write_text("missing-id\n", encoding="utf-8")
    code = main(
        ["--dataset", str(dataset), "--ids", str(ids_path), "--list"],
        runner=_deny_runner,
    )
    assert code == 2
    assert "missing-id" in capsys.readouterr().err


def test_cli_mock_writes_predictions_and_keeps_empty_patch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    commands = _forbid_github_and_model(monkeypatch)
    bare, commit = _bare_repo(tmp_path)
    dataset = tmp_path / "lite.jsonl"
    _write_jsonl(
        dataset,
        [
            _row("first", "local/demo"),
            _row("second", "local/demo"),
        ],
    )
    for row_path in (dataset,):
        text = row_path.read_text(encoding="utf-8")
        row_path.write_text(text.replace('"abc"', f'"{commit}"'), encoding="utf-8")
    predictions = tmp_path / "out" / "predictions.jsonl"

    def runner(workspace: Path, _prompt: str) -> str:
        if workspace.name == "first":
            (workspace / "tracked.txt").write_text("edited\n", encoding="utf-8")
        return "reply"

    code = main(
        [
            "--dataset",
            str(dataset),
            "--ids",
            str(_write_id_file(tmp_path / "ids.txt", ["second", "first"])),
            "--mock",
            "--predictions",
            str(predictions),
            "--work",
            str(tmp_path / "work"),
        ],
        preparer=_local_preparer(bare),
        runner=runner,
    )
    assert code == 0
    assert "resolved" not in capsys.readouterr().out
    lines = predictions.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    parsed = [json.loads(line, object_pairs_hook=list) for line in lines]
    assert [key for key, _value in parsed[0]] == ["instance_id", "model_name_or_path", "model_patch"]
    assert dict(parsed[0])["model_patch"] == ""
    assert dict(parsed[0])["model_name_or_path"] == MOCK_MODEL_NAME
    assert "edited" in dict(parsed[1])["model_patch"]
    summary = json.loads((predictions.parent / "summary.json").read_text(encoding="utf-8"))
    assert "resolved" not in summary
    assert "sk-phase4-secret" not in predictions.read_text(encoding="utf-8")
    _assert_no_github_clone(commands)


def test_cli_mock_exits_1_when_every_prepare_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dataset = tmp_path / "lite.jsonl"
    _write_jsonl(dataset, [_row("only", "local/demo")])
    predictions = tmp_path / "predictions.jsonl"

    def fail_prepare(_instance: SweInstance, _destination: Path) -> Path:
        raise SwebenchError("checkout failed")

    code = main(
        ["--dataset", str(dataset), "--mock", "--predictions", str(predictions), "--work", str(tmp_path / "work")],
        preparer=fail_prepare,
        runner=_deny_runner,
    )
    assert code == 1
    captured = capsys.readouterr()
    assert "error: only: SwebenchError: checkout failed" in captured.out
    assert "only failed: SwebenchError: checkout failed" in captured.err
    line = json.loads(predictions.read_text(encoding="utf-8").splitlines()[0])
    assert line["model_patch"] == ""
    summary = json.loads((predictions.parent / "summary.json").read_text(encoding="utf-8"))
    assert summary["error_messages"] == ["only: SwebenchError: checkout failed"]


def test_harness_import_does_not_load_swebench() -> None:
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root) + os.pathsep + env.get("PYTHONPATH", "")
    completed = subprocess.run(
        [sys.executable, "-c", "import sys, evaluation.harness; raise SystemExit('evaluation.swebench' in sys.modules)"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    entry = subprocess.run(
        [sys.executable, "-m", "evaluation.swebench"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert entry.returncode == 2


def test_official_argv_lists_ids_and_skips_modal(tmp_path: Path) -> None:
    predictions = tmp_path / "predictions.jsonl"
    argv = official_argv(
        predictions,
        dataset_name="SWE-bench/SWE-bench_Lite",
        run_id="lite100",
        instance_ids=["a1", "b2"],
    )
    assert argv[:3] == ["python", "-m", "swebench.harness.run_evaluation"]
    assert "--predictions_path" in argv
    assert argv[argv.index("--predictions_path") + 1] == str(predictions)
    assert argv[argv.index("--dataset_name") + 1] == "SWE-bench/SWE-bench_Lite"
    assert argv[argv.index("--split") + 1] == "test"
    assert argv[argv.index("--run_id") + 1] == "lite100"
    assert argv[argv.index("--instance_ids") + 1 :] == ["a1", "b2"]
    assert "--modal" not in argv
    custom = official_argv(
        predictions,
        dataset_name="princeton-nlp/SWE-bench_Lite",
        run_id="lite100",
        instance_ids=["a1"],
    )
    assert custom[custom.index("--dataset_name") + 1] == "princeton-nlp/SWE-bench_Lite"


def test_read_resolved_requires_resolved_ids(tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps({"resolved_ids": ["a1", "b2"], "resolved_instances": 2}) + "\n",
        encoding="utf-8",
    )
    loaded = read_resolved(report, submitted=5)
    assert loaded == ResolvedReport(2, 5, ("a1", "b2"))
    missing = tmp_path / "absent.json"
    with pytest.raises(SwebenchError, match="report file not found"):
        read_resolved(missing, submitted=1)
    report.write_text("[]\n", encoding="utf-8")
    with pytest.raises(SwebenchError, match="resolved_ids"):
        read_resolved(report, submitted=1)
    report.write_text(json.dumps({"resolved_ids": ["a1"], "resolved_instances": 3}), encoding="utf-8")
    with pytest.raises(SwebenchError, match="resolved_instances"):
        read_resolved(report, submitted=1)


def test_official_probe_failure_keeps_predictions(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    predictions = _predictions_file(tmp_path / "predictions.jsonl", ["a1", "b2"])
    original = predictions.read_bytes()
    summary = predictions.with_name("summary.json")
    summary.write_text("{}\n", encoding="utf-8")
    summary_bytes = summary.read_bytes()

    def fail_if_called(_argv: list[str]) -> int:
        raise AssertionError("official process should not start")

    code = main(
        ["--predictions", str(predictions), "--official", "--run-id", "lite100"],
        probe=lambda: "docker",
        executor=fail_if_called,
    )
    err = capsys.readouterr().err
    assert code == 2
    assert "docker" in err
    assert predictions.read_bytes() == original
    assert summary.read_bytes() == summary_bytes

    code = main(
        ["--predictions", str(predictions), "--official", "--run-id", "lite100"],
        probe=lambda: "swebench",
        executor=fail_if_called,
    )
    assert code == 2
    assert "swebench" in capsys.readouterr().err
    assert predictions.read_bytes() == original


def test_official_requires_run_id_and_reports_resolved(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    predictions = _predictions_file(tmp_path / "predictions.jsonl", ["a1", "b2"])
    original = predictions.read_bytes()
    assert main(["--predictions", str(predictions), "--official"], probe=lambda: "") == 2
    assert "run-id" in capsys.readouterr().err
    assert predictions.read_bytes() == original

    report = tmp_path / "report.json"
    report.write_text(json.dumps({"resolved_ids": ["a1"], "resolved_instances": 1}) + "\n", encoding="utf-8")
    seen: list[list[str]] = []

    def succeed(argv: list[str]) -> int:
        seen.append(argv)
        return 0

    code = main(
        [
            "--predictions",
            str(predictions),
            "--official",
            "--run-id",
            "lite100",
            "--dataset-name",
            "princeton-nlp/SWE-bench_Lite",
        ],
        probe=lambda: "",
        executor=succeed,
        report_path=report,
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "resolved: 1/2" in out
    assert seen[0][seen[0].index("--dataset_name") + 1] == "princeton-nlp/SWE-bench_Lite"
    seen.clear()
    code = main(
        ["--predictions", str(predictions), "--official", "--run-id", "lite100"],
        probe=lambda: "",
        executor=succeed,
        report_path=report,
    )
    assert code == 0
    assert seen[0][seen[0].index("--dataset_name") + 1] == "SWE-bench/SWE-bench_Lite"
    capsys.readouterr()
    assert "--modal" not in seen[0]
    assert seen[0][seen[0].index("--instance_ids") + 1 :] == ["a1", "b2"]
    summary = json.loads((predictions.parent / "summary.json").read_text(encoding="utf-8"))
    assert summary["resolved"] == 1
    assert summary["resolved_ids"] == ["a1"]
    assert predictions.read_bytes() == original

    def fail(_argv: list[str]) -> int:
        return 7

    code = main(
        ["--predictions", str(predictions), "--official", "--run-id", "lite100"],
        probe=lambda: "",
        executor=fail,
        report_path=report,
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "resolved:" not in captured.out


def test_default_report_path_matches_the_aggregate_file() -> None:
    from evaluation.swebench import _default_report_path

    assert _default_report_path("microcode-phase8", "gold") == Path("evaluation/reports/gold.microcode-phase8.json")


def test_official_report_moves_out_of_the_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from evaluation.swebench import _collect_official_report

    monkeypatch.chdir(tmp_path)
    written = tmp_path / "gold.microcode-phase8.json"
    written.write_text("{}", encoding="utf-8")
    stored = _collect_official_report("microcode-phase8", "gold")
    assert stored == Path("evaluation/reports/gold.microcode-phase8.json")
    assert stored.is_file()
    assert not written.exists()


def test_official_child_env_puts_lf_hook_first_on_windows() -> None:
    from evaluation.swebench import _official_child_env

    env = _official_child_env()
    if os.name != "nt":
        assert "_lf_site" not in env.get("PYTHONPATH", "")
        return
    assert env["PYTHONPATH"].split(os.pathsep)[0].endswith("_lf_site")


def test_lf_hook_writes_eval_script_with_lf(tmp_path: Path) -> None:
    hook = Path("evaluation/_lf_site").resolve()
    script = tmp_path / "write_eval.py"
    script.write_bytes(b"from pathlib import Path\nPath('eval.sh').write_text('set -e\\npytest\\n')\n")
    env = os.environ.copy()
    current = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(hook) if not current else str(hook) + os.pathsep + current
    completed = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert (tmp_path / "eval.sh").read_bytes() == b"set -e\npytest\n"


def test_swebench_package_is_not_imported() -> None:
    source = Path("evaluation/swebench.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(alias.name.split(".")[0] != "swebench" for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.module is None or node.module.split(".")[0] != "swebench"
    project = Path("pyproject.toml").read_text(encoding="utf-8")
    assert "swebench" not in project
    assert "docker" not in project


def _predictions_file(path: Path, ids: list[str]) -> Path:
    lines = [
        json.dumps(
            {"instance_id": instance_id, "model_name_or_path": "microcode-mock", "model_patch": ""},
            separators=(",", ":"),
        )
        for instance_id in ids
    ]
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return path


def _deny_runner(_workspace: Path, _prompt: str) -> str:
    raise AssertionError("runner should not be called")


def _write_id_file(path: Path, ids: list[str]) -> Path:
    path.write_text("".join(f"{item}\n" for item in ids), encoding="utf-8")
    return path


def _bare_repo(tmp_path: Path) -> tuple[Path, str]:
    source = _git_repo(tmp_path / "source")
    commit = _git_stdout(source, "rev-parse", "HEAD")
    bare = tmp_path / "source.git"
    subprocess.run(["git", "clone", "--bare", str(source), str(bare)], check=True, capture_output=True, text=True)
    return bare, commit


def _local_preparer(bare: Path):
    def prepare(instance: SweInstance, destination: Path) -> Path:
        target = destination / instance.instance_id
        if target.exists():
            shutil.rmtree(target)
        destination.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", str(bare), str(target)], check=True, capture_output=True, text=True)
        completed = subprocess.run(
            ["git", "checkout", "--detach", instance.base_commit],
            cwd=target,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()
            raise SwebenchError(f"{target}: checkout failed: {detail}")
        return target

    return prepare


def _forbid_github_and_model(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    commands: list[list[str]] = []
    real_run = subprocess.run

    def spy(args, **kwargs):
        commands.append([str(part) for part in args])
        return real_run(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    monkeypatch.setenv("MICROCODE_API_KEY", "sk-phase4-secret")

    def deny_dotenv(*_args, **_kwargs):
        raise AssertionError("dotenv was read")

    def deny_agent(*_args, **_kwargs):
        raise AssertionError("run_agent_on was called")

    monkeypatch.setattr("microcode.model.config.load_dotenv", deny_dotenv)
    monkeypatch.setattr("evaluation.harness.run_agent_on", deny_agent)
    return commands


def _assert_no_github_clone(commands: list[list[str]]) -> None:
    for command in commands:
        assert "config" not in command
        assert all("https://github.com" not in part for part in command)


def test_swe_runner_uses_issue_prompt_and_longer_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from evaluation.harness import EVAL_SYSTEM
    from evaluation.swebench import SWE_MAX_STEPS, SWE_SYSTEM, _agent_runner

    seen: dict[str, object] = {}

    def fake(workspace: Path, prompt: str, *, mock: bool, system: str | None = None, max_steps: int = 20) -> str:
        seen["workspace"] = workspace
        seen["prompt"] = prompt
        seen["mock"] = mock
        seen["system"] = system
        seen["max_steps"] = max_steps
        return "ok"

    monkeypatch.setattr("evaluation.harness.run_agent_on", fake)
    assert _agent_runner(False)(tmp_path, "the issue text") == "ok"
    assert seen["system"] == SWE_SYSTEM
    assert seen["system"] != EVAL_SYSTEM
    assert "tarballs" in str(seen["system"])
    assert "upstream commit" in str(seen["system"])
    assert seen["max_steps"] == SWE_MAX_STEPS == 60
    assert seen["mock"] is False
    assert seen["prompt"] == "the issue text"


def test_local_agent_keeps_short_budget_and_named_file_prompt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from evaluation.harness import EVAL_SYSTEM, run_agent_on

    seen: dict[str, object] = {}

    def fake(**kwargs):
        seen["messages"] = kwargs["messages"]
        seen["max_steps"] = kwargs["max_steps"]
        return kwargs["messages"]

    monkeypatch.setattr("microcode.app.repl.run_user_turn", fake)
    run_agent_on(tmp_path, "fix the named file", mock=True)
    assert seen["messages"][0]["content"] == EVAL_SYSTEM
    assert seen["max_steps"] == 20


def test_user_turn_forwards_max_steps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from microcode.app.repl import run_user_turn
    from microcode.model.mock import MockModelAdapter
    from microcode.tools import create_default_tool_registry

    seen: dict[str, object] = {}

    def fake(**kwargs):
        seen["max_steps"] = kwargs["max_steps"]
        return kwargs["messages"]

    monkeypatch.setattr("microcode.app.repl.run_agent_turn", fake)
    run_user_turn(
        model=MockModelAdapter(),
        tools=create_default_tool_registry(),
        messages=[],
        user_text="hi",
        cwd=str(tmp_path),
        max_steps=60,
    )
    assert seen["max_steps"] == 60


def _git_repo(path: Path) -> Path:
    path.mkdir()
    _git(path, "-c", "init.defaultBranch=master", "init")
    (path / "tracked.txt").write_text("before\n", encoding="utf-8")
    _git(path, "add", "tracked.txt")
    _git(path, "-c", "user.name=MicroCode Eval", "-c", "user.email=eval@example.com", "commit", "-m", "starter")
    return path


def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True)


def _git_stdout(path: Path, *args: str) -> str:
    completed = subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True)
    return completed.stdout.strip()


def _path_pattern(path: Path) -> str:
    return str(path).replace("\\", r"\\")
