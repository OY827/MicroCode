from pathlib import Path

from microcode.agent.loop import run_agent_turn
from microcode.agent.prompt import build_system_prompt
from microcode.agents.loader import get_loader, reset_loaders
from microcode.agents.runtime import bind_turn
from microcode.agents.tasks import get_task_manager, reset_task_managers
from microcode.app.main import SYSTEM_PROMPT
from microcode.session.permissions import PermissionStore
from microcode.tools import create_default_tool_registry
from microcode.tools.registry import ToolContext
from microcode.types import AgentStep, ChatMessage


class ScriptedModel:
    def __init__(self, steps: list[AgentStep]) -> None:
        self._steps = steps
        self.calls = 0
        self.seen: list[list[ChatMessage]] = []

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        self.seen.append(list(messages))
        step = self._steps[min(self.calls, len(self._steps) - 1)]
        self.calls += 1
        return step


def _discover(tools, cwd: str) -> None:
    tools.execute("ToolSearch", {"query": "select:Agent"}, ToolContext(cwd=cwd))


def _write_agent(root: Path, name: str, body: str, **meta: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    lines = ["---", f"name: {name}", f"description: {meta.get('description', name)}"]
    for key, value in meta.items():
        if key == "description":
            continue
        lines.append(f"{key}: {value}")
    lines.extend(["---", body, ""])
    (root / f"{name}.md").write_text("\n".join(lines), encoding="utf-8")


def test_project_definition_overrides_user_and_builtin(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    monkeypatch.setenv("MICROCODE_HOME", str(home))
    reset_loaders()
    _write_agent(home / "agents", "explore", "user explore", description="user")
    _write_agent(tmp_path / ".microcode" / "agents", "explore", "project explore", description="project")
    loaded = get_loader(tmp_path).get("explore")
    assert loaded is not None
    assert loaded.source == "project"
    assert "project explore" in loaded.system_prompt


def test_missing_frontmatter_is_skipped(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "home"))
    reset_loaders()
    agents = tmp_path / ".microcode" / "agents"
    agents.mkdir(parents=True)
    (agents / "bad.md").write_text("no frontmatter\n", encoding="utf-8")
    _write_agent(agents, "reviewer", "ok", description="review")
    names = get_loader(tmp_path).names()
    assert "reviewer" in names
    assert "bad" not in names
    assert get_loader(tmp_path).warnings


def test_include_and_hot_reload_fallback(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "home"))
    reset_loaders()
    agents = tmp_path / ".microcode" / "agents"
    agents.mkdir(parents=True)
    (agents / "snippet.md").write_text("included text", encoding="utf-8")
    _write_agent(agents, "reviewer", "Hello @include snippet.md", description="review")
    loader = get_loader(tmp_path)
    first = loader.get("reviewer")
    assert first is not None
    assert "included text" in first.system_prompt
    _write_agent(agents, "reviewer", "updated body", description="review")
    second = loader.get("reviewer")
    assert second is not None
    assert "updated body" in second.system_prompt
    (agents / "reviewer.md").write_text("broken", encoding="utf-8")
    third = loader.get("reviewer")
    assert third is not None
    assert "updated body" in third.system_prompt


def test_agent_entry_and_deferred_search(tmp_path: Path) -> None:
    reset_task_managers()
    tools = create_default_tool_registry()
    names = {tool.name for tool in tools.list()}
    assert "Agent" not in names
    assert "ToolSearch" in names
    assert "task" not in names
    assert "explore" not in names
    hidden = tools.execute(
        "Agent",
        {"description": "x", "prompt": "x", "subagent_type": "explore"},
        ToolContext(cwd=str(tmp_path), model=ScriptedModel([AgentStep(type="assistant", content="no")])),
    )
    assert not hidden.ok
    prompt = build_system_prompt(SYSTEM_PROMPT, str(tmp_path), tools=tools)
    assert "Agent" in prompt
    _discover(tools, str(tmp_path))
    visible = {tool.name for tool in tools.list()}
    assert "Agent" in visible
    found = tools.find("Agent")
    schema = getattr(found, "args_schema", None) or getattr(found, "input_schema", None) or {}
    enum = ((schema.get("properties") or {}).get("subagent_type") or {}).get("enum") or []
    assert "explore" in enum
    assert "plan" in enum
    assert "general" in enum
    search = tools.execute("ToolSearch", {"query": "select:Agent"}, ToolContext(cwd=str(tmp_path)))
    assert "explore" in search.output
    missing = tools.execute(
        "Agent",
        {"description": "x"},
        ToolContext(cwd=str(tmp_path)),
    )
    assert not missing.ok
    blocked = tools.execute(
        "Agent",
        {
            "description": "x",
            "prompt": "x",
            "subagent_type": "explore",
            "isolation": "worktree",
        },
        ToolContext(cwd=str(tmp_path), model=ScriptedModel([AgentStep(type="assistant", content="no")])),
    )
    assert not blocked.ok
    assert "git" in blocked.output.lower() or "worktree" in blocked.output.lower()
    assert not (tmp_path / ".microcode" / "worktrees").exists()


def test_defined_explore_blank_conversation(tmp_path: Path) -> None:
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "Agent",
                        "input": {
                            "description": "search",
                            "prompt": "find notes",
                            "subagent_type": "explore",
                        },
                    }
                ],
            ),
            AgentStep(type="assistant", content="found notes"),
            AgentStep(type="assistant", content="parent done"),
        ]
    )
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    messages = run_agent_turn(
        model=model,
        tools=tools,
        messages=[
            {"role": "user", "content": "old parent secret"},
            {"role": "assistant", "content": "noted"},
            {"role": "user", "content": "search"},
        ],
        cwd=str(tmp_path),
    )
    nested = model.seen[1]
    assert nested[0]["role"] == "system"
    assert not any("old parent secret" in str(item.get("content") or "") for item in nested)
    assert messages[-1]["content"] == "parent done"
    assert any(item.get("content") == "found notes" for item in messages if item.get("role") == "tool_result")


def test_explore_hides_writes_and_blocks_unsafe_command(tmp_path: Path) -> None:
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    bind_turn(tools=tools, nested=False)
    from microcode.agents.filter import build_child_registry

    child = build_child_registry(
        tools,
        definition=get_loader(tmp_path).get("explore"),
        background=False,
        agent_type="explore",
    )
    names = set(child._tools)
    assert "write_file" not in names
    assert "read_file" in names
    assert "Bash" in names
    assert "run_command" not in names
    assert "Agent" not in names
    assert "ask_user" not in names
    bind_turn(nested=True, agent_type="explore", tools=child)
    from microcode.hooks.invoke import invoke_tool

    context = ToolContext(cwd=str(tmp_path), permission_mode="yes")
    allowed = invoke_tool(child, "Bash", {"command": "echo hi"}, context)
    piped = invoke_tool(child, "Bash", {"command": "git status | cat"}, context)
    unsafe = invoke_tool(child, "Bash", {"command": 'python -c "print(1)"'}, context)
    denied = invoke_tool(child, "Bash", {"command": "rm -rf /"}, context)
    from microcode.agents.runtime import clear_turn

    clear_turn()
    assert allowed.ok
    assert not piped.ok
    assert not unsafe.ok
    assert not denied.ok


def test_fork_inherits_parent_and_cannot_recall_agent(tmp_path: Path) -> None:
    reset_task_managers()
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "Agent",
                        "input": {"description": "continue", "prompt": "finish the note"},
                    }
                ],
            ),
            AgentStep(type="assistant", content="Scope: done"),
            AgentStep(type="assistant", content="parent continued"),
        ]
    )
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    messages = run_agent_turn(
        model=model,
        tools=tools,
        messages=[{"role": "user", "content": "parent history"}, {"role": "user", "content": "go"}],
        cwd=str(tmp_path),
    )
    tool_results = [item for item in messages if item.get("role") == "tool_result"]
    assert "Background task started" in str(tool_results[-1]["content"])
    get_task_manager(str(tmp_path)).wait_for_background(timeout=2)
    nested = next(seen for seen in model.seen if any("<fork_boilerplate>" in str(item.get("content") or "") for item in seen))
    assert any("parent history" in str(item.get("content") or "") for item in nested)


def test_background_notification_and_task_list(tmp_path: Path) -> None:
    reset_task_managers()
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "1",
                        "toolName": "Agent",
                        "input": {
                            "description": "bg",
                            "prompt": "work",
                            "subagent_type": "general",
                            "run_in_background": True,
                        },
                    }
                ],
            ),
            AgentStep(type="assistant", content="bg summary"),
            AgentStep(type="assistant", content="parent done"),
            AgentStep(type="assistant", content="after notify"),
        ]
    )
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    messages = run_agent_turn(
        model=model,
        tools=tools,
        messages=[{"role": "user", "content": "go"}],
        cwd=str(tmp_path),
        max_steps=4,
    )
    get_task_manager(str(tmp_path)).wait_for_background(timeout=2)
    listed = tools.execute("TaskList", {}, ToolContext(cwd=str(tmp_path)))
    assert listed.ok
    assert get_task_manager(str(tmp_path)).list()
    follow = run_agent_turn(
        model=ScriptedModel([AgentStep(type="assistant", content="saw notice")]),
        tools=tools,
        messages=messages,
        cwd=str(tmp_path),
    )
    assert any("<task-notification>" in str(item.get("content") or "") for item in follow)


def test_verification_switch(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("MICROCODE_ENABLE_VERIFICATION_AGENT", raising=False)
    reset_loaders()
    assert "verification" not in get_loader(tmp_path).names()
    monkeypatch.setenv("MICROCODE_ENABLE_VERIFICATION_AGENT", "1")
    reset_loaders()
    assert "verification" in get_loader(tmp_path).names()
    loaded = get_loader(tmp_path).get("verification")
    assert loaded is not None
    assert loaded.background is True
    assert "VERDICT:" in loaded.system_prompt


def test_builtin_limits(tmp_path: Path) -> None:
    reset_loaders()
    explore = get_loader(tmp_path).get("explore")
    plan = get_loader(tmp_path).get("plan")
    general = get_loader(tmp_path).get("general")
    assert explore is not None and explore.max_turns == 30 and explore.model == "haiku"
    assert plan is not None and plan.max_turns == 15
    assert "3 to 5" in plan.system_prompt
    assert general is not None and general.model == "inherit"
    alias = get_loader(tmp_path).get("general-purpose")
    assert alias is not None and alias.agent_type == "general"


def test_dontask_and_default_max_turns(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "home"))
    reset_loaders()
    agents = tmp_path / ".microcode" / "agents"
    _write_agent(agents, "quiet", "body", description="q", permissionMode="dontAsk")
    loaded = get_loader(tmp_path).get("quiet")
    assert loaded is not None
    assert loaded.permission_mode == "bypassPermissions"
    assert loaded.max_turns == 200


def test_parent_session_approval_does_not_carry(tmp_path: Path) -> None:
    store = PermissionStore(tmp_path)
    asked: list[str] = []
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "g1",
                        "toolName": "write_file",
                        "input": {"path": "notes.txt", "content": "hello\n"},
                    }
                ],
            ),
            AgentStep(type="assistant", content="wrote"),
        ]
    )
    result = tools.execute(
        "Agent",
        {"description": "write", "prompt": "write notes", "subagent_type": "general"},
        ToolContext(
            cwd=str(tmp_path),
            model=model,
            permissions=store,
            permission_mode="ask",
            on_approve=lambda summary: asked.append(summary) or True,
        ),
    )
    assert result.ok
    assert asked


def test_defined_agent_matches_on_graph_and_loop(tmp_path: Path, monkeypatch) -> None:
    from microcode.agents.tasks import reset_task_managers

    for engine in ("graph", "loop"):
        monkeypatch.setenv("MICROCODE_AGENT_ENGINE", engine)
        reset_task_managers()
        model = ScriptedModel(
            [
                AgentStep(
                    type="tool_calls",
                    calls=[
                        {
                            "id": "1",
                            "toolName": "Agent",
                            "input": {
                                "description": "search",
                                "prompt": "find notes",
                                "subagent_type": "explore",
                            },
                        }
                    ],
                ),
                AgentStep(type="assistant", content="found notes"),
                AgentStep(type="assistant", content=f"{engine} parent"),
            ]
        )
        tools = create_default_tool_registry()
        _discover(tools, str(tmp_path))
        messages = run_agent_turn(
            model=model,
            tools=tools,
            messages=[{"role": "user", "content": "search"}],
            cwd=str(tmp_path),
        )
        assert messages[-1]["content"] == f"{engine} parent"
        assert any(item.get("content") == "found notes" for item in messages if item.get("role") == "tool_result")
        assert not any(item.get("toolName") == "list_files" for item in messages)


def test_cancel_stops_foreground_and_background_switch_keeps_running(tmp_path: Path) -> None:
    import threading
    import time

    from microcode.agent.cancel import TurnCancel, TurnCancelled
    from microcode.agents.tasks import get_task_manager, reset_task_managers

    class SlowModel:
        def next(self, messages, on_text_delta=None):
            time.sleep(0.4)
            return AgentStep(type="assistant", content="slow summary")

    reset_task_managers()
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    cancel = TurnCancel()

    def stop_soon() -> None:
        time.sleep(0.05)
        cancel.cancel()

    threading.Thread(target=stop_soon, daemon=True).start()
    try:
        tools.execute(
            "Agent",
            {"description": "slow", "prompt": "wait", "subagent_type": "explore"},
            ToolContext(cwd=str(tmp_path), model=SlowModel(), cancel=cancel),
        )
        raised = False
    except TurnCancelled:
        raised = True
    assert raised

    reset_task_managers()
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    manager = get_task_manager(str(tmp_path))

    def switch_soon() -> None:
        time.sleep(0.05)
        manager.request_background()

    threading.Thread(target=switch_soon, daemon=True).start()
    moved = tools.execute(
        "Agent",
        {"description": "slow", "prompt": "wait", "subagent_type": "explore"},
        ToolContext(cwd=str(tmp_path), model=SlowModel()),
    )
    assert moved.ok
    assert "background" in moved.output.lower()
    manager.wait_for_background(timeout=2)
    listed = manager.list()
    assert listed
    assert listed[0].background is True
    assert listed[0].status == "completed"


def test_include_escape_invalid_mode_and_team_name_are_rejected(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "home"))
    reset_loaders()
    agents = tmp_path / ".microcode" / "agents"
    agents.mkdir(parents=True)
    outside = tmp_path / "secret.md"
    outside.write_text("secret", encoding="utf-8")
    _write_agent(agents, "escape", "See @include ../../secret.md", description="escape")
    _write_agent(agents, "badmode", "body", description="bad", permissionMode="root")
    names = get_loader(tmp_path).names()
    assert "escape" not in names
    assert "badmode" not in names
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    blocked = tools.execute(
        "Agent",
        {"description": "x", "prompt": "x", "team_name": "crew"},
        ToolContext(cwd=str(tmp_path), model=ScriptedModel([AgentStep(type="assistant", content="no")])),
    )
    assert not blocked.ok
    assert "TeamCreate" in blocked.output


def test_child_filters_model_alias_and_explore_git_approval(tmp_path: Path, monkeypatch) -> None:
    from microcode.agents.executor import _select_model
    from microcode.agents.filter import build_child_registry

    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    child = build_child_registry(
        tools,
        definition=get_loader(tmp_path).get("explore"),
        background=False,
        agent_type="explore",
    )
    names = set(child._tools)
    assert "Agent" not in names
    assert "ask_user" not in names
    assert "TaskList" not in names
    assert "git" in names
    parent = ScriptedModel([AgentStep(type="assistant", content="parent")])
    monkeypatch.delenv("MICROCODE_MODEL_HAIKU", raising=False)
    assert _select_model(ToolContext(cwd=str(tmp_path), model=parent), "haiku", child) is parent
    import subprocess
    import yaml

    from microcode.session.permissions import PermissionStore

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True, text=True)
    (tmp_path / ".microcode").mkdir(exist_ok=True)
    (tmp_path / ".microcode" / "permissions.local.yaml").write_text(
        yaml.safe_dump({"rules": ["deny: run_command(git status)"]}, sort_keys=False),
        encoding="utf-8",
    )
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[{"id": "g", "toolName": "Bash", "input": {"command": "git status"}}],
            ),
            AgentStep(type="assistant", content="status done"),
        ]
    )
    result = tools.execute(
        "Agent",
        {"description": "git", "prompt": "status", "subagent_type": "explore"},
        ToolContext(
            cwd=str(tmp_path),
            model=model,
            permissions=PermissionStore.load(tmp_path),
            permission_mode="ask",
            on_approve=lambda _summary: True,
        ),
    )
    assert result.ok
    assert "status done" in result.output


def test_bypass_cannot_skip_deny_and_definition_background(tmp_path: Path, monkeypatch) -> None:
    import yaml

    from microcode.session.permissions import PermissionStore

    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "home"))
    reset_loaders()
    _write_agent(
        tmp_path / ".microcode" / "agents",
        "quiet",
        "write if asked",
        description="quiet",
        permissionMode="bypassPermissions",
        background="true",
    )
    loaded = get_loader(tmp_path).get("quiet")
    assert loaded is not None
    assert loaded.background is True
    (tmp_path / ".microcode").mkdir(exist_ok=True)
    (tmp_path / ".microcode" / "permissions.yaml").write_text(
        yaml.safe_dump({"rules": ["deny: write_file(notes.txt)"]}, sort_keys=False),
        encoding="utf-8",
    )
    tools = create_default_tool_registry()
    _discover(tools, str(tmp_path))
    model = ScriptedModel(
        [
            AgentStep(
                type="tool_calls",
                calls=[
                    {
                        "id": "w",
                        "toolName": "write_file",
                        "input": {"path": "notes.txt", "content": "nope\n"},
                    }
                ],
            ),
            AgentStep(type="assistant", content="blocked"),
        ]
    )
    result = tools.execute(
        "Agent",
        {"description": "write", "prompt": "write", "subagent_type": "quiet"},
        ToolContext(
            cwd=str(tmp_path),
            model=model,
            permissions=PermissionStore.load(tmp_path),
            permission_mode="yes",
        ),
    )
    assert result.ok
    assert "Background task started" in result.output
    get_task_manager(str(tmp_path)).wait_for_background(timeout=2)
    assert not (tmp_path / "notes.txt").exists()
    names = {tool.name for tool in tools.list()}
    assert {"TaskCreate", "TaskUpdate", "TaskList", "TaskGet"} <= names


def test_custom_agent_tool_lists_do_not_map_run_command(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "home"))
    reset_loaders()
    agents = tmp_path / ".microcode" / "agents"
    _write_agent(agents, "legacy-allow", "use commands", description="legacy allow", tools="run_command")
    _write_agent(agents, "bash-allow", "use commands", description="bash allow", tools="Bash")
    _write_agent(
        agents,
        "legacy-deny",
        "use commands",
        description="legacy deny",
        disallowedTools="run_command",
    )
    from microcode.agents.filter import build_child_registry

    parent = create_default_tool_registry()
    loader = get_loader(tmp_path)
    legacy_allow = build_child_registry(
        parent, definition=loader.get("legacy-allow"), background=False, agent_type="legacy-allow"
    )
    bash_allow = build_child_registry(
        parent, definition=loader.get("bash-allow"), background=False, agent_type="bash-allow"
    )
    legacy_deny = build_child_registry(
        parent, definition=loader.get("legacy-deny"), background=False, agent_type="legacy-deny"
    )
    assert "Bash" not in legacy_allow._tools
    assert "Bash" in bash_allow._tools
    assert "Bash" in legacy_deny._tools
