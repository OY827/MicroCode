"""Load a local SWE-bench JSONL file, select a subset, and write predictions.

This module does not call a model, clone a repository, or open a network
connection. Patches come from a local git worktree. Later phases add the
official harness.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


class SwebenchError(Exception):
    """A dataset file or a subset request cannot be used."""


@dataclass(frozen=True)
class SweInstance:
    instance_id: str
    repo: str
    base_commit: str
    problem_statement: str
    hints_text: str
    version: str


@dataclass(frozen=True)
class SweInstanceResult:
    instance_id: str
    model_patch: str
    test_files_touched: bool
    error: str


@dataclass(frozen=True)
class ResolvedReport:
    resolved: int
    submitted: int
    resolved_ids: tuple[str, ...]


MOCK_MODEL_NAME = "microcode-mock"
_PROMPT_TAIL = "修改仓库使问题得到修复；不要改测试；隐藏测试不在工作区里。"
SWE_MAX_STEPS = 60
SWE_SYSTEM = (
    "You are MicroCode, a coding agent. The working directory is the repository "
    "already checked out at the commit where the reported bug is present. "
    "The user message is a GitHub issue. Find the responsible source file and edit it "
    "so the issue is fixed. Make the source edit before spending further rounds on search. "
    "Do not edit tests. Do not download other versions, release archives, or tarballs. "
    "Do not look up the upstream commit or patch on the web. Stop after the edit is written."
)


_FIELDS = (
    "instance_id",
    "repo",
    "base_commit",
    "problem_statement",
    "hints_text",
    "version",
)


def load_instances(path: Path) -> list[SweInstance]:
    """Read one official instance per line. Does not access the network."""

    dataset = Path(path)
    if not dataset.is_file():
        raise SwebenchError(f"{dataset}: dataset file not found")
    text = dataset.read_text(encoding="utf-8")
    if not text.strip():
        raise SwebenchError(f"{dataset}: dataset file is empty")

    instances: list[SweInstance] = []
    seen: set[str] = set()
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise SwebenchError(f"{dataset}: line {line_number} is not a JSON object")
        try:
            data = json.loads(line)
        except json.JSONDecodeError as error:
            raise SwebenchError(f"{dataset}: line {line_number} is not a JSON object") from error
        if not isinstance(data, dict):
            raise SwebenchError(f"{dataset}: line {line_number} is not a JSON object")
        instance = _instance_from_object(dataset, line_number, data)
        if instance.instance_id in seen:
            raise SwebenchError(f"{dataset}: duplicate instance_id: {instance.instance_id}")
        seen.add(instance.instance_id)
        instances.append(instance)
    return instances


def select_instances(
    instances: list[SweInstance],
    *,
    instance_ids: list[str] | None = None,
    limit: int | None = None,
    seed: int = 0,
) -> list[SweInstance]:
    """Return a stable subset.

    An explicit id list keeps that order and ignores ``limit``. Otherwise
    instances are ordered by repository, then id. A limit below 1 is rejected.
    A limit that covers every row returns that full order. A smaller limit
    assigns slots round-robin across repository names, then rotates each
    repository's ids by ``seed``.
    """

    if instance_ids is not None:
        by_id = {item.instance_id: item for item in instances}
        chosen: list[SweInstance] = []
        for instance_id in instance_ids:
            try:
                chosen.append(by_id[instance_id])
            except KeyError:
                raise SwebenchError(f"unknown instance_id: {instance_id}") from None
        return chosen

    ordered = sorted(instances, key=lambda item: (item.repo, item.instance_id))
    if limit is None:
        return ordered
    if limit < 1:
        raise SwebenchError(f"limit must be >= 1, got {limit}")
    if limit >= len(ordered):
        return ordered

    groups: dict[str, list[SweInstance]] = {}
    for item in ordered:
        groups.setdefault(item.repo, []).append(item)
    repos = list(groups)
    quotas = {repo: 0 for repo in repos}
    remaining = limit
    while remaining:
        progressed = False
        for repo in repos:
            if quotas[repo] < len(groups[repo]):
                quotas[repo] += 1
                remaining -= 1
                progressed = True
                if remaining == 0:
                    break
        if not progressed:
            break

    chosen = []
    for repo in repos:
        rows = groups[repo]
        start = seed % len(rows)
        rotated = rows[start:] + rows[:start]
        chosen.extend(rotated[: quotas[repo]])
    return chosen


def build_prompt(instance: SweInstance, *, include_hints: bool = True) -> str:
    """Problem statement plus optional hints. Gold patches are not available here.

    ``include_hints=False`` drops ``hints_text`` even when the dataset row has it.
    """

    parts = [instance.problem_statement.rstrip()]
    hints = instance.hints_text.strip()
    if include_hints and hints:
        parts.append(f"Hints:\n{hints}")
    parts.append(_PROMPT_TAIL)
    return "\n\n".join(part for part in parts if part)


def begin_prompt(
    instance: SweInstance,
    runner: Callable[[str], object],
    *,
    include_hints: bool = True,
) -> SweInstanceResult | None:
    """Skip a blank statement. Otherwise hand ``build_prompt`` to ``runner`` and continue."""

    if not instance.problem_statement.strip():
        return SweInstanceResult(instance.instance_id, "", False, "empty problem_statement")
    runner(build_prompt(instance, include_hints=include_hints))
    return None


def write_predictions(results: list[SweInstanceResult], path: Path, *, model_name: str) -> None:
    """Write official three-key JSONL, including rows whose patch is empty."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps(
            {
                "instance_id": result.instance_id,
                "model_name_or_path": model_name,
                "model_patch": result.model_patch,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        for result in results
    ]
    text = "".join(f"{line}\n" for line in lines)
    destination.write_text(text, encoding="utf-8")


def write_summary(
    path: Path,
    *,
    dataset: str,
    seed: int | None,
    limit: int | None,
    model_name: str,
    results: list[SweInstanceResult],
    include_hints: bool | None = None,
) -> None:
    """Write the local summary. Resolved counts are added only after an official report.

    ``include_hints`` is written only when the caller sets it, so older summaries
    keep the same key order.
    """

    payload = {
        "dataset": dataset,
        "seed": seed,
        "limit": limit,
        "model_name_or_path": model_name,
        "instances": len(results),
        "empty_patches": sum(result.model_patch == "" for result in results),
        "test_files_touched": sum(result.test_files_touched for result in results),
        "errors": sum(bool(result.error) for result in results),
    }
    if include_hints is not None:
        payload["include_hints"] = include_hints
    payload["error_messages"] = [
        f"{result.instance_id}: {result.error}" for result in results if result.error
    ]
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


_DIFF_PATHS = re.compile(r"^diff --git a/(.+?) b/(.+)$", re.MULTILINE)


def capture_patch(workspace: Path) -> str:
    """Stage every change and return the diff against HEAD. Does not commit.

    ``.microcode`` is the agent session store. It is unstaged so a sqlite file
    there does not discard the repository diff.
    """

    root = Path(workspace)
    _git(root, ["add", "-A"])
    _git(root, ["rm", "-r", "--cached", "--ignore-unmatch", "--", ".microcode"])
    diff = _git(root, ["diff", "--cached", "HEAD"])
    if not diff.strip():
        return ""
    if "Binary files" in diff:
        raise SwebenchError(f"{root}: patch contains binary files")
    return diff


def patch_touches_tests(patch: str) -> bool:
    """True when a diff path is under test/tests or is a test module name."""

    for path in _diff_paths(patch):
        parts = PurePosixPath(path).parts
        if not parts:
            continue
        if any(part in {"test", "tests"} for part in parts[:-1]):
            return True
        name = parts[-1]
        if name.startswith("test_") or name.endswith("_test.py"):
            return True
    return False


def capture_instance(instance_id: str, workspace: Path) -> SweInstanceResult:
    """Turn one worktree into a result. A binary diff stays on this instance."""

    try:
        patch = capture_patch(workspace)
    except SwebenchError as error:
        return SweInstanceResult(instance_id, "", False, f"{type(error).__name__}: {error}")
    return SweInstanceResult(instance_id, patch, patch_touches_tests(patch), "")


def capture_instances(items: list[tuple[str, Path]]) -> list[SweInstanceResult]:
    """Capture each worktree. One failure does not drop the rest."""

    return [capture_instance(instance_id, workspace) for instance_id, workspace in items]


_GIT_ATTEMPTS = 3


def prepare_workspace(instance: SweInstance, destination: Path) -> Path:
    """Check out ``base_commit`` without deleting a good tree first. Does not commit.

    An existing checkout of the same repository is reset in place. A new clone
    is written to a sibling directory and swapped in only after checkout
    succeeds, so a failed download leaves the previous tree alone.
    """

    root = Path(destination)
    root.mkdir(parents=True, exist_ok=True)
    target = root / instance.instance_id
    url = f"https://github.com/{instance.repo}.git"
    if _reuse_checkout(target, url, instance.base_commit):
        return target
    staging = root / f".{instance.instance_id}.partial"
    try:
        _clone_checkout(root, staging, url, instance.base_commit)
    except Exception:
        if staging.exists():
            _remove_tree(staging)
        raise
    if target.exists():
        _remove_tree(target)
    staging.rename(target)
    return target


def _reuse_checkout(target: Path, url: str, commit: str) -> bool:
    """Reset an existing clone. False when this directory cannot supply ``commit``."""

    if not (target / ".git").is_dir():
        return False
    try:
        origin = _git(target, ["remote", "get-url", "origin"]).strip().rstrip("/")
    except SwebenchError:
        return False
    if origin != url.rstrip("/"):
        return False
    try:
        _checkout_commit(target, commit)
    except SwebenchError:
        return False
    return True


def _clone_checkout(parent: Path, staging: Path, url: str, commit: str) -> None:
    reference = _reference_checkout(parent, url, staging.name)
    args = ["clone"]
    if reference is not None:
        args.extend(["--reference", str(reference.resolve()), "--dissociate"])
    args.extend([url, staging.name])
    for attempt in range(_GIT_ATTEMPTS):
        if staging.exists():
            _remove_tree(staging)
        try:
            _git(parent, args)
        except SwebenchError as error:
            if staging.exists():
                _remove_tree(staging)
            if attempt + 1 == _GIT_ATTEMPTS or not _retryable_git(error):
                raise
            _pause_before_retry(attempt)
            continue
        try:
            _checkout_commit(staging, commit)
        except SwebenchError:
            if staging.exists():
                _remove_tree(staging)
            raise
        return


def _reference_checkout(parent: Path, url: str, staging_name: str) -> Path | None:
    """Another local clone of ``url`` whose objects can seed the next clone."""

    if not parent.is_dir():
        return None
    wanted = url.rstrip("/")
    for child in parent.iterdir():
        if child.name == staging_name or child.name.startswith("."):
            continue
        if not (child / ".git").is_dir():
            continue
        try:
            origin = _git(child, ["remote", "get-url", "origin"]).strip().rstrip("/")
        except SwebenchError:
            continue
        if origin == wanted:
            return child
    return None


def _checkout_commit(workspace: Path, commit: str) -> None:
    if not _has_commit(workspace, commit):
        _git_retry(workspace, ["fetch", "origin", commit])
    _git(workspace, ["checkout", "--detach", commit])
    _git(workspace, ["reset", "--hard", commit])
    _git(workspace, ["clean", "-fdx"])


def _has_commit(workspace: Path, commit: str) -> bool:
    completed = subprocess.run(
        ["git", "cat-file", "-e", f"{commit}^{{commit}}"],
        cwd=workspace,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return completed.returncode == 0


def _git_retry(workspace: Path, args: list[str]) -> str:
    for attempt in range(_GIT_ATTEMPTS):
        try:
            return _git(workspace, args)
        except SwebenchError as error:
            if attempt + 1 == _GIT_ATTEMPTS or not _retryable_git(error):
                raise
            _pause_before_retry(attempt)
    raise SwebenchError(f"{workspace}: git {' '.join(args)} failed")


def _retryable_git(error: SwebenchError) -> bool:
    text = str(error).lower()
    markers = (
        "early eof",
        "rpc failed",
        "connection reset",
        "connection was reset",
        "timed out",
        "could not resolve",
        "unable to access",
        "temporarily unavailable",
        "the requested url returned error: 429",
        "the requested url returned error: 502",
        "the requested url returned error: 503",
        "the requested url returned error: 504",
        "recv failure",
        "empty reply",
        "transfer closed",
    )
    return any(marker in text for marker in markers)


def _pause_before_retry(attempt: int) -> None:
    time.sleep(2**attempt)


def run_instances(
    instances: list[SweInstance],
    work_root: Path,
    *,
    mock: bool,
    model_name: str,
    preparer: Callable[[SweInstance, Path], Path] | None = None,
    runner: Callable[[Path, str], str] | None = None,
    include_hints: bool = True,
) -> list[SweInstanceResult]:
    """Prepare each instance, run the agent, and capture its patch.

    ``model_name`` is the caller's label. This function does not read ``.env``.
    A missing ``runner`` uses ``run_agent_on``; tests pass their own runner.
    One instance's failure is recorded and the rest continue.
    """

    if not isinstance(model_name, str):
        raise SwebenchError("model_name must be a string")
    prepare = preparer if preparer is not None else prepare_workspace
    invoke = runner if runner is not None else _agent_runner(mock)
    root = Path(work_root)
    root.mkdir(parents=True, exist_ok=True)
    results: list[SweInstanceResult] = []
    total = len(instances)
    for index, instance in enumerate(instances, start=1):
        print(f"[{index}/{total}] {instance.instance_id}", file=sys.stderr, flush=True)
        if not instance.problem_statement.strip():
            message = "empty problem_statement"
            print(f"[{index}/{total}] {instance.instance_id} failed: {message}", file=sys.stderr, flush=True)
            results.append(SweInstanceResult(instance.instance_id, "", False, message))
            continue
        try:
            workspace = prepare(instance, root)
            invoke(workspace, build_prompt(instance, include_hints=include_hints))
            patch = capture_patch(workspace)
        except Exception as error:  # noqa: BLE001 — one instance must not stop the batch
            message = f"{type(error).__name__}: {error}"
            print(f"[{index}/{total}] {instance.instance_id} failed: {message}", file=sys.stderr, flush=True)
            results.append(SweInstanceResult(instance.instance_id, "", False, message))
            continue
        results.append(SweInstanceResult(instance.instance_id, patch, patch_touches_tests(patch), ""))
    return results


def _agent_runner(mock: bool) -> Callable[[Path, str], str]:
    def invoke(workspace: Path, prompt: str) -> str:
        from evaluation.harness import run_agent_on

        return run_agent_on(
            workspace,
            prompt,
            mock=mock,
            system=SWE_SYSTEM,
            max_steps=SWE_MAX_STEPS,
        )

    return invoke


def _remove_tree(path: Path) -> None:
    def onerror(func, target, _exc_info) -> None:
        os.chmod(target, stat.S_IWRITE)
        func(target)

    shutil.rmtree(path, onerror=onerror)


def _diff_paths(patch: str) -> list[str]:
    paths: list[str] = []
    for left, right in _DIFF_PATHS.findall(patch):
        for path in (left, right):
            cleaned = path.strip().strip('"').replace("\\", "/")
            if cleaned and cleaned != "/dev/null":
                paths.append(cleaned)
    return paths


def _git(workspace: Path, args: list[str]) -> str:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=workspace,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError as error:
        raise SwebenchError(f"{workspace}: git is not available") from error
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise SwebenchError(f"{workspace}: git {' '.join(args)} failed: {detail}")
    return completed.stdout


def _instance_from_object(path: Path, line_number: int, data: dict) -> SweInstance:
    instance_id = data.get("instance_id")
    id_note = instance_id if isinstance(instance_id, str) else None
    values: dict[str, str] = {}
    for field in _FIELDS:
        value = data.get(field)
        if not isinstance(value, str):
            where = f"{path}: line {line_number}"
            if id_note is not None:
                where = f"{where}: instance_id {id_note}"
            raise SwebenchError(f"{where}: missing field {field}")
        values[field] = value
    return SweInstance(**values)


_WORK_DIR = Path(__file__).resolve().parent / "work"
_DATASET_NAME = "SWE-bench/SWE-bench_Lite"


def official_argv(
    predictions: Path,
    *,
    dataset_name: str,
    run_id: str,
    instance_ids: list[str],
) -> list[str]:
    """Build the official harness command. Does not import swebench or start it.

    ``dataset_name`` is passed through unchanged.
    """

    return [
        "python",
        "-m",
        "swebench.harness.run_evaluation",
        "--dataset_name",
        dataset_name,
        "--split",
        "test",
        "--predictions_path",
        str(predictions),
        "--run_id",
        run_id,
        "--instance_ids",
        *instance_ids,
    ]


def read_resolved(report_path: Path, *, submitted: int) -> ResolvedReport:
    """Read resolved instance ids from an official report.json."""

    path = Path(report_path)
    if not path.is_file():
        raise SwebenchError(f"{path}: report file not found")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SwebenchError(f"{path}: report is not valid JSON") from error
    if not isinstance(data, dict) or not isinstance(data.get("resolved_ids"), list):
        raise SwebenchError(f"{path}: report is missing resolved_ids")
    if any(not isinstance(item, str) for item in data["resolved_ids"]):
        raise SwebenchError(f"{path}: resolved_ids must be strings")
    if "resolved_instances" in data and data["resolved_instances"] != len(data["resolved_ids"]):
        raise SwebenchError(f"{path}: resolved_instances does not match resolved_ids")
    if submitted < 0:
        raise SwebenchError("submitted must be >= 0")
    resolved_ids = tuple(data["resolved_ids"])
    return ResolvedReport(resolved=len(resolved_ids), submitted=submitted, resolved_ids=resolved_ids)


def probe_official() -> str:
    """Return ``docker`` or ``swebench`` when that dependency is missing."""

    if not _command_ok(["docker", "info"]):
        return "docker"
    if not _command_ok([sys.executable, "-c", "import swebench"]):
        return "swebench"
    return ""


def main(
    argv: list[str] | None = None,
    *,
    preparer: Callable[[SweInstance, Path], Path] | None = None,
    runner: Callable[[Path, str], str] | None = None,
    probe: Callable[[], str] | None = None,
    executor: Callable[[list[str]], int] | None = None,
    report_path: Path | None = None,
) -> int:
    """Command line for listing a subset, writing predictions, or scoring them.

    Tests pass ``preparer`` and ``runner`` so ``--mock`` does not clone GitHub
    or call a model. ``probe`` and ``executor`` stand in for Docker and the
    official process.
    """

    parser = argparse.ArgumentParser(prog="python -m evaluation.swebench")
    parser.add_argument("--dataset")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--write-ids", dest="write_ids")
    parser.add_argument("--ids")
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument(
        "--no-hints",
        action="store_true",
        help="Omit hints_text from the prompt. The dataset row is otherwise unchanged.",
    )
    parser.add_argument("--predictions")
    parser.add_argument("--work", default=str(_WORK_DIR))
    parser.add_argument("--official", action="store_true")
    parser.add_argument("--run-id", dest="run_id", default="")
    parser.add_argument("--dataset-name", dest="dataset_name", default=_DATASET_NAME)
    args = parser.parse_args(argv)

    if args.mock and args.run:
        print("--run and --mock cannot be used together", file=sys.stderr)
        return 2
    if args.official:
        return _run_official(args, probe=probe, executor=executor, report_path=report_path)
    selecting = args.list or args.write_ids is not None or args.mock or args.run
    if not selecting:
        parser.print_usage(sys.stderr)
        return 2
    try:
        chosen = _instances_for(args)
    except (SwebenchError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    if args.list:
        for instance in chosen:
            print(instance.instance_id)
    if args.write_ids is not None:
        destination = Path(args.write_ids)
        destination.parent.mkdir(parents=True, exist_ok=True)
        text = "".join(f"{instance.instance_id}\n" for instance in chosen)
        destination.write_text(text, encoding="utf-8")
    if not (args.mock or args.run):
        return 0
    if not args.predictions:
        print("missing --predictions", file=sys.stderr)
        return 2
    model_name = MOCK_MODEL_NAME if args.mock else _live_model_name()
    results = run_instances(
        chosen,
        Path(args.work),
        mock=args.mock,
        model_name=model_name,
        preparer=preparer,
        runner=runner,
        include_hints=not args.no_hints,
    )
    prediction_path = Path(args.predictions)
    write_predictions(results, prediction_path, model_name=model_name)
    write_summary(
        prediction_path.with_name("summary.json"),
        dataset=str(args.dataset),
        seed=args.seed,
        limit=None if args.ids else args.limit,
        model_name=model_name,
        results=results,
        include_hints=False if args.no_hints else None,
    )
    print(f"predictions: {len(results)}")
    print(f"empty_patches: {sum(item.model_patch == '' for item in results)}")
    print(f"test_files_touched: {sum(item.test_files_touched for item in results)}")
    print(f"errors: {sum(bool(item.error) for item in results)}")
    for item in results:
        if item.error:
            print(f"error: {item.instance_id}: {item.error}")
    if results and all(item.model_patch == "" and item.error for item in results):
        return 1
    return 0


def _instances_for(args: argparse.Namespace) -> list[SweInstance]:
    if not args.dataset:
        raise SwebenchError("missing --dataset")
    instances = load_instances(Path(args.dataset))
    instance_ids = _read_ids(Path(args.ids)) if args.ids else None
    return select_instances(instances, instance_ids=instance_ids, limit=args.limit, seed=args.seed)


def _read_ids(path: Path) -> list[str]:
    if not path.is_file():
        raise SwebenchError(f"{path}: id file not found")
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _live_model_name() -> str:
    from microcode.model.config import load_model_config

    return load_model_config().model


def _run_official(
    args: argparse.Namespace,
    *,
    probe: Callable[[], str] | None,
    executor: Callable[[list[str]], int] | None,
    report_path: Path | None,
) -> int:
    if not args.run_id:
        print("missing --run-id", file=sys.stderr)
        return 2
    if not args.predictions:
        print("missing --predictions", file=sys.stderr)
        return 2
    prediction_path = Path(args.predictions)
    missing = (probe if probe is not None else probe_official)()
    if missing:
        print(f"missing {missing}", file=sys.stderr)
        return 2
    try:
        rows = _read_predictions(prediction_path)
    except (SwebenchError, OSError, json.JSONDecodeError) as error:
        print(error, file=sys.stderr)
        return 2
    model_name = str(rows[0].get("model_name_or_path", "")) if rows else ""
    argv = official_argv(
        prediction_path,
        dataset_name=args.dataset_name,
        run_id=args.run_id,
        instance_ids=[str(row["instance_id"]) for row in rows],
    )
    code = (executor if executor is not None else _execute_official)(argv)
    if code != 0:
        print(f"official harness exited {code}", file=sys.stderr)
        return 1
    found = Path(report_path) if report_path is not None else _collect_official_report(args.run_id, model_name)
    try:
        report = read_resolved(found, submitted=len(rows))
    except SwebenchError as error:
        print(error, file=sys.stderr)
        return 2
    _attach_resolved(
        prediction_path.with_name("summary.json"),
        report,
        dataset=str(args.dataset or ""),
        model_name=model_name,
        rows=rows,
    )
    print(f"resolved: {report.resolved}/{report.submitted}")
    return 0


def _read_predictions(path: Path) -> list[dict]:
    if not path.is_file():
        raise SwebenchError(f"{path}: predictions file not found")
    rows: list[dict] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as error:
            raise SwebenchError(f"{path}: line {line_number} is not a JSON object") from error
        if not isinstance(item, dict) or not isinstance(item.get("instance_id"), str):
            raise SwebenchError(f"{path}: line {line_number} is missing instance_id")
        rows.append(item)
    return rows


def _attach_resolved(
    path: Path,
    report: ResolvedReport,
    *,
    dataset: str,
    model_name: str,
    rows: list[dict],
) -> None:
    if path.is_file():
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise SwebenchError(f"{path}: summary is not a JSON object")
    else:
        payload = {
            "dataset": dataset,
            "seed": None,
            "limit": None,
            "model_name_or_path": model_name,
            "instances": len(rows),
            "empty_patches": sum(row.get("model_patch", "") == "" for row in rows),
            "test_files_touched": 0,
            "errors": 0,
        }
    payload["resolved"] = report.resolved
    payload["resolved_ids"] = list(report.resolved_ids)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _report_filename(run_id: str, model_name: str) -> str:
    safe_run = run_id.replace("/", "__")
    safe_model = model_name.replace("/", "__")
    return f"{safe_model}.{safe_run}.json"


def _default_report_path(run_id: str, model_name: str) -> Path:
    """Official aggregate report, stored under ``evaluation/reports``."""

    return Path("evaluation") / "reports" / _report_filename(run_id, model_name)


def _collect_official_report(run_id: str, model_name: str) -> Path:
    """Move the harness report out of the cwd, then return the stored path."""

    destination = _default_report_path(run_id, model_name)
    written = Path(_report_filename(run_id, model_name))
    if written.is_file() and written.resolve() != destination.resolve():
        destination.parent.mkdir(parents=True, exist_ok=True)
        written.replace(destination)
    return destination


def _official_child_env() -> dict[str, str]:
    """Environment for the official harness process.

    On Windows, prepend a ``sitecustomize`` that writes text files with LF.
    The harness copies those scripts into a Linux container.
    """

    env = os.environ.copy()
    if os.name != "nt":
        return env
    hook = Path(__file__).resolve().parent / "_lf_site"
    current = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(hook) if not current else str(hook) + os.pathsep + current
    return env


def _execute_official(argv: list[str]) -> int:
    command = [sys.executable, *argv[1:]]
    completed = subprocess.run(command, check=False, env=_official_child_env())
    return completed.returncode


def _command_ok(args: list[str]) -> bool:
    try:
        completed = subprocess.run(args, check=False, capture_output=True, text=True)
    except FileNotFoundError:
        return False
    return completed.returncode == 0


if __name__ == "__main__":
    raise SystemExit(main())
