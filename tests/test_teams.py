from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path

import pytest

import microcode.tools  # noqa: F401
from microcode.agents.filter import build_child_registry, build_skill_hook_registry, build_teammate_registry
from microcode.agents.loader import get_loader
from microcode.agents.runtime import bind_turn, clear_turn
from microcode.agents.tasks import inject_pending_notifications, reset_task_managers
from microcode.hooks.invoke import invoke_tool
from microcode.session.checkpoint import WriteCheckpoint
from microcode.teams.mailbox import append_message, peek_messages
from microcode.teams.manager import get_team_manager, reset_team_managers
from microcode.teams.models import TeammateInfo, team_dir
from microcode.teams.spawn import detect_backend, handle_alive, stop_handle
from microcode.teams.transcript import read_transcript
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext
from microcode.types import AgentStep, ChatMessage
from microcode.worktree.cleanup import cleanup_stale_worktrees
from microcode.worktree.manager import get_manager, reset_managers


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


def _context(cwd: Path, **kwargs) -> ToolContext:
    payload = {"cwd": str(cwd), "control_cwd": str(cwd), "permission_mode": "yes"}
    payload.update(kwargs)
    return ToolContext(**payload)


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0
        self.seen: list[list[ChatMessage]] = []
        self._lock = threading.Lock()

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        with self._lock:
            self.seen.append(list(messages))
            step = self._steps[min(self.calls, len(self._steps) - 1)]
            self.calls += 1
            return step


class RoleModel:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.calls: dict[str, int] = {}

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        blob = "\n".join(str(item.get("content") or "") for item in messages)
        if "role-alice" in blob:
            role = "alice"
        elif "role-bob" in blob:
            role = "bob"
        else:
            role = "other"
        with self._lock:
            count = self.calls.get(role, 0)
            self.calls[role] = count + 1
        if role == "alice" and count == 0:
            return AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "a1",
                        "toolName": "write_file",
                        "input": {"path": "alice.txt", "content": "from-alice\n"},
                    },
                    {
                        "id": "a2",
                        "toolName": "SendMessage",
                        "input": {
                            "to": "bob",
                            "message": "alice finished api",
                            "summary": "api ready",
                        },
                    },
                ],
            )
        if role == "bob" and count == 0:
            return AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "b1",
                        "toolName": "write_file",
                        "input": {"path": "bob.txt", "content": "from-bob\n"},
                    }
                ],
            )
        return AgentStep(type="assistant", content=f"{role} done")


def _discover_agent(tools, cwd: Path) -> None:
    tools.execute("ToolSearch", {"query": "select:Agent"}, _context(cwd))


def _wait_idle(tmp_path: Path, name: str, timeout: float = 8.0):
    return get_team_manager(tmp_path).wait_until_idle(name, timeout=timeout)


def _wait_transcript(tmp_path: Path, agent_id: str, needle: str, timeout: float = 8.0) -> str:
    deadline = time.time() + timeout
    text = ""
    while time.time() < deadline:
        transcript = read_transcript(team_dir(tmp_path, "crew"), agent_id)
        text = "\n".join(str(item.get("content") or "") for item in transcript)
        if needle in text:
            return text
        time.sleep(0.1)
    raise AssertionError(f"transcript missing {needle!r}: {text}")


def _spawn(tools, tmp_path: Path, model, **fields):
    context_fields = {}
    for key in ("permission_mode", "on_approve", "checkpoint"):
        if key in fields:
            context_fields[key] = fields.pop(key)
    payload = {
        "description": fields.pop("description", "work"),
        "prompt": fields.pop("prompt", "do the work"),
        "name": fields.pop("name"),
    }
    payload.update(fields)
    bind_turn(tools=tools, messages=[{"role": "user", "content": "lead history"}])
    result = tools.execute("Agent", payload, _context(tmp_path, model=model, **context_fields))
    clear_turn()
    return result


@pytest.fixture(autouse=True)
def _reset_team_state() -> None:
    reset_team_managers()
    reset_managers()
    reset_task_managers()
    clear_turn()
    yield
    reset_team_managers()
    reset_managers()
    reset_task_managers()
    clear_turn()


def test_team_create_writes_directory_and_rejects_second_create(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    payload = json.loads(created.output)
    assert payload["team_name"] == "crew"
    team_root = tmp_path / ".microcode" / "teams" / "crew"
    assert (team_root / "config.json").is_file()
    assert (team_root / "tasks.json").is_file()
    assert (team_root / "mailbox").is_dir()
    assert (team_root / "transcripts").is_dir()
    second = tools.execute("TeamCreate", {"team_name": "other"}, context)
    assert not second.ok
    assert "active team" in second.output.lower()


def test_leftover_team_dir_gets_numeric_suffix_and_is_not_restored(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    first = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert first.ok, first.output
    leftover = tmp_path / ".microcode" / "teams" / "crew"
    assert leftover.is_dir()
    reset_team_managers()
    manager = get_team_manager(tmp_path)
    assert not manager.has_active_team()
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    payload = json.loads(created.output)
    assert payload["team_name"] == "crew2"
    assert leftover.is_dir()
    assert (tmp_path / ".microcode" / "teams" / "crew2" / "config.json").is_file()
    assert get_team_manager(tmp_path).active is not None
    assert get_team_manager(tmp_path).active.name == "crew2"


def test_team_delete_cleans_leftover_team_and_its_worktrees(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / ".gitignore").write_text(".env\n.venv/\n", encoding="utf-8")
    _git(tmp_path, "add", ".gitignore")
    _git(tmp_path, "commit", "-m", "stop ignoring microcode")
    local = tmp_path / ".microcode"
    local.mkdir()
    (local / "permissions.local.yaml").write_text("rules: []\n", encoding="utf-8")
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    clean_tree = get_manager(tmp_path).create("team-crew/alice")
    dirty_tree = get_manager(tmp_path).create("team-crew/bob")
    Path(dirty_tree.path, "server.py").write_text("print('bob')\n", encoding="utf-8")
    get_team_manager(tmp_path).register_teammate(
        TeammateInfo(
            name="alice",
            agent_id="a1",
            is_active=False,
            worktree_path=clean_tree.path,
            worktree_name=clean_tree.name,
        )
    )
    get_team_manager(tmp_path).register_teammate(
        TeammateInfo(
            name="bob",
            agent_id="b1",
            is_active=False,
            worktree_path=dirty_tree.path,
            worktree_name=dirty_tree.name,
        )
    )
    reset_team_managers()
    reset_managers()
    blocked = tools.execute("TeamDelete", {"team_name": "crew"}, context)
    assert not blocked.ok
    assert dirty_tree.path in blocked.output
    assert Path(clean_tree.path).is_dir()
    assert Path(dirty_tree.path).is_dir()
    discarded = tools.execute("TeamDelete", {"team_name": "crew", "discard": True}, context)
    assert discarded.ok, discarded.output
    assert not Path(clean_tree.path).exists()
    assert not Path(dirty_tree.path).exists()
    assert not team_dir(tmp_path, "crew").exists()


def test_team_delete_leftover_with_setup_only_worktree_needs_no_discard(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / ".gitignore").write_text(".env\n.venv/\n", encoding="utf-8")
    _git(tmp_path, "add", ".gitignore")
    _git(tmp_path, "commit", "-m", "stop ignoring microcode")
    local = tmp_path / ".microcode"
    local.mkdir()
    (local / "permissions.local.yaml").write_text("rules: []\n", encoding="utf-8")
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    worktree = get_manager(tmp_path).create("team-crew/alice")
    assert (Path(worktree.path) / ".microcode" / "permissions.local.yaml").is_file()
    reset_team_managers()
    reset_managers()
    deleted = tools.execute("TeamDelete", {"team_name": "crew"}, context)
    assert deleted.ok, deleted.output
    assert not Path(worktree.path).exists()
    assert not team_dir(tmp_path, "crew").exists()


def test_team_delete_can_remove_leftover_while_another_team_is_active(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    first = tools.execute("TeamCreate", {"team_name": "old"}, context)
    assert first.ok, first.output
    reset_team_managers()
    second = tools.execute("TeamCreate", {"team_name": "current"}, context)
    assert second.ok, second.output
    deleted = tools.execute("TeamDelete", {"team_name": "old"}, context)
    assert deleted.ok, deleted.output
    assert not team_dir(tmp_path, "old").exists()
    assert team_dir(tmp_path, "current").is_dir()
    assert get_team_manager(tmp_path).active is not None


def test_team_delete_requires_active_idle_matching_team(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    missing = tools.execute("TeamDelete", {}, context)
    assert not missing.ok
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    mismatch = tools.execute("TeamDelete", {"team_name": "other"}, context)
    assert not mismatch.ok
    manager = get_team_manager(tmp_path)
    manager.register_teammate(
        TeammateInfo(name="alice", agent_id="a1", is_active=True)
    )
    busy = tools.execute("TeamDelete", {}, context)
    assert not busy.ok
    assert "active" in busy.output.lower()
    manager.active.members[0].is_active = False
    deleted = tools.execute("TeamDelete", {}, context)
    assert deleted.ok, deleted.output
    assert not (tmp_path / ".microcode" / "teams" / "crew").exists()


def test_team_delete_keeps_dirty_worktree_unless_discard(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    worktree = get_manager(tmp_path).create("team-crew/alice")
    Path(worktree.path, "server.py").write_text("print('alice')\n", encoding="utf-8")
    get_team_manager(tmp_path).register_teammate(
        TeammateInfo(
            name="alice",
            agent_id="a1",
            is_active=False,
            worktree_path=worktree.path,
            worktree_name=worktree.name,
        )
    )
    blocked = tools.execute("TeamDelete", {}, context)
    assert not blocked.ok
    assert worktree.path in blocked.output
    assert Path(worktree.path).is_dir()
    assert (tmp_path / ".microcode" / "teams" / "crew").is_dir()
    discarded = tools.execute("TeamDelete", {"discard": True}, context)
    assert discarded.ok, discarded.output
    assert not Path(worktree.path).exists()
    assert not (tmp_path / ".microcode" / "teams" / "crew").exists()


def test_team_create_works_outside_git_and_rejects_unsafe_names(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    reset_team_managers()
    unsafe = tools.execute("TeamCreate", {"team_name": "../escape"}, context)
    assert not unsafe.ok
    assert not (tmp_path.parent / "escape").exists()
    illegal = tools.execute("TeamCreate", {"team_name": "bad name"}, context)
    assert not illegal.ok
    gitignore = Path(__file__).resolve().parents[1] / ".gitignore"
    assert ".microcode/*" in gitignore.read_text(encoding="utf-8")


def test_team_lifecycle_tools_are_always_visible(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    names = {tool.name for tool in tools.list()}
    assert "TeamCreate" in names
    assert "TeamDelete" in names
    assert "SendMessage" not in names
    catalog = tools.mcp_catalog
    assert catalog is not None
    assert not catalog.is_hidden("TeamCreate")
    assert not catalog.is_hidden("TeamDelete")
    undiscovered = catalog.undiscovered_names() if hasattr(catalog, "undiscovered_names") else []
    assert "TeamCreate" not in undiscovered
    assert "TeamDelete" not in undiscovered


def test_shared_tasks_replace_background_tasks_only_while_team_is_active(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    background = tools.execute("TaskCreate", {"name": "bg-job"}, context)
    assert background.ok, background.output
    background_payload = json.loads(background.output)
    assert background_payload["name"] == "bg-job"
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    shared = tools.execute("TaskCreate", {"title": "api", "owner": ""}, context)
    assert shared.ok, shared.output
    shared_payload = json.loads(shared.output)
    assert shared_payload["title"] == "api"
    assert "background" not in shared_payload
    updated = tools.execute(
        "TaskUpdate",
        {"id": shared_payload["id"], "addBlockedBy": ["dep-1"], "status": "blocked"},
        context,
    )
    assert updated.ok, updated.output
    listed = tools.execute("TaskList", {}, context)
    assert listed.ok, listed.output
    items = json.loads(listed.output)
    assert any(item.get("id") == shared_payload["id"] and "dep-1" in item.get("blocked_by", []) for item in items)
    assert all(item.get("name") != "bg-job" for item in items)
    tasks_file = tmp_path / ".microcode" / "teams" / "crew" / "tasks.json"
    assert "dep-1" in tasks_file.read_text(encoding="utf-8")
    deleted = tools.execute("TeamDelete", {}, context)
    assert deleted.ok, deleted.output
    restored = tools.execute("TaskList", {}, context)
    restored_items = json.loads(restored.output)
    assert any(item.get("name") == "bg-job" for item in restored_items)


def test_send_message_visibility_and_validation(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    assert "SendMessage" not in {tool.name for tool in tools.list()}
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    assert "SendMessage" in {tool.name for tool in tools.list()}
    missing_summary = tools.execute(
        "SendMessage",
        {"to": "lead", "message": "hello"},
        context,
    )
    assert not missing_summary.ok
    unknown = tools.execute(
        "SendMessage",
        {"to": "nobody", "message": "hello", "summary": "hi"},
        context,
    )
    assert not unknown.ok
    manager = get_team_manager(tmp_path)
    manager.register_teammate(TeammateInfo(name="alice", agent_id="a1", is_active=False))
    bind_turn(teammate_id="a1", teammate_name="alice")
    denied = tools.execute(
        "SendMessage",
        {
            "to": "alice",
            "message": {"type": "plan_approval_response", "approved": True},
            "message_type": "plan_approval_response",
        },
        context,
    )
    assert not denied.ok
    shutdown = tools.execute(
        "SendMessage",
        {
            "to": "alice",
            "message": {"type": "shutdown_response"},
            "message_type": "shutdown_response",
        },
        context,
    )
    assert not shutdown.ok
    clear_turn()
    deleted = tools.execute("TeamDelete", {}, context)
    assert deleted.ok, deleted.output
    assert "SendMessage" not in {tool.name for tool in tools.list()}


def test_lead_notification_and_broadcast_stay_separate(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    manager = get_team_manager(tmp_path)
    manager.register_teammate(TeammateInfo(name="alice", agent_id="a1", is_active=False))
    manager.register_teammate(TeammateInfo(name="bob", agent_id="b1", is_active=False))
    append_message(
        team_dir(tmp_path, "crew"),
        "lead",
        {
            "from_id": "a1",
            "from_name": "alice",
            "kind": "message",
            "type": "text",
            "summary": "ready",
            "message": "api landed",
            "read": False,
        },
    )
    injected = inject_pending_notifications(str(tmp_path), [{"role": "user", "content": "continue"}])
    texts = [str(item.get("content") or "") for item in injected]
    assert any("<team-notification>" in text and "alice" in text for text in texts)
    assert all("<task-notification>" not in text or "<team-notification>" in text for text in texts)
    bind_turn(teammate_id="a1", teammate_name="alice")
    broadcast = tools.execute(
        "SendMessage",
        {"to": "*", "message": "interface changed", "summary": "api"},
        context,
    )
    assert broadcast.ok, broadcast.output
    clear_turn()
    bob_mail = peek_messages(team_dir(tmp_path, "crew"), "b1")
    assert any("interface changed" in str(item.get("message") or "") for item in bob_mail)
    lead_after = inject_pending_notifications(str(tmp_path), [{"role": "user", "content": "next"}])
    lead_text = "\n".join(str(item.get("content") or "") for item in lead_after)
    assert "interface changed" not in lead_text


def test_subagent_cannot_use_task_or_send_message(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    child = build_child_registry(tools, definition=None, background=False, agent_type="general")
    names = set(child._tools)
    assert "TaskList" not in names
    assert "SendMessage" not in names
    blocked_task = invoke_tool(child, "TaskList", {}, context)
    assert not blocked_task.ok
    blocked_send = invoke_tool(
        child,
        "SendMessage",
        {"to": "lead", "message": "hello", "summary": "hi"},
        context,
    )
    assert not blocked_send.ok


def test_team_name_without_team_asks_for_team_create(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    blocked = tools.execute(
        "Agent",
        {"description": "x", "prompt": "x", "team_name": "crew", "name": "alice"},
        _context(tmp_path, model=ScriptedModel([AgentStep(type="assistant", content="no")])),
    )
    assert not blocked.ok
    assert "TeamCreate" in blocked.output


def test_named_agent_spawns_teammate_unnamed_stays_subagent(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output
    spawned = _spawn(
        tools,
        tmp_path,
        ScriptedModel([AgentStep(type="assistant", content="alice idle")]),
        name="alice",
        prompt="role-alice",
        subagent_type="general",
    )
    assert spawned.ok, spawned.output
    payload = json.loads(spawned.output)
    assert payload["name"] == "alice"
    assert payload["backend_type"] == "in-process"
    assert detect_backend() == "in-process"
    _wait_idle(tmp_path, "alice")
    ordinary = tools.execute(
        "Agent",
        {"description": "plain", "prompt": "summarize", "subagent_type": "general"},
        _context(tmp_path, model=ScriptedModel([AgentStep(type="assistant", content="plain summary")])),
    )
    assert ordinary.ok, ordinary.output
    assert "plain summary" in ordinary.output
    assert "agent_id" not in ordinary.output


def test_non_git_spawn_fails_without_worktree_dir(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output
    blocked = _spawn(
        tools,
        tmp_path,
        ScriptedModel([AgentStep(type="assistant", content="no")]),
        name="alice",
        subagent_type="general",
    )
    assert not blocked.ok
    assert not (tmp_path / ".microcode" / "worktrees").exists()


def test_two_teammates_write_in_isolated_worktrees(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    (tmp_path / "alice.txt").write_text("main-alice\n", encoding="utf-8")
    (tmp_path / "bob.txt").write_text("main-bob\n", encoding="utf-8")
    _git(tmp_path, "add", "alice.txt", "bob.txt")
    _git(tmp_path, "commit", "-m", "files")
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output
    model = RoleModel()
    bob = _spawn(tools, tmp_path, model, name="bob", prompt="role-bob", subagent_type="general")
    assert bob.ok, bob.output
    _wait_idle(tmp_path, "bob")
    alice = _spawn(tools, tmp_path, model, name="alice", prompt="role-alice", subagent_type="general")
    assert alice.ok, alice.output
    alice_info = json.loads(alice.output)
    bob_info = json.loads(bob.output)
    _wait_idle(tmp_path, "alice")
    bob_text = _wait_transcript(tmp_path, bob_info["agent_id"], "alice finished api")
    _wait_idle(tmp_path, "bob")
    assert "alice finished api" in bob_text
    alice_tree = tmp_path / ".microcode" / "worktrees" / "team-crew+alice"
    bob_tree = tmp_path / ".microcode" / "worktrees" / "team-crew+bob"
    assert Path(alice_info["worktree_path"]).resolve() == alice_tree.resolve()
    assert (alice_tree / "alice.txt").read_text(encoding="utf-8") == "from-alice\n"
    assert (bob_tree / "bob.txt").read_text(encoding="utf-8") == "from-bob\n"
    assert (tmp_path / "alice.txt").read_text(encoding="utf-8") == "main-alice\n"
    assert (tmp_path / "bob.txt").read_text(encoding="utf-8") == "main-bob\n"
    read = invoke_tool(
        tools,
        "read_file",
        {"path": "alice.txt"},
        ToolContext(cwd=str(alice_tree), control_cwd=str(tmp_path), permission_mode="yes"),
    )
    assert read.ok, read.output
    assert "from-alice" in read.output
    escaped = invoke_tool(
        tools,
        "read_file",
        {"path": str(tmp_path / "alice.txt")},
        ToolContext(cwd=str(alice_tree), control_cwd=str(tmp_path), permission_mode="yes"),
    )
    assert not escaped.ok
    stamp = time.time() - 25 * 3600
    import os

    os.utime(alice_tree, (stamp, stamp))
    cleanup_stale_worktrees(tmp_path, now=time.time())
    assert alice_tree.is_dir()


def test_teammate_tools_duplicates_and_explore_stay_bounded(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output
    spawned = _spawn(
        tools,
        tmp_path,
        ScriptedModel([AgentStep(type="assistant", content="explore done")]),
        name="scout",
        prompt="look around",
        subagent_type="explore",
    )
    assert spawned.ok, spawned.output
    _wait_idle(tmp_path, "scout")
    member = get_team_manager(tmp_path).find_member("scout")
    assert member is not None
    registry = build_teammate_registry(
        tools,
        definition=get_loader(tmp_path).get("explore"),
        agent_type="explore",
        cwd=str(tmp_path),
    )
    names = set(registry._tools)
    assert "SendMessage" in names
    assert "TaskList" in names
    assert "Agent" not in names
    assert "TeamCreate" not in names
    assert "write_file" not in names
    bind_turn(tools=registry, nested=True, teammate_id=member.agent_id, teammate_name="scout", agent_type="explore")
    blocked_agent = invoke_tool(
        registry,
        "Agent",
        {"description": "x", "prompt": "x"},
        _context(tmp_path),
    )
    blocked_team = invoke_tool(registry, "TeamCreate", {"team_name": "other"}, _context(tmp_path))
    clear_turn()
    assert not blocked_agent.ok
    assert not blocked_team.ok
    duplicate = _spawn(
        tools,
        tmp_path,
        ScriptedModel([AgentStep(type="assistant", content="again")]),
        name="scout",
        subagent_type="general",
    )
    assert not duplicate.ok
    mismatch = _spawn(
        tools,
        tmp_path,
        ScriptedModel([AgentStep(type="assistant", content="no")]),
        name="other",
        team_name="not-crew",
        subagent_type="general",
    )
    assert not mismatch.ok


def test_idle_resume_and_transcript_restore(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output
    model = ScriptedModel(
        [
            AgentStep(type="assistant", content="first pass"),
            AgentStep(type="assistant", content="resumed with original context"),
            AgentStep(type="assistant", content="restored from transcript"),
        ]
    )
    spawned = _spawn(tools, tmp_path, model, name="alice", prompt="start work", subagent_type="general")
    assert spawned.ok, spawned.output
    info = json.loads(spawned.output)
    _wait_idle(tmp_path, "alice")
    first = read_transcript(team_dir(tmp_path, "crew"), info["agent_id"])
    assert any("first pass" in str(item.get("content") or "") for item in first)
    bind_turn(tools=tools)
    resumed = tools.execute(
        "SendMessage",
        {"to": "alice", "message": "please continue", "summary": "continue"},
        _context(tmp_path),
    )
    clear_turn()
    assert resumed.ok, resumed.output
    text = _wait_transcript(tmp_path, info["agent_id"], "please continue")
    _wait_idle(tmp_path, "alice")
    assert "resumed with original context" in text or "resumed with original context" in _wait_transcript(
        tmp_path, info["agent_id"], "resumed with original context"
    )
    stop_handle(info["agent_id"])
    assert not handle_alive(info["agent_id"])
    bind_turn(tools=tools)
    restored = tools.execute(
        "SendMessage",
        {"to": info["agent_id"], "message": "restore and continue", "summary": "restore"},
        _context(tmp_path),
    )
    clear_turn()
    assert restored.ok, restored.output
    restored_text = _wait_transcript(tmp_path, info["agent_id"], "restore and continue")
    _wait_idle(tmp_path, "alice")
    assert "first pass" in restored_text
    stop_handle(info["agent_id"])
    transcript = team_dir(tmp_path, "crew") / "transcripts" / f"{info['agent_id']}.json"
    transcript.write_text("{bad", encoding="utf-8")
    bind_turn(tools=tools)
    failed = tools.execute(
        "SendMessage",
        {"to": "alice", "message": "again", "summary": "again"},
        _context(tmp_path),
    )
    clear_turn()
    assert not failed.ok
    assert "transcript" in failed.output.lower()


def test_plan_mode_required_blocks_until_lead_approves(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    target_name = "notes.txt"
    (tmp_path / target_name).write_text("before\n", encoding="utf-8")
    _git(tmp_path, "add", target_name)
    _git(tmp_path, "commit", "-m", "notes")
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output
    asked: list[str] = []
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "1", "toolName": "write_file", "input": {"path": target_name, "content": "blocked\n"}}],
            ),
            AgentStep(type="assistant", content="waiting for plan approval"),
            AgentStep(
                type="tool_calls",
                calls=[{"id": "2", "toolName": "write_file", "input": {"path": target_name, "content": "approved\n"}}],
            ),
            AgentStep(type="assistant", content="wrote after approval"),
        ]
    )
    spawned = _spawn(
        tools,
        tmp_path,
        model,
        name="alice",
        prompt="update notes",
        subagent_type="general",
        plan_mode_required=True,
        permission_mode="ask",
        on_approve=lambda summary: asked.append(str(summary)) or True,
    )
    assert spawned.ok, spawned.output
    info = json.loads(spawned.output)
    _wait_idle(tmp_path, "alice")
    worktree_file = Path(info["worktree_path"]) / target_name
    assert worktree_file.read_text(encoding="utf-8") == "before\n"
    assert asked == []
    bind_turn(tools=tools)
    approved = tools.execute(
        "SendMessage",
        {
            "to": "alice",
            "message": {"type": "plan_approval_response", "approved": True},
            "message_type": "plan_approval_response",
        },
        _context(tmp_path),
    )
    clear_turn()
    assert approved.ok, approved.output
    deadline = time.time() + 8
    while time.time() < deadline and worktree_file.read_text(encoding="utf-8") != "approved\n":
        time.sleep(0.1)
    _wait_idle(tmp_path, "alice")
    assert worktree_file.read_text(encoding="utf-8") == "approved\n"
    assert asked
    assert (tmp_path / target_name).read_text(encoding="utf-8") == "before\n"


def test_parent_undo_does_not_restore_teammate_files(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output
    checkpoint = WriteCheckpoint()
    spawned = _spawn(
        tools,
        tmp_path,
        ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "write_file",
                            "input": {"path": "server.py", "content": "print('alice')\n"},
                        }
                    ],
                ),
                AgentStep(type="assistant", content="wrote"),
            ]
        ),
        name="alice",
        prompt="edit server",
        subagent_type="general",
    )
    assert spawned.ok, spawned.output
    info = json.loads(spawned.output)
    _wait_idle(tmp_path, "alice")
    assert Path(info["worktree_path"], "server.py").read_text(encoding="utf-8") == "print('alice')\n"
    assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
    assert not checkpoint


def test_coordinator_mode_filters_lead_writes_only_when_enabled(tmp_path: Path, monkeypatch) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    monkeypatch.delenv("MICROCODE_COORDINATOR_MODE", raising=False)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    names = {tool.name for tool in tools.list()}
    assert "write_file" in names
    deleted = tools.execute("TeamDelete", {}, context)
    assert deleted.ok, deleted.output

    monkeypatch.setenv("MICROCODE_COORDINATOR_MODE", "1")
    created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert created.ok, created.output
    names = {tool.name for tool in tools.list()}
    assert "write_file" not in names
    assert "read_file" in names
    assert "Bash" in names
    assert tools.find("write_file") is None
    injected = inject_pending_notifications(str(tmp_path), [{"role": "user", "content": "plan"}])
    text = "\n".join(str(item.get("content") or "") for item in injected)
    assert "Research" in text and "Synthesis" in text
    assert "Implementation" in text and "Verification" in text
    monkeypatch.delenv("MICROCODE_COORDINATOR_MODE", raising=False)
    names_after_env = {tool.name for tool in tools.list()}
    assert "write_file" not in names_after_env
    deleted = tools.execute("TeamDelete", {}, context)
    assert deleted.ok, deleted.output
    restored = {tool.name for tool in tools.list()}
    assert "write_file" in restored


def test_plan_only_and_read_block_team_create_and_writable_spawn(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    plan_blocked = invoke_tool(
        tools,
        "TeamCreate",
        {"team_name": "crew"},
        _context(tmp_path),
        plan_only=True,
    )
    assert not plan_blocked.ok
    read_blocked = invoke_tool(
        tools,
        "TeamCreate",
        {"team_name": "crew"},
        _context(tmp_path, permission_mode="read"),
    )
    assert not read_blocked.ok
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output
    bind_turn(tools=tools, plan_only=True)
    plan_spawn = invoke_tool(
        tools,
        "Agent",
        {
            "description": "edit",
            "prompt": "edit",
            "name": "alice",
            "subagent_type": "general",
        },
        _context(tmp_path, model=ScriptedModel([AgentStep(type="assistant", content="no")])),
        plan_only=True,
    )
    clear_turn()
    assert not plan_spawn.ok
    read_spawn = invoke_tool(
        tools,
        "Agent",
        {
            "description": "edit",
            "prompt": "edit",
            "name": "bob",
            "subagent_type": "general",
        },
        _context(
            tmp_path,
            permission_mode="read",
            model=ScriptedModel([AgentStep(type="assistant", content="no")]),
        ),
    )
    assert not read_spawn.ok
    assert get_team_manager(tmp_path).find_member("alice") is None
    assert get_team_manager(tmp_path).find_member("bob") is None


def test_graph_and_loop_spawn_keep_main_repo_untouched(tmp_path: Path, monkeypatch) -> None:
    from microcode.agent.loop import run_agent_turn

    _init_repo(tmp_path)
    for engine in ("graph", "loop"):
        monkeypatch.setenv("MICROCODE_AGENT_ENGINE", engine)
        reset_team_managers()
        reset_managers()
        tools = create_default_tool_registry(str(tmp_path))
        _discover_agent(tools, tmp_path)
        created = tools.execute("TeamCreate", {"team_name": f"crew{engine}"}, _context(tmp_path))
        assert created.ok, created.output
        class EngineModel:
            def __init__(self) -> None:
                self._lock = threading.Lock()
                self.lead_calls = 0
                self.mate_wrote = False

            def next(self, messages, on_text_delta=None):
                blob = "\n".join(str(item.get("content") or "") for item in messages)
                with self._lock:
                    if "[WORKTREE CONTEXT]" in blob:
                        if not self.mate_wrote:
                            self.mate_wrote = True
                            return AgentStep(
                                type="tool_calls",
                                calls=[
                                    {
                                        "id": "w",
                                        "toolName": "write_file",
                                        "input": {"path": "server.py", "content": "print('alice')\n"},
                                    }
                                ],
                            )
                        return AgentStep(type="assistant", content="alice wrote")
                    self.lead_calls += 1
                    if self.lead_calls == 1:
                        return AgentStep(
                            type="tool_calls",
                            calls=[
                                {
                                    "id": "1",
                                    "toolName": "Agent",
                                    "input": {
                                        "description": "edit",
                                        "prompt": "edit server",
                                        "name": "alice",
                                        "subagent_type": "general",
                                    },
                                }
                            ],
                        )
                    return AgentStep(type="assistant", content=f"{engine} spawned alice")

        model = EngineModel()
        messages = run_agent_turn(
            model=model,
            tools=tools,
            messages=[{"role": "user", "content": "spawn alice"}],
            cwd=str(tmp_path),
            permission_mode="yes",
        )
        joined = "\n".join(str(item.get("content") or "") for item in messages)
        assert "alice" in joined
        _wait_idle(tmp_path, "alice")
        member = get_team_manager(tmp_path).find_member("alice")
        assert member is not None
        assert Path(member.worktree_path, "server.py").read_text(encoding="utf-8") == "print('alice')\n"
        assert (tmp_path / "server.py").read_text(encoding="utf-8") == "print('main')\n"
        tools.execute("TeamDelete", {"discard": True}, _context(tmp_path))


def test_skill_hook_cannot_manage_or_message_team(tmp_path: Path) -> None:
    tools = create_default_tool_registry(str(tmp_path))
    context = _context(tmp_path)
    nested = build_skill_hook_registry(tools)
    names = set(nested._tools)
    assert "TeamCreate" not in names
    assert "TeamDelete" not in names
    assert "SendMessage" not in names
    bind_turn(tools=nested, nested=True)
    created = invoke_tool(nested, "TeamCreate", {"team_name": "fromskill"}, context)
    assert not created.ok
    assert get_team_manager(tmp_path).active is None
    clear_turn()
    lead_created = tools.execute("TeamCreate", {"team_name": "crew"}, context)
    assert lead_created.ok, lead_created.output
    nested_after = build_skill_hook_registry(tools)
    after_names = set(nested_after._tools)
    assert "SendMessage" not in after_names
    assert "TaskList" not in after_names
    bind_turn(tools=nested_after, nested=True)
    sent = invoke_tool(
        nested_after,
        "SendMessage",
        {"to": "lead", "message": "from skill", "summary": "skill"},
        context,
    )
    listed = invoke_tool(nested_after, "TaskList", {}, context)
    deleted = invoke_tool(nested_after, "TeamDelete", {}, context)
    clear_turn()
    assert not sent.ok
    assert not listed.ok
    assert not deleted.ok
    assert get_team_manager(tmp_path).active is not None
    assert get_team_manager(tmp_path).active.name == "crew"


def test_team_delete_does_not_hold_lock_while_stopping_idle_teammate(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output
    spawned = _spawn(
        tools,
        tmp_path,
        ScriptedModel([AgentStep(type="assistant", content="idle")]),
        name="alice",
        subagent_type="general",
    )
    assert spawned.ok, spawned.output
    _wait_idle(tmp_path, "alice")
    started = time.time()
    deleted = tools.execute("TeamDelete", {}, _context(tmp_path))
    elapsed = time.time() - started
    assert deleted.ok, deleted.output
    assert elapsed < 1.0
    assert not (tmp_path / ".microcode" / "teams" / "crew").exists()


def test_teammate_model_error_notifies_failure_instead_of_idle(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    tools = create_default_tool_registry(str(tmp_path))
    _discover_agent(tools, tmp_path)
    created = tools.execute("TeamCreate", {"team_name": "crew"}, _context(tmp_path))
    assert created.ok, created.output

    class BoomModel:
        def next(self, messages, on_text_delta=None):
            raise RuntimeError("teammate boom")

    spawned = _spawn(tools, tmp_path, BoomModel(), name="bob", subagent_type="general")
    assert spawned.ok, spawned.output
    _wait_idle(tmp_path, "bob")
    mail = peek_messages(team_dir(tmp_path, "crew"), "lead")
    blob = "\n".join(str(item.get("message") or "") + " " + str(item.get("kind") or "") for item in mail)
    assert "failed" in blob
    assert "teammate boom" in blob
    assert not any(item.get("kind") == "idle" and item.get("from_name") == "bob" for item in mail)
