import time
from pathlib import Path

from microcode.agent.prompt import (
    PRIORITY_COMPACT_HINT,
    PRIORITY_CUSTOM_INSTRUCTIONS,
    PRIORITY_DEFERRED_MCP,
    PRIORITY_ENVIRONMENT,
    PRIORITY_INIT,
    PRIORITY_LONG_TERM_MEMORY,
    PRIORITY_PLAN_MODE,
    PRIORITY_SKILLS,
    PromptModule,
    assemble_prompt,
    build_prompt_modules,
    build_system_prompt,
)
from microcode.workspace.instructions import (
    WARN_BINARY,
    WARN_CYCLE,
    WARN_DEPTH,
    WARN_ESCAPE,
    clear_instruction_cache,
    load_instructions,
)


def test_three_layers_order_and_cache(tmp_path: Path) -> None:
    project = tmp_path / "workspace"
    home = tmp_path / "home"
    (project / ".microcode").mkdir(parents=True)
    home.mkdir()
    (project / "MICROCODE.md").write_text("root layer\n", encoding="utf-8")
    (project / ".microcode" / "MICROCODE.md").write_text("project layer\n", encoding="utf-8")
    (home / "MICROCODE.md").write_text("user layer\n", encoding="utf-8")

    text = load_instructions(project, user_root=home, refresh=True)
    assert text.index("root layer") < text.index("project layer") < text.index("user layer")

    (project / "MICROCODE.md").write_text("root changed\n", encoding="utf-8")
    assert "root changed" not in load_instructions(project, user_root=home)
    refreshed = load_instructions(project, user_root=home, refresh=True)
    assert "root changed" in refreshed

    clear_instruction_cache(project)
    assert "root changed" in load_instructions(project, user_root=home)


def test_include_only_on_standalone_line(tmp_path: Path) -> None:
    project = tmp_path / "workspace"
    home = tmp_path / "home"
    project.mkdir()
    home.mkdir()
    (project / "shared.md").write_text("included body\n", encoding="utf-8")
    (project / "MICROCODE.md").write_text(
        "before\n"
        "  @include shared.md  \n"
        "inline @include shared.md stays\n"
        "@include shared.md extra stays\n"
        "end\n",
        encoding="utf-8",
    )
    text = load_instructions(project, user_root=home, refresh=True)
    assert "included body" in text
    assert "inline @include shared.md stays" in text
    assert "@include shared.md extra stays" in text
    assert text.count("@include shared.md") >= 2


def test_include_depth_limit_keeps_sixth_layer_unexpanded(tmp_path: Path) -> None:
    project = tmp_path / "workspace"
    home = tmp_path / "home"
    project.mkdir()
    home.mkdir()
    (project / "f1.md").write_text("@include f2.md\n", encoding="utf-8")
    (project / "f2.md").write_text("layer2\n@include f3.md\n", encoding="utf-8")
    (project / "f3.md").write_text("layer3\n@include f4.md\n", encoding="utf-8")
    (project / "f4.md").write_text("layer4\n@include f5.md\n", encoding="utf-8")
    (project / "f5.md").write_text("layer5\n@include f6.md\n", encoding="utf-8")
    (project / "f6.md").write_text("layer6\n", encoding="utf-8")
    (project / "MICROCODE.md").write_text("@include f1.md\n", encoding="utf-8")

    text = load_instructions(project, user_root=home, refresh=True)
    # Root MICROCODE.md is layer 1, so only layers 2-5 are expanded.
    assert "layer2" in text and "layer4" in text
    assert "layer5" not in text
    assert "layer6" not in text
    assert "@include f5.md" in text
    assert WARN_DEPTH in text


def test_include_cycle_expands_once_with_warning(tmp_path: Path) -> None:
    project = tmp_path / "workspace"
    home = tmp_path / "home"
    project.mkdir()
    home.mkdir()
    (project / "a.md").write_text("A\n@include b.md\n", encoding="utf-8")
    (project / "b.md").write_text("B\n@include a.md\n", encoding="utf-8")
    (project / "MICROCODE.md").write_text("@include a.md\n", encoding="utf-8")

    text = load_instructions(project, user_root=home, refresh=True)
    assert text.count("A") == 1
    assert text.count("B") == 1
    assert "@include a.md" in text
    assert WARN_CYCLE in text


def test_project_and_user_includes_cannot_escape_roots(tmp_path: Path) -> None:
    root = tmp_path / "root"
    project = root / "workspace"
    home = root / "home"
    project.mkdir(parents=True)
    home.mkdir()
    (root / "outside-project.md").write_text("OUTSIDE_PROJECT\n", encoding="utf-8")
    (root / "outside-user.md").write_text("OUTSIDE_USER\n", encoding="utf-8")
    (project / "MICROCODE.md").write_text("@include ../outside-project.md\n", encoding="utf-8")
    (home / "MICROCODE.md").write_text("@include ../outside-user.md\n", encoding="utf-8")

    text = load_instructions(project, user_root=home, refresh=True)
    assert "OUTSIDE_PROJECT" not in text
    assert "OUTSIDE_USER" not in text
    assert text.count(WARN_ESCAPE) == 2


def test_missing_empty_binary_and_invalid_includes(tmp_path: Path) -> None:
    project = tmp_path / "workspace"
    home = tmp_path / "home"
    project.mkdir()
    home.mkdir()
    (project / "empty.md").write_text("", encoding="utf-8")
    (project / "binary.md").write_bytes(b"abc\x00def")
    (project / "invalid.md").write_bytes(b"\xff\xfe\xfa")
    (project / "keep.md").write_text("keep me\n", encoding="utf-8")
    (project / "MICROCODE.md").write_text(
        "start\n"
        "@include missing.md\n"
        "@include empty.md\n"
        "@include binary.md\n"
        "@include invalid.md\n"
        "@include keep.md\n"
        "end\n",
        encoding="utf-8",
    )
    text = load_instructions(project, user_root=home, refresh=True)
    assert "start" in text and "end" in text
    assert "missing.md" not in text
    assert "empty.md" not in text
    assert "invalid.md" not in text
    assert "keep me" in text
    assert WARN_BINARY in text


def test_instruction_loading_is_fast(tmp_path: Path) -> None:
    project = tmp_path / "workspace"
    home = tmp_path / "home"
    project.mkdir()
    home.mkdir()
    for index in range(50):
        (project / f"part{index}.md").write_text(f"part {index}\n", encoding="utf-8")
    (project / "MICROCODE.md").write_text(
        "\n".join(f"@include part{index}.md" for index in range(50)), encoding="utf-8"
    )
    started = time.perf_counter()
    load_instructions(project, user_root=home, refresh=True)
    assert time.perf_counter() - started < 0.2


def test_prompt_module_slots_and_order(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    skill_dir = tmp_path / ".microcode" / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: demo\ndescription: demo skill\n---\n# Demo\n", encoding="utf-8"
    )

    class Tools:
        def undiscovered_mcp_names(self) -> list[str]:
            return ["mcp_demo_tool"]

    modules = build_prompt_modules(
        "base prompt",
        str(tmp_path),
        instructions="project instructions",
        init_text="init text",
        memory="memory index",
        tools=Tools(),
        plan_only=True,
    )
    names = [module.name for module in modules]
    assert names.index("base") < names.index("environment") < names.index("plan-mode")
    assert names.index("plan-mode") < names.index("custom-instructions") < names.index("init")
    assert names.index("init") < names.index("long-term-memory") < names.index("skills")
    assert names.index("skills") < names.index("deferred-mcp") < names.index("compact-hint")
    priorities = {module.name: module.priority for module in modules}
    assert priorities["base"] == 10
    assert priorities["environment"] == PRIORITY_ENVIRONMENT == 20
    assert priorities["plan-mode"] == PRIORITY_PLAN_MODE == 70
    assert priorities["custom-instructions"] == PRIORITY_CUSTOM_INSTRUCTIONS == 80
    assert priorities["init"] == PRIORITY_INIT == 90
    assert priorities["long-term-memory"] == PRIORITY_LONG_TERM_MEMORY == 100
    assert priorities["skills"] == PRIORITY_SKILLS == 110
    assert priorities["deferred-mcp"] == PRIORITY_DEFERRED_MCP == 120
    assert priorities["compact-hint"] == PRIORITY_COMPACT_HINT == 130

    prompt = build_system_prompt(
        "base prompt",
        str(tmp_path),
        instructions="project instructions",
        init_text="init text",
        memory="memory index",
        plan_only=True,
    )
    assert prompt.index("# Environment") < prompt.index("# Plan mode")
    assert prompt.index("# Plan mode") < prompt.index("project instructions")
    assert prompt.index("project instructions") < prompt.index("init text")
    assert prompt.index("init text") < prompt.index("memory index")
    assert assemble_prompt([PromptModule("empty", "   ", 1), PromptModule("x", "x", 2)]) == "x"


def test_prompt_records_and_skills_stay_independent(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    skill_dir = tmp_path / ".microcode" / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: demo\ndescription: demo skill\n---\n# Demo\n", encoding="utf-8"
    )

    class Tools:
        def undiscovered_mcp_names(self) -> list[str]:
            return ["mcp_demo_tool"]

    prompt = build_system_prompt(
        "base prompt", str(tmp_path), instructions="RULE", memory="MEMINDEX", tools=Tools()
    )
    assert "RULE" in prompt
    assert "MEMINDEX" in prompt
    assert "demo" in prompt
    assert "mcp_demo_tool" in prompt
    assert "tool-results" in prompt
