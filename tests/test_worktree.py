from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest
import yaml

import microcode.tools  # noqa: F401  # Finish tools package import before command catalog setup.
from microcode.agent.graph import run_graph_turn
from microcode.agents.loader import get_loader, reset_loaders
from microcode.agents.tasks import get_task_manager, inject_pending_notifications, reset_task_managers
from microcode.hooks.invoke import invoke_tool
from microcode.session.permissions import PermissionStore
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext
from microcode.types import AgentStep, ChatMessage
from microcode.worktree.changes import has_unpushed_commits, has_worktree_changes
from microcode.worktree.gitcmd import run_git
from microcode.worktree.manager import WorktreeManager, reset_managers
from microcode.worktree.models import WorktreeError
from microcode.worktree.notice import generate_worktree_name
from microcode.worktree.setup import gitignore_match, perform_post_creation_setup
from microcode.worktree.slug import flatten_slug, validate_slug


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout
    return completed


def _init_repo(tmp_path: Path) -> None:
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "microcode@example.com")
    _git(tmp_path, "config", "user.name", "MicroCode")
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    (tmp_path / "server.py").write_text("print('main')\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(".microcode/\n.env\n.venv/\n", encoding="utf-8")
    _git(tmp_path, "add", "README.md", "server.py", ".gitignore")
    _git(tmp_path, "commit", "-m", "init")


class _WriteThenDone:
    def __init__(self, path: str, content: str) -> None:
        self._steps = [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "write_file", "input": {"path": path, "content": content}}],
            ),
            AgentStep(type="assistant", content="done"),
        ]
        self.calls = 0
        self.seen: list[list[ChatMessage]] = []

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        self.seen.append(list(messages))
        step = self._steps[min(self.calls, len(self._steps) - 1)]
        self.calls += 1
        return step


@pytest.fixture(autouse=True)
def _reset_worktree_managers() -> None:
    reset_managers()
    yield
    reset_managers()


def test_validate_and_flatten_slug() -> None:
    assert validate_slug("agent-3f2b1c0a") is None
    assert validate_slug("team-refactor/alice") is None
    assert flatten_slug("team-refactor/alice") == "team-refactor+alice"
    assert validate_slug("") is not None
    assert validate_slug("a" * 65) is not None
    assert validate_slug("../etc") is not None
    assert validate_slug("foo//bar") is not None
    assert validate_slug("foo/.") is not None
    assert validate_slug("foo bar") is not None
    name = generate_worktree_name()
    assert name.startswith("agent-")
    assert len(name) == len("agent-") + 8


def test_create_worktree_under_microcode(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-3f2b1c0a")
    path = Path(worktree.path)
    assert path == (tmp_path / ".microcode" / "worktrees" / "agent-3f2b1c0a").resolve()
    assert path.is_dir()
    assert worktree.branch == "worktree-agent-3f2b1c0a"
    listed = _git(tmp_path, "worktree", "list")
    assert "agent-3f2b1c0a" in listed.stdout
    assert "worktree-agent-3f2b1c0a" in listed.stdout
    assert (path / "README.md").read_text(encoding="utf-8") == "hello\n"
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == "hello\n"


def test_invalid_slug_does_not_create_outside_repo(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    outside = tmp_path.parent / "escaped-worktree"
    with pytest.raises(WorktreeError):
        manager.create("../etc")
    with pytest.raises(WorktreeError):
        manager.create("foo/..")
    assert not outside.exists()
    assert not (tmp_path / ".microcode" / "worktrees").exists() or not any(
        (tmp_path / ".microcode" / "worktrees").iterdir()
    )


def test_fast_restore_skips_worktree_add(tmp_path: Path, monkeypatch) -> None:
    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    first = manager.create("agent-3f2b1c0a")
    reset_managers()
    restored_manager = WorktreeManager(tmp_path)
    calls: list[list[str]] = []
    original = run_git

    def wrapped(args, cwd, **kwargs):
        calls.append(list(args))
        return original(args, cwd, **kwargs)

    monkeypatch.setattr("microcode.worktree.manager.run_git", wrapped)
    restored = restored_manager.create("agent-3f2b1c0a")
    assert restored.path == first.path
    assert restored.head_commit == first.head_commit
    assert not any(args[:2] == ["worktree", "add"] for args in calls)


def test_change_detection_and_fail_closed(tmp_path: Path, monkeypatch) -> None:
    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-aaaaaaaa")
    assert has_worktree_changes(worktree.path, worktree.head_commit) is False
    Path(worktree.path, "notes.txt").write_text("changed\n", encoding="utf-8")
    assert has_worktree_changes(worktree.path, worktree.head_commit) is True
    Path(worktree.path, "notes.txt").unlink()
    _git(Path(worktree.path), "commit", "--allow-empty", "-m", "empty")
    assert has_worktree_changes(worktree.path, worktree.head_commit) is True

    def boom(*_args, **_kwargs):
        raise OSError("git missing")

    monkeypatch.setattr("microcode.worktree.changes.run_git", boom)
    assert has_worktree_changes(worktree.path, worktree.head_commit) is True
    assert has_unpushed_commits(worktree.path) is True


def test_setup_files_and_pycache_are_not_worktree_changes(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / ".gitignore").write_text(".env\n.venv/\n", encoding="utf-8")
    _git(tmp_path, "add", ".gitignore")
    _git(tmp_path, "commit", "-m", "stop ignoring microcode")
    local = tmp_path / ".microcode"
    local.mkdir()
    (local / "permissions.local.yaml").write_text("rules: []\n", encoding="utf-8")
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-setup011")
    status = _git(Path(worktree.path), "status", "--porcelain")
    assert ".microcode" in status.stdout
    cache = Path(worktree.path) / "pkg" / "__pycache__"
    cache.mkdir(parents=True)
    (cache / "mod.cpython-312.pyc").write_text("bytecode\n", encoding="utf-8")
    assert has_worktree_changes(worktree.path, worktree.head_commit) is False
    manager.remove("agent-setup011")
    assert not Path(worktree.path).exists()


def test_remove_rejects_dirty_worktree(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-bbbbbbbb")
    Path(worktree.path, "dirty.txt").write_text("keep\n", encoding="utf-8")
    with pytest.raises(WorktreeError, match="changes"):
        manager.remove("agent-bbbbbbbb")
    assert Path(worktree.path).is_dir()
    manager.remove("agent-bbbbbbbb", discard_changes=True)
    assert not Path(worktree.path).exists()


def test_restore_keeps_committed_worktree(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    first = manager.create("agent-3f2b1c0a")
    Path(first.path, "notes.txt").write_text("kept\n", encoding="utf-8")
    _git(Path(first.path), "add", "notes.txt")
    _git(Path(first.path), "commit", "-m", "child")
    reset_managers()
    restored_manager = WorktreeManager(tmp_path)
    restored = restored_manager.create("agent-3f2b1c0a")
    assert restored.head_commit == first.head_commit
    assert has_worktree_changes(restored.path, restored.head_commit) is True
    with pytest.raises(WorktreeError, match="changes"):
        restored_manager.remove("agent-3f2b1c0a")
    assert Path(restored.path).is_dir()
    reset_managers()
    with pytest.raises(WorktreeError, match="changes"):
        WorktreeManager(tmp_path).remove("agent-3f2b1c0a")
    assert Path(first.path).is_dir()


def test_create_fails_outside_git_repo(tmp_path: Path) -> None:
    marker = tmp_path / "keep.txt"
    marker.write_text("stay\n", encoding="utf-8")
    manager = WorktreeManager(tmp_path)
    with pytest.raises(WorktreeError, match="git repository"):
        manager.create("agent-cccccccc")
    assert marker.read_text(encoding="utf-8") == "stay\n"
    assert not (tmp_path / ".microcode" / "worktrees").exists()


def test_gitignore_keeps_worktrees_ignored() -> None:
    root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        ["git", "check-ignore", "-q", ".microcode/worktrees/agent-3f2b1c0a"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0
    gitignore = (root / ".gitignore").read_text(encoding="utf-8")
    assert ".microcode/*" in gitignore


def test_new_worktree_copies_local_config_but_not_env(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    local = tmp_path / ".microcode"
    local.mkdir()
    (local / "permissions.local.yaml").write_text("rules:\n  - write_file(notes.txt)\n", encoding="utf-8")
    (local / "hooks.local.yaml").write_text("hooks: []\n", encoding="utf-8")
    (local / "mcp.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=demo\n", encoding="utf-8")
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-setup001")
    copied = Path(worktree.path) / ".microcode" / "permissions.local.yaml"
    assert copied.read_text(encoding="utf-8") == "rules:\n  - write_file(notes.txt)\n"
    assert (Path(worktree.path) / ".microcode" / "hooks.local.yaml").is_file()
    assert (Path(worktree.path) / ".microcode" / "mcp.json").is_file()
    assert not (Path(worktree.path) / ".env").exists()


def test_fast_restore_skips_post_creation_setup(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    local = tmp_path / ".microcode"
    local.mkdir()
    (local / "permissions.local.yaml").write_text("rules: []\n", encoding="utf-8")
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-setup002")
    copied = Path(worktree.path) / ".microcode" / "permissions.local.yaml"
    assert copied.is_file()
    copied.unlink()
    reset_managers()
    restored = WorktreeManager(tmp_path).create("agent-setup002")
    assert restored.path == worktree.path
    assert not copied.exists()


def test_worktreeinclude_copies_env(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / ".env").write_text("SECRET=demo\n", encoding="utf-8")
    (tmp_path / ".worktreeinclude").write_text(".env\n", encoding="utf-8")
    assert gitignore_match(".env", [".env"])
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-setup003")
    assert (Path(worktree.path) / ".env").read_text(encoding="utf-8") == "SECRET=demo\n"


def test_dependency_dir_is_linked_or_warns(tmp_path: Path, monkeypatch, capsys) -> None:
    _init_repo(tmp_path)
    venv = tmp_path / ".venv"
    venv.mkdir()
    (venv / "marker.txt").write_text("dep\n", encoding="utf-8")
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-setup004")
    linked = Path(worktree.path) / ".venv"
    if (linked / "marker.txt").is_file():
        assert (linked / "marker.txt").read_text(encoding="utf-8") == "dep\n"
        assert linked.is_symlink() or bool(getattr(linked, "is_junction", lambda: False)())
        (linked / "marker.txt").write_text("linked\n", encoding="utf-8")
        assert (venv / "marker.txt").read_text(encoding="utf-8") == "linked\n"
    else:
        captured = capsys.readouterr()
        assert "could not link .venv" in captured.err
        assert Path(worktree.path).is_dir()

    def boom(*_args, **_kwargs):
        raise OSError("no privilege")

    monkeypatch.setattr("microcode.worktree.setup._link_directory", boom)
    reset_managers()
    warned = WorktreeManager(tmp_path).create("agent-setup005")
    captured = capsys.readouterr()
    assert Path(warned.path).is_dir()
    assert "could not link .venv" in captured.err
    assert not (Path(warned.path) / ".venv").exists()


def test_hooks_path_uses_worktree_config(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-setup006")
    configured = _git(Path(worktree.path), "config", "--worktree", "--get", "core.hooksPath")
    expected = str((tmp_path / ".git" / "hooks").resolve())
    assert Path(configured.stdout.strip()).resolve() == Path(expected)
    main = subprocess.run(
        ["git", "config", "--get", "core.hooksPath"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert main.returncode != 0 or not main.stdout.strip()


def test_tool_cwd_write_stays_inside_worktree(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    started = os.getcwd()
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-setup007")
    tools = create_default_tool_registry()
    context = ToolContext(
        cwd=worktree.path,
        control_cwd=str(tmp_path),
        permission_mode="yes",
    )
    written = invoke_tool(
        tools,
        "write_file",
        {"path": "server.py", "content": "print('worktree')\n"},
        context,
    )
    assert written.ok, written.output
    assert (Path(worktree.path) / "server.py").read_text(encoding="utf-8") == "print('worktree')\n"
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    escaped = invoke_tool(
        tools,
        "write_file",
        {"path": str(tmp_path / "server.py"), "content": "print('escaped')\n"},
        context,
    )
    assert not escaped.ok
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    assert os.getcwd() == started


def test_bash_cwd_stays_inside_worktree(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-bashcwd1")
    Path(worktree.path, "marker.txt").write_text("worktree-ok", encoding="utf-8")
    context = ToolContext(
        cwd=worktree.path,
        control_cwd=str(tmp_path),
        permission_mode="yes",
    )
    tools = create_default_tool_registry()
    inside = invoke_tool(
        tools,
        "Bash",
        {"command": 'python -c "print(open(\'marker.txt\', encoding=\'utf-8\').read())"'},
        context,
    )
    escaped = invoke_tool(
        tools,
        "Bash",
        {"command": "echo escaped", "cwd": str(tmp_path)},
        context,
    )
    assert inside.ok, inside.output
    assert "worktree-ok" in inside.output
    assert not escaped.ok
    reset_managers()


def test_graph_tool_cwd_keeps_control_plane_on_parent(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    reset_loaders()
    reset_task_managers()
    agents = tmp_path / ".microcode" / "agents"
    agents.mkdir(parents=True)
    (agents / "secret.md").write_text(
        "---\nname: secret\ndescription: Parent only agent.\n---\nStay on the parent repo.\n",
        encoding="utf-8",
    )
    (tmp_path / ".microcode" / "permissions.yaml").write_text(
        yaml.safe_dump({"rules": ["deny: write_file(blocked.py)"]}, sort_keys=False),
        encoding="utf-8",
    )
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-setup008")
    wt_agents = Path(worktree.path) / ".microcode" / "agents"
    wt_agents.mkdir(parents=True, exist_ok=True)
    (wt_agents / "secret.md").write_text(
        "---\nname: impostor\ndescription: Worktree agent.\n---\nWrong root.\n",
        encoding="utf-8",
    )
    (Path(worktree.path) / ".microcode" / "permissions.yaml").write_text(
        yaml.safe_dump({"rules": ["write_file(blocked.py)"]}, sort_keys=False),
        encoding="utf-8",
    )
    parent_loader = get_loader(tmp_path)
    worktree_loader = get_loader(worktree.path)
    assert parent_loader.get("secret") is not None
    assert worktree_loader.get("impostor") is not None
    assert get_loader(str(tmp_path)).get("secret") is not None

    parent_tasks = get_task_manager(str(tmp_path))
    task = parent_tasks.create(name="review", agent_type="general", background=True)
    parent_tasks.complete(task.id, result="from parent")
    injected = inject_pending_notifications(str(tmp_path), [{"role": "user", "content": "go"}])
    worktree_injected = inject_pending_notifications(worktree.path, [{"role": "user", "content": "go"}])
    assert any("<task-notification>" in str(item.get("content") or "") for item in injected)
    assert worktree_injected == [{"role": "user", "content": "go"}]

    tools = create_default_tool_registry()
    store = PermissionStore(tmp_path)
    context = ToolContext(
        cwd=worktree.path,
        control_cwd=str(tmp_path),
        permission_mode="yes",
        permissions=store,
    )
    denied = invoke_tool(
        tools,
        "write_file",
        {"path": "blocked.py", "content": "nope\n"},
        context,
    )
    assert not denied.ok
    assert "Permission denied" in denied.output
    assert not (Path(worktree.path) / "blocked.py").exists()

    model = _WriteThenDone("server.py", "print('graph')\n")
    messages = run_graph_turn(
        model=model,
        tools=create_default_tool_registry(),
        messages=[{"role": "user", "content": "write server"}],
        cwd=str(tmp_path),
        tool_cwd=worktree.path,
        permission_mode="yes",
        nested=True,
    )
    assert messages[-1]["content"] == "done"
    assert (Path(worktree.path) / "server.py").read_text(encoding="utf-8") == "print('graph')\n"
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    reset_loaders()
    reset_task_managers()


def test_setup_copy_failure_is_warning(tmp_path: Path, monkeypatch) -> None:
    _init_repo(tmp_path)
    local = tmp_path / ".microcode"
    local.mkdir()
    (local / "permissions.local.yaml").write_text("rules: []\n", encoding="utf-8")
    manager = WorktreeManager(tmp_path)

    def boom(*_args, **_kwargs):
        raise OSError("copy failed")

    monkeypatch.setattr("microcode.worktree.setup.shutil.copy2", boom)
    worktree = manager.create("agent-setup009")
    assert Path(worktree.path).is_dir()
    warnings = perform_post_creation_setup(tmp_path, worktree.path)
    assert any("could not copy" in item for item in warnings)


def _discover_agent(tools, cwd: str) -> None:
    tools.execute("ToolSearch", {"query": "select:Agent"}, ToolContext(cwd=cwd))


def _worktree_dirs(root: Path) -> list[Path]:
    folder = root / ".microcode" / "worktrees"
    if not folder.exists():
        return []
    return [path for path in folder.iterdir() if path.is_dir()]


class _AgentWriteModel:
    def __init__(self, path: str, content: str, summary: str = "wrote") -> None:
        self._steps = [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "w", "toolName": "write_file", "input": {"path": path, "content": content}}],
            ),
            AgentStep(type="assistant", content=summary),
        ]
        self.calls = 0
        self.seen: list[list[ChatMessage]] = []

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        self.seen.append(list(messages))
        step = self._steps[min(self.calls, len(self._steps) - 1)]
        self.calls += 1
        return step


def test_agent_isolation_writes_worktree_and_keeps_changes(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    reset_task_managers()
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    model = _AgentWriteModel("server.py", "print('child')\n", "child wrote")
    result = tools.execute(
        "Agent",
        {
            "description": "edit",
            "prompt": "update server",
            "subagent_type": "general",
            "isolation": "worktree",
            "name": "editor",
        },
        ToolContext(cwd=str(tmp_path), model=model, permission_mode="yes"),
    )
    assert result.ok, result.output
    assert "Worktree kept at" in result.output
    assert "Review before merge." in result.output
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    kept = _worktree_dirs(tmp_path)
    assert len(kept) == 1
    assert (kept[0] / "server.py").read_text(encoding="utf-8") == "print('child')\n"
    assert str(kept[0]) in result.output
    assert any("[WORKTREE CONTEXT]" in str(item.get("content") or "") for seen in model.seen for item in seen)
    assert any(str(tmp_path) in str(item.get("content") or "") for seen in model.seen for item in seen)
    reset_task_managers()


def test_definition_isolation_and_empty_call_cannot_disable(tmp_path: Path, monkeypatch) -> None:
    _init_repo(tmp_path)
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "home"))
    reset_loaders()
    reset_task_managers()
    agents = tmp_path / ".microcode" / "agents"
    agents.mkdir(parents=True)
    (agents / "isolated.md").write_text(
        "---\nname: isolated\ndescription: isolated writer\nisolation: worktree\n---\nWrite in the worktree.\n",
        encoding="utf-8",
    )
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    result = tools.execute(
        "Agent",
        {
            "description": "edit",
            "prompt": "update server",
            "subagent_type": "isolated",
            "isolation": "",
            "name": "iso",
        },
        ToolContext(
            cwd=str(tmp_path),
            model=_AgentWriteModel("server.py", "print('defined')\n"),
            permission_mode="yes",
        ),
    )
    assert result.ok, result.output
    assert "Worktree kept at" in result.output
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    kept = _worktree_dirs(tmp_path)
    assert kept and (kept[0] / "server.py").read_text(encoding="utf-8") == "print('defined')\n"
    reset_loaders()
    reset_task_managers()


def test_unisolated_agent_keeps_main_workspace(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    reset_task_managers()
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    result = tools.execute(
        "Agent",
        {"description": "edit", "prompt": "update server", "subagent_type": "general"},
        ToolContext(
            cwd=str(tmp_path),
            model=_AgentWriteModel("server.py", "print('main-edit')\n"),
            permission_mode="yes",
        ),
    )
    assert result.ok, result.output
    assert "Worktree" not in result.output
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main-edit')\n"
    assert _worktree_dirs(tmp_path) == []
    reset_task_managers()


def test_clean_worktree_is_removed(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    reset_task_managers()
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    result = tools.execute(
        "Agent",
        {
            "description": "look",
            "prompt": "summarize",
            "subagent_type": "explore",
            "isolation": "worktree",
        },
        ToolContext(
            cwd=str(tmp_path),
            model=type("M", (), {"next": lambda self, messages, on_text_delta=None: AgentStep(type="assistant", content="looked")})(),
            permission_mode="yes",
        ),
    )
    assert result.ok, result.output
    assert "Worktree cleaned up." in result.output
    assert _worktree_dirs(tmp_path) == []
    reset_task_managers()


def test_fork_isolation_default_and_explicit(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    reset_task_managers()
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    plain = tools.execute(
        "Agent",
        {"description": "fork", "prompt": "continue"},
        ToolContext(
            cwd=str(tmp_path),
            model=type("M", (), {"next": lambda self, messages, on_text_delta=None: AgentStep(type="assistant", content="Scope: done")})(),
        ),
    )
    assert plain.ok
    get_task_manager(str(tmp_path)).wait_for_background(timeout=3)
    assert _worktree_dirs(tmp_path) == []

    reset_task_managers()
    model = _AgentWriteModel("server.py", "print('fork')\n", "Scope: fork wrote")
    isolated = tools.execute(
        "Agent",
        {"description": "fork", "prompt": "continue", "isolation": "worktree", "name": "fork"},
        ToolContext(cwd=str(tmp_path), model=model, permission_mode="yes"),
    )
    assert isolated.ok
    get_task_manager(str(tmp_path)).wait_for_background(timeout=3)
    kept = _worktree_dirs(tmp_path)
    assert kept and (kept[0] / "server.py").read_text(encoding="utf-8") == "print('fork')\n"
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    assert any("[WORKTREE CONTEXT]" in str(item.get("content") or "") for seen in model.seen for item in seen)
    reset_task_managers()


def test_manager_does_not_recommit_child_commit(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    reset_task_managers()
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))

    class SelfCommitModel:
        def __init__(self) -> None:
            self.calls = 0

        def next(self, messages, on_text_delta=None):
            self.calls += 1
            if self.calls == 1:
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "w", "toolName": "write_file", "input": {"path": "server.py", "content": "print('self')\n"}}],
                )
            if self.calls == 2:
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "a", "toolName": "git", "input": {"action": "add", "paths": ["server.py"]}}],
                )
            if self.calls == 3:
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "c", "toolName": "git", "input": {"action": "commit", "message": "child commit"}}],
                )
            return AgentStep(type="assistant", content="self committed")

    result = tools.execute(
        "Agent",
        {
            "description": "edit",
            "prompt": "update server",
            "subagent_type": "general",
            "isolation": "worktree",
            "name": "self",
        },
        ToolContext(cwd=str(tmp_path), model=SelfCommitModel(), permission_mode="yes"),
    )
    assert result.ok, result.output
    kept = _worktree_dirs(tmp_path)
    assert kept
    log = _git(kept[0], "log", "--oneline").stdout
    assert "child commit" in log
    assert "microcode: general self" not in log
    reset_task_managers()


def test_manager_commit_excludes_env(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / ".gitignore").write_text(".microcode/\n.venv/\n", encoding="utf-8")
    _git(tmp_path, "add", ".gitignore")
    _git(tmp_path, "commit", "-m", "unignore env")
    (tmp_path / ".env").write_text("SECRET=demo\n", encoding="utf-8")
    (tmp_path / ".worktreeinclude").write_text(".env\n", encoding="utf-8")
    reset_task_managers()
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    result = tools.execute(
        "Agent",
        {
            "description": "edit",
            "prompt": "update server",
            "subagent_type": "general",
            "isolation": "worktree",
            "name": "envcheck",
        },
        ToolContext(
            cwd=str(tmp_path),
            model=_AgentWriteModel("server.py", "print('env')\n"),
            permission_mode="yes",
        ),
    )
    assert result.ok, result.output
    kept = _worktree_dirs(tmp_path)
    assert kept
    names = _git(kept[0], "show", "--name-only", "--pretty=format:", "HEAD").stdout
    assert "server.py" in names
    assert ".env" not in names
    reset_task_managers()


def test_manager_commit_skips_included_ignored_files(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / ".gitignore").write_text(".microcode/\n.env\n.venv/\nsecrets.json\n", encoding="utf-8")
    _git(tmp_path, "add", ".gitignore")
    _git(tmp_path, "commit", "-m", "ignore secrets")
    (tmp_path / "secrets.json").write_text('{"token":"demo"}\n', encoding="utf-8")
    (tmp_path / ".worktreeinclude").write_text("secrets.json\n", encoding="utf-8")
    reset_task_managers()
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    result = tools.execute(
        "Agent",
        {
            "description": "edit",
            "prompt": "update server",
            "subagent_type": "general",
            "isolation": "worktree",
            "name": "secretcheck",
        },
        ToolContext(
            cwd=str(tmp_path),
            model=_AgentWriteModel("server.py", "print('secret')\n"),
            permission_mode="yes",
        ),
    )
    assert result.ok, result.output
    kept = _worktree_dirs(tmp_path)
    assert kept
    assert (kept[0] / "secrets.json").is_file()
    names = _git(kept[0], "show", "--name-only", "--pretty=format:", "HEAD").stdout
    assert "server.py" in names
    assert "secrets.json" not in names
    reset_task_managers()


def test_tool_search_refreshes_agent_from_control_cwd(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    isolated = tmp_path / "isolated-cwd"
    isolated.mkdir()
    tools = create_default_tool_registry()
    tools.cwd = str(tmp_path)
    result = tools.execute(
        "ToolSearch",
        {"query": "select:Agent"},
        ToolContext(cwd=str(isolated), control_cwd=str(tmp_path)),
    )
    assert result.ok, result.output
    assert Path(tools.cwd).resolve() == tmp_path.resolve()


def test_isolated_load_skill_reads_parent_skills(tmp_path: Path) -> None:
    from microcode.skills.activation import activated_skills, reset_activation

    _init_repo(tmp_path)
    skill = tmp_path / ".microcode" / "skills" / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: demo skill\n---\nDo the demo.\n",
        encoding="utf-8",
    )
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-setup010")
    assert not (Path(worktree.path) / ".microcode" / "skills" / "demo" / "SKILL.md").exists()
    reset_activation()
    tools = create_default_tool_registry()
    result = tools.execute(
        "load_skill",
        {"name": "demo"},
        ToolContext(cwd=worktree.path, control_cwd=str(tmp_path)),
    )
    assert result.ok, result.output
    assert "SKILL: demo" in result.output
    assert "demo" in activated_skills(tmp_path)
    reset_activation()


def test_non_git_isolation_leaves_files(tmp_path: Path) -> None:
    marker = tmp_path / "server.py"
    marker.write_text("print('main')\n", encoding="utf-8")
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    result = tools.execute(
        "Agent",
        {
            "description": "edit",
            "prompt": "update server",
            "subagent_type": "general",
            "isolation": "worktree",
        },
        ToolContext(
            cwd=str(tmp_path),
            model=_AgentWriteModel("server.py", "print('nope')\n"),
            permission_mode="yes",
        ),
    )
    assert not result.ok
    assert marker.read_text(encoding="utf-8") == "print('main')\n"
    assert not (tmp_path / ".microcode" / "worktrees").exists()


def test_parallel_worktree_agents_do_not_clash(tmp_path: Path) -> None:
    import threading

    _init_repo(tmp_path)
    reset_task_managers()
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))

    class ParallelModel:
        def __init__(self) -> None:
            self.lock = threading.Lock()

        def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
            joined = "\n".join(str(item.get("content") or "") for item in messages)
            wrote = any(item.get("role") == "tool_result" for item in messages)
            with self.lock:
                if wrote:
                    return AgentStep(type="assistant", content="parallel done")
                if "WRITE_A" in joined:
                    return AgentStep(
                        type="tool_calls",
                        calls=[{"id": "a", "toolName": "write_file", "input": {"path": "server.py", "content": "print('A')\n"}}],
                    )
                return AgentStep(
                    type="tool_calls",
                    calls=[{"id": "b", "toolName": "write_file", "input": {"path": "server.py", "content": "print('B')\n"}}],
                )

    model = ParallelModel()
    first = tools.execute(
        "Agent",
        {
            "description": "a",
            "prompt": "WRITE_A",
            "subagent_type": "general",
            "isolation": "worktree",
            "run_in_background": True,
            "name": "writer-a",
        },
        ToolContext(cwd=str(tmp_path), model=model, permission_mode="yes"),
    )
    second = tools.execute(
        "Agent",
        {
            "description": "b",
            "prompt": "WRITE_B",
            "subagent_type": "general",
            "isolation": "worktree",
            "run_in_background": True,
            "name": "writer-b",
        },
        ToolContext(cwd=str(tmp_path), model=model, permission_mode="yes"),
    )
    assert first.ok and second.ok
    get_task_manager(str(tmp_path)).wait_for_background(timeout=5)
    kept = _worktree_dirs(tmp_path)
    contents = sorted((path / "server.py").read_text(encoding="utf-8") for path in kept)
    assert contents == ["print('A')\n", "print('B')\n"]
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    reset_task_managers()


def test_timeout_keeps_worktree_until_child_finishes(tmp_path: Path, monkeypatch) -> None:
    import time

    from microcode.tools import registry as registry_mod

    _init_repo(tmp_path)
    reset_task_managers()
    monkeypatch.setattr(registry_mod, "SUBAGENT_TIMEOUT_SECONDS", 0.2)
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))

    class SlowModel:
        def next(self, messages, on_text_delta=None):
            time.sleep(0.6)
            return AgentStep(type="assistant", content="slow done")

    moved = tools.execute(
        "Agent",
        {
            "description": "slow",
            "prompt": "wait",
            "subagent_type": "explore",
            "isolation": "worktree",
        },
        ToolContext(cwd=str(tmp_path), model=SlowModel(), permission_mode="yes"),
    )
    assert moved.ok
    assert "background" in moved.output.lower()
    assert _worktree_dirs(tmp_path)
    get_task_manager(str(tmp_path)).wait_for_background(timeout=3)
    assert _worktree_dirs(tmp_path) == []
    reset_task_managers()


def test_cancel_cleans_unchanged_worktree(tmp_path: Path) -> None:
    import threading
    import time

    from microcode.agent.cancel import TurnCancel, TurnCancelled

    _init_repo(tmp_path)
    reset_task_managers()
    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    cancel = TurnCancel()

    class SlowModel:
        def next(self, messages, on_text_delta=None):
            time.sleep(0.4)
            return AgentStep(type="assistant", content="slow")

    def stop_soon() -> None:
        time.sleep(0.05)
        cancel.cancel()

    threading.Thread(target=stop_soon, daemon=True).start()
    try:
        tools.execute(
            "Agent",
            {
                "description": "slow",
                "prompt": "wait",
                "subagent_type": "explore",
                "isolation": "worktree",
            },
            ToolContext(cwd=str(tmp_path), model=SlowModel(), cancel=cancel, permission_mode="yes"),
        )
        raised = False
    except TurnCancelled:
        raised = True
    assert raised
    assert _worktree_dirs(tmp_path) == []
    reset_task_managers()


def test_background_whitelist_still_hides_agent(tmp_path: Path) -> None:
    from microcode.agents.filter import build_child_registry

    tools = create_default_tool_registry()
    _discover_agent(tools, str(tmp_path))
    child = build_child_registry(
        tools,
        definition=get_loader(tmp_path).get("general"),
        background=True,
        agent_type="general",
    )
    assert "Agent" not in child._tools
    assert "TaskList" not in child._tools
    assert "git" in child._tools
    from microcode.tools.git import ACTIONS

    assert "worktree" not in ACTIONS


def _age_worktree(path: Path, hours: float = 25) -> None:
    stamp = time.time() - hours * 3600
    os.utime(path, (stamp, stamp))


def test_stale_cleanup_filters(tmp_path: Path) -> None:
    import time as time_mod

    from microcode.worktree.cleanup import cleanup_stale_worktrees

    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    stale = manager.create("agent-aaaaaaaa")
    young = manager.create("agent-bbbbbbbb")
    dirty = manager.create("agent-cccccccc")
    committed = manager.create("agent-dddddddd")
    named = manager.create("keep-manual")
    Path(dirty.path, "notes.txt").write_text("dirty\n", encoding="utf-8")
    Path(committed.path, "notes.txt").write_text("commit\n", encoding="utf-8")
    _git(Path(committed.path), "add", "notes.txt")
    _git(Path(committed.path), "commit", "-m", "child")
    reset_managers()
    _age_worktree(Path(stale.path))
    _age_worktree(Path(dirty.path))
    _age_worktree(Path(committed.path))
    _age_worktree(Path(named.path))
    cleanup_stale_worktrees(tmp_path, now=time_mod.time())
    assert not Path(stale.path).exists()
    assert Path(young.path).exists()
    assert Path(dirty.path).exists()
    assert Path(committed.path).exists()
    assert Path(named.path).exists()


def test_unpushed_check_ignores_parent_only_commits(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    remote = tmp_path / "remote.git"
    remote.mkdir()
    _git(remote, "init", "--bare")
    _git(tmp_path, "remote", "add", "origin", str(remote))
    manager = WorktreeManager(tmp_path)
    worktree = manager.create("agent-aaaaaaaa")
    assert has_unpushed_commits(worktree.path, str(tmp_path)) is False
    Path(worktree.path, "notes.txt").write_text("ahead\n", encoding="utf-8")
    _git(Path(worktree.path), "add", "notes.txt")
    _git(Path(worktree.path), "commit", "-m", "local only")
    assert has_unpushed_commits(worktree.path, str(tmp_path)) is True


def test_stale_cleanup_removes_clean_tree_when_parent_is_unpushed(tmp_path: Path) -> None:
    import time as time_mod

    from microcode.worktree.cleanup import cleanup_stale_worktrees

    _init_repo(tmp_path)
    remote = tmp_path / "remote.git"
    remote.mkdir()
    _git(remote, "init", "--bare")
    _git(tmp_path, "remote", "add", "origin", str(remote))
    manager = WorktreeManager(tmp_path)
    stale = manager.create("agent-aaaaaaaa")
    _age_worktree(Path(stale.path))
    cleanup_stale_worktrees(tmp_path, now=time_mod.time())
    assert not Path(stale.path).exists()


def test_stale_cleanup_ignores_setup_files(tmp_path: Path) -> None:
    import time as time_mod

    from microcode.worktree.cleanup import cleanup_stale_worktrees

    _init_repo(tmp_path)
    (tmp_path / ".gitignore").write_text(".env\n.venv/\n", encoding="utf-8")
    _git(tmp_path, "add", ".gitignore")
    _git(tmp_path, "commit", "-m", "unignore microcode")
    local = tmp_path / ".microcode"
    local.mkdir()
    (local / "permissions.local.yaml").write_text("rules: []\n", encoding="utf-8")
    manager = WorktreeManager(tmp_path)
    stale = manager.create("agent-aaaaaaaa")
    status = _git(Path(stale.path), "status", "--porcelain")
    assert ".microcode" in status.stdout
    _age_worktree(Path(stale.path))
    cleanup_stale_worktrees(tmp_path, now=time_mod.time())
    assert not Path(stale.path).exists()


def test_stale_cleanup_keeps_in_use_and_unpushed(tmp_path: Path) -> None:
    import time as time_mod

    from microcode.worktree.cleanup import cleanup_stale_worktrees

    _init_repo(tmp_path)
    remote = tmp_path / "remote.git"
    remote.mkdir()
    _git(remote, "init", "--bare")
    _git(tmp_path, "remote", "add", "origin", str(remote))
    _git(tmp_path, "push", "-u", "origin", "HEAD")
    from microcode.worktree.manager import get_manager

    manager = get_manager(tmp_path)
    busy = manager.create("agent-eeeeeeee")
    unpushed = manager.create("agent-ffffffff")
    Path(unpushed.path, "notes.txt").write_text("ahead\n", encoding="utf-8")
    _git(Path(unpushed.path), "add", "notes.txt")
    _git(Path(unpushed.path), "commit", "-m", "local only")
    manager.mark_in_use("agent-eeeeeeee")
    _age_worktree(Path(busy.path))
    _age_worktree(Path(unpushed.path))
    cleanup_stale_worktrees(tmp_path, now=time_mod.time())
    assert Path(busy.path).exists()
    assert Path(unpushed.path).exists()
    reset_managers()


def test_graph_and_loop_isolate_worktree_writes(tmp_path: Path, monkeypatch) -> None:
    from microcode.agent.loop import run_agent_turn
    from microcode.agents.tasks import reset_task_managers

    _init_repo(tmp_path)
    for engine in ("graph", "loop"):
        monkeypatch.setenv("MICROCODE_AGENT_ENGINE", engine)
        reset_task_managers()
        reset_managers()
        (tmp_path / "server.py").write_text("print('main')\n", encoding="utf-8")
        tools = create_default_tool_registry()
        _discover_agent(tools, str(tmp_path))
        model = _AgentWriteModel("server.py", f"print('{engine}')\n", f"{engine} wrote")
        messages = run_agent_turn(
            model=_ParentThenChild(model, engine),
            tools=tools,
            messages=[{"role": "user", "content": "edit"}],
            cwd=str(tmp_path),
            permission_mode="yes",
        )
        joined = "\n".join(str(item.get("content") or "") for item in messages)
        assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
        assert "Worktree kept at" in joined
        kept = _worktree_dirs(tmp_path)
        assert kept
        for path in kept:
            WorktreeManager(tmp_path).remove(path.name, discard_changes=True)
        reset_managers()
        reset_task_managers()


def test_stale_cleanup_keeps_team_worktree(tmp_path: Path) -> None:
    import time as time_mod

    from microcode.worktree.cleanup import cleanup_stale_worktrees

    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    team_tree = manager.create("team-crew/alice")
    stale = manager.create("agent-aaaaaaaa")
    reset_managers()
    _age_worktree(Path(team_tree.path))
    _age_worktree(Path(stale.path))
    cleanup_stale_worktrees(tmp_path, now=time_mod.time())
    assert Path(team_tree.path).is_dir()
    assert not Path(stale.path).exists()


def test_cli_startup_cleans_stale_worktree(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    manager = WorktreeManager(tmp_path)
    stale = manager.create("agent-11111111")
    reset_managers()
    _age_worktree(Path(stale.path))
    completed = subprocess.run(
        [
            str(Path(__file__).resolve().parents[1] / ".venv" / "Scripts" / "microcode.exe"),
            "--cwd",
            str(tmp_path),
            "--mock",
            "--once",
            "--yes",
            "/ls",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout
    assert not Path(stale.path).exists()


class _ParentThenChild:
    def __init__(self, child: _AgentWriteModel, engine: str) -> None:
        self.child = child
        self.engine = engine
        self.parent_calls = 0

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        if any(item.get("role") == "tool_result" and item.get("toolName") == "Agent" for item in messages):
            return AgentStep(type="assistant", content=f"{self.engine} parent")
        if any("[WORKTREE CONTEXT]" in str(item.get("content") or "") for item in messages):
            return self.child.next(messages, on_text_delta=on_text_delta)
        return AgentStep(
            type="tool_calls",
            calls=[
                {
                    "id": "1",
                    "toolName": "Agent",
                    "input": {
                        "description": "edit",
                        "prompt": "update server",
                        "subagent_type": "general",
                        "isolation": "worktree",
                    },
                }
            ],
        )
