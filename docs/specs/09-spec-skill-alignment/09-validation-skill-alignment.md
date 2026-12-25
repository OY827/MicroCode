# 09-validation-skill-alignment.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。四个演示单元的功能需求本次全部复核通过。任务清单中的证明命令可复跑。规格 09 新增的核心实现都能映射到 `microcode/skills/`、两级加载、`inline` / `fork` 分发，或目录注入、`load_skill`、激活和 `/skills`。
- **关键指标：**
  - 功能需求已验证：35/35（100%）
  - 证明材料可用：任务清单中的证明命令本次全部复跑通过；部分计数因后续任务追加用例而高于旧证明
  - 变更文件与预期：规格 09 的核心改动在 `microcode/skills/`、`workspace/skills.py`、`repl.py`、`load_skill.py`、`prompt.py`、`catalog.py`、`review.py`、`manager.py`、`tools/__init__.py`、`README.md` 和 `docs/design.md`

本次验证在提交 `07ff983` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI `inline` 与 `fork` Skill、TUI `_run_turn`、网页同类会话，以及全量 `pytest`。项目级同名 Skill 覆盖用户级。`SKILL.md` 必须带 frontmatter。`inline` 会留下用户原文和配对的 `load_skill` 工具结果。`fork` 在独立对话执行，主对话只增加用户原文和最终助手回复。`context: none` 不带主对话旧消息；`recent` 带最近 5 条有效消息；`full` 带截断后的摘要。plan-only 下 `fork` 不能写文件或跑命令。

技能目录里没有 Phase 4 参考文件。本次按本仓库规格 01 至 08 的验证报告格式执行：独立复跑证明、按功能需求建覆盖矩阵、记录 git 状态，并写出通过或失败结论。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 新增 `microcode/skills/`，至少拆出解析、加载和执行；`workspace/skills.py` 改由该模块提供；命令注册、系统提示词、`load_skill` 和 `/skills` 改接新模块 | Verified | 目录含 `parser.py`、`loader.py`、`executor.py`；`workspace/skills.py` 转调 `get_loader`；`prompt.py`、`load_skill.py`、`repl.py`、`catalog.py` 走新加载结果 |
| FR-2 `SkillDef` 含名称、说明、正文、模式、模型、上下文、来源路径和目录标记；`mode` 默认 `inline`，`context` 默认 `full`；`model` 解析保存，执行时不覆盖主循环模型 | Verified | 独立检查字段列表和默认值；`test_three_skill_formats_load` 保存 `demo-model`；`fork` 执行仍使用传入的当前模型，代码不读取 `skill.model` 切换 |
| FR-3 扫描项目级 `<cwd>/.microcode/skills/` 和用户级目录；设置 `MICROCODE_HOME` 时用 `$MICROCODE_HOME/skills/`；同名保留项目级 | Verified | `test_project_skill_overrides_user_skill`；`test_user_skill_loads_from_microcode_home`；独立检查 `USER_DIR` 指向临时 `MICROCODE_HOME/skills`，同名 `commit` 返回项目正文 |
| FR-4 只看 Skill 目录直接子项；目录型优先 `skill.yaml` + `prompt.md`，否则 `SKILL.md`；单个 `.md` 按单文件处理；根目录 `README.md` 不得识别为 Skill | Verified | `test_three_skill_formats_load`；`test_root_readme_is_not_a_skill`；独立检查嵌套 `inner.md` 未被加载，仓库根目录扫描无 `readme` |
| FR-5 `skill.yaml` 缺少 `name` 时用目录名；缺少 `description` 时用 `prompt.md` 第一行非空非标题行 | Verified | 独立检查 `yaml-skill` 名称为目录名，说明为 `YAML first body line.` |
| FR-6 `SKILL.md` 和单个 `.md` 必须带 frontmatter；读取 `name`、`description`、`mode`、`model`、`context`；单文件缺 `name` 时用去掉后缀的文件名 | Verified | `test_missing_frontmatter_is_skipped`；`test_three_skill_formats_load` 中 `single.md` 名称为 `single` |
| FR-7 名称只接受小写字母、数字和连字符；解析后的路径必须仍位于对应 Skill 根目录内 | Verified | `test_illegal_name_is_skipped_and_illegal_mode_falls_back`；`loader.py` 对解析路径做 `relative_to(root)` |
| FR-8 非法 `mode` 回退 `inline`；非法 `context` 回退 `full` | Verified | `test_illegal_name_is_skipped_and_illegal_mode_falls_back` |
| FR-9 目录型 Skill 标记 `is_directory`；不把 `references/` 拼进 SOP | Verified | `test_three_skill_formats_load`；独立检查 `secret-ref` 不在 YAML Skill 正文中 |
| FR-10 单个 Skill 解析失败时跳过并提示，其他 Skill 继续加载；目录不存在时视为没有 Skill | Verified | `test_bad_skill_does_not_block_others_and_body_is_truncated`；`test_missing_frontmatter_is_skipped` 含跳过提示；独立检查空项目目录返回 `[]` |
| FR-11 正文超过 32,000 字符时截断 | Verified | `test_bad_skill_does_not_block_others_and_body_is_truncated` |
| FR-12 按名称获取时重读磁盘；重读失败时返回上一次成功版本 | Verified | `test_hot_reload_and_cache_fallback` |
| FR-13 系统提示词注入名称和说明，并提示先 `load_skill`；目录含项目级和用户级，项目级同名优先 | Verified | `test_system_prompt_lists_project_and_user_skills`；独立检查提示词含 `load_skill` 和项目级 `commit` 说明 |
| FR-14 `load_skill` 保留工具名和返回格式；只读，不走写文件或跑命令审批；调用时重读原文，不做 `$ARGUMENTS` 替换；成功后记录激活 | Verified | `test_load_skill_returns_raw_body_and_lists_unknown` 断言审批回调未被调用且 `$ARGUMENTS` 保持原样；工具名仍为 `load_skill` |
| FR-15 未知名称时列出当前可用 Skill | Verified | `test_load_skill_tool_returns_markdown`；`test_load_skill_returns_raw_body_and_lists_unknown` |
| FR-16 `/skills` 列出磁盘 Skill；有激活时增加「已激活」 | Verified | `test_skills_lists_activated_after_load`；`inline` 与 `fork` 执行后独立检查 `/skills` 含「已激活」 |
| FR-17 `/skills info` 显示名称、说明和路径；`/skills reload` 重扫并重建 Skill 命令 | Verified | `test_skills_info_and_reload`；`test_skills_reload_updates_list_and_command_table` |
| FR-18 压缩恢复带回 `load_skill` 或 `/<name>` 激活过的 Skill | Verified | `tests/test_context_alignment.py`；`test_inline_skill_appears_in_compact_recovery`；`test_fork_skill_appears_in_compact_recovery` |
| FR-19 内置写文件工具继续不能改写项目 `.microcode/skills/` | Verified | `tests/test_permission_alignment.py` 仍覆盖技能目录禁写 |
| FR-20 启动、`/skills reload`、`/help`、补全和执行斜杠命令前重扫并注册 `/<name>`；重名时跳过并提示；优先级保持内置、快捷方式、项目文件、用户文件、Skill | Verified | `test_help_rescans_new_skill_commands`；`test_skill_named_review_or_read_cannot_override_builtins`；`main.py` 启动时 `bind_commands` |
| FR-21 `/<name>` 执行时从磁盘重读，再按 `mode` 分发；不使用命令表正文快照 | Verified | `test_inline_skill_rereads_disk_without_reload`；`apply_local_command("/pytest focus on cli")` 返回原文 prompt，不再展开 SOP |
| FR-22 `inline` 依次写入用户原文、`load_skill` 调用和配对工具结果，然后让主模型继续 | Verified | `test_inline_skill_writes_user_call_and_tool_result`；CLI 与 TUI 独立检查角色顺序为 `user`、`assistant_tool_call`、`tool_result`、`assistant` |
| FR-23 含 `$ARGUMENTS` 时替换；无占位符但有参数时追加 `## User Request`；都没有时原样使用 | Verified | `test_inline_skill_replaces_arguments_placeholder`；`test_inline_skill_writes_user_call_and_tool_result`；CLI `/pytest focus on cli` 工具结果含 `## User Request` 和 `focus on cli` |
| FR-24 `inline` 记录激活；随后工具走现有审批；plan-only 下仍注入 SOP，写文件继续被拦住 | Verified | `test_inline_skill_writes_user_call_and_tool_result`；`test_plan_only_inline_injects_sop_and_still_blocks_writes` |
| FR-25 `inline` 不再把整段 SOP 存成这一轮 user 消息；Skill 不再一律按规格 08 的 `PROMPT` 展开 | Verified | 独立检查 user 消息仍是 `/pytest focus on cli`；`expand_prompt_command("/pytest focus")` 返回原文；`docs/design.md` 已改成按 `inline` 或 `fork` 执行 |
| FR-26 普通对话中的 `load_skill` 仍返回原文，记录激活，不做参数替换 | Verified | `test_load_skill_tool_still_returns_raw_body` |
| FR-27 `fork` 先写入用户原文，再在独立对话执行；主模型不为这次命令另跑一轮 | Verified | `test_fork_none_hides_main_history_and_returns_assistant` 断言 `model.calls == 1`；CLI `/audit` 会话只有一条助手回复 |
| FR-28 `fork` 先替换 `$ARGUMENTS`，再把 SOP 作为子对话用户消息 | Verified | 独立检查 `context: none` 时子对话首条用户消息为 `Review auth.`，且不含 `$ARGUMENTS` |
| FR-29 `context: none` 不带主对话；`recent` 带最近 5 条有正文且不是工具结果的消息；`full` 把各条截到 200 字符后拼成摘要 | Verified | `test_fork_none_hides_main_history_and_returns_assistant`；`test_fork_recent_and_full_context`；独立检查 `RECENT_COUNT 5`，摘要含 200 个 `Z` 且不含 260 个 `Z` 的原文 |
| FR-30 `fork` 使用主会话工具，排除 `task` 和 `explore`；写文件和跑命令走现有审批；plan-only 下改为只读 | Verified | `test_fork_cannot_call_task_or_explore`；`test_plan_only_fork_cannot_write_or_run_commands`；独立检查 fork 工具集无 `task`/`explore`，plan-only 工具集无 `write_file`/`run_command` |
| FR-31 `fork` 使用当前主循环模型，不读取 Skill 的 `model` 去切换 | Verified | `executor.py` 把传入 `model` 交给 `run_agent_turn` / `arun_agent_turn`；独立检查 Skill 保存了 `skill-model`，执行仍用当前脚本模型 |
| FR-32 子 Agent 最终文本作为主对话 assistant 消息；中间工具过程不写入主对话 | Verified | `test_fork_none_hides_main_history_and_returns_assistant`；CLI `/audit` 的 `list_files` 只出现在标准错误，会话无该工具结果 |
| FR-33 CLI `--once`、TUI、网页对同一条 Skill 命令给出同类结果 | Verified | CLI、TUI `_run_turn` 和 `test_web_inline_and_fork_skill_commands_match_cli_shape`：`inline` 留下配对工具结果，`fork` 留下用户原文和助手回复 |
| FR-34 图路径和 loop 路径都支持新的 Skill 加载、`inline` 和 `fork` | Verified | `test_inline_skill_pairs_on_graph_and_loop`；`test_fork_skill_returns_assistant_on_graph_and_loop` |
| FR-35 权限、取消、超时、MCP 审批和规格 07 压缩不因本次改造而放宽或收紧 | Verified | 指定回归 158 passed；全量 721 passed |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、默认 LangGraph 路径和现有 session JSON。Skill 解析、加载和执行集中在 `microcode/skills/` |
| 测试模式 | Verified | 新测试在 `tests/test_skills.py`、`tests/test_command_skills.py`、`tests/test_web_commands.py`、`tests/test_plan_only.py`；用户级目录用 `MICROCODE_HOME`；不访问外网、不调用真实模型 |
| 质量门 | Verified | 全量 `pytest`：721 passed。`web` 下 `npm run build` 成功 |
| 文档 | Verified | 规格、任务、审计、四份证明和本验证报告都在 `docs/specs/09-spec-skill-alignment/`。`README.md` 已改成两级目录、三种格式、`inline` / `fork` 和 `load_skill`。`docs/design.md` 已改成 Skill 不再一律走 `PROMPT` |
| 依赖 | Verified | 继续使用已有 PyYAML，没有新增第三方依赖 |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_skills.py -q` | Verified | 18 passed。任务 1.0 当时是 14 passed；后续任务追加了用例 |
| 1.0 | 两级覆盖、三种格式、缺 frontmatter 跳过、根目录 README 不是 Skill、非法名称、坏文件、截断、热重载 | Verified | `tests/test_skills.py` 对应用例本次通过 |
| 1.0 | 相关回归 | Verified | 99 passed。任务 1.0 当时是 81 passed |
| 1.0 | 全量 pytest（任务 1.0 当时） | Verified | 本次以最终全量 721 passed 为准 |
| 2.0 | `pytest tests/test_skills.py -q` | Verified | 18 passed |
| 2.0 | 系统提示词、`load_skill`、未知名称、`/skills` 已激活、reload | Verified | `tests/test_skills.py` 对应用例本次通过 |
| 2.0 | `pytest tests/test_context_alignment.py tests/test_permission_alignment.py -q` | Verified | 51 passed |
| 2.0 | 全量 pytest（任务 2.0 当时） | Verified | 本次以最终全量 721 passed 为准 |
| 3.0 | `pytest tests/test_command_skills.py -q` | Verified | 15 passed。任务 3.0 当时是 9 passed |
| 3.0 | `inline` 会话顺序、参数替换、磁盘重读、重名保护、压缩恢复 | Verified | `tests/test_command_skills.py` 对应用例本次通过 |
| 3.0 | 相关回归 | Verified | 44 passed。任务 3.0 当时是 37 passed |
| 3.0 | CLI `--mock --once "/pytest focus on cli"` | Verified | 退出码 0；会话含配对的 `load_skill` 调用和工具结果 |
| 3.0 | 全量 pytest（任务 3.0 当时） | Verified | 本次以最终全量 721 passed 为准 |
| 4.0 | `pytest tests/test_command_skills.py tests/test_web_commands.py -q` | Verified | 30 passed |
| 4.0 | `fork` 的 `none` / `recent` / `full`、禁止 `task` / `explore`、plan-only 只读、双引擎、网页同类结果 | Verified | 对应用例本次通过 |
| 4.0 | CLI `--mock --once "/audit"` | Verified | 退出码 0；会话为用户原文 `/audit` 和一条助手回复 |
| 4.0 | 权限、取消、超时、plan-only、MCP、压缩回归 | Verified | 158 passed |
| 4.0 | 网页三栏布局 | Verified | `App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane`；本规格未改 `web/` |
| 4.0 | 全量 pytest | Verified | 721 passed in 158.01s |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| MEDIUM | 规格 09 的实现、证明和本验证报告都还在工作区，没有对应的实现提交。HEAD 仍是 `07ff983`。 | 提交历史暂时对不上四个父任务。 | 需要入库时再提交；本次功能复核不受影响。 |
| MEDIUM | 任务 1.0、3.0 的部分证明计数小于本次复跑。原因是后续任务向同一测试文件追加了用例。这些命令本次仍然通过。 | 旧证明数字和当前套件对不上。 | 审阅时以本次验证报告的计数为准。 |
| LOW | 工作区仍有未跟踪的 `.cursor/`、`evaluation/reports/` 和 `mcp-server.pid`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 09。 |
| LOW | 本机技能目录缺少 Phase 4 参考文件。本次改按仓库既有验证报告格式执行。 | 验证步骤没有对照那份缺失模板逐条勾选。 | 不影响本次对规格 09 的功能复核结论。 |
| LOW | Skill 命令仍注册为 `PROMPT` 类型，但执行时不再把 SOP 展开成 user 提示词，而是按 `inline` / `fork` 分发。 | `/help` 仍能列出 `/<name>`；实际回合已按规格 09 执行。 | 不必为本次改命令类型，除非后续要让类型字段直接表达分发方式。 |
| LOW | 主会话 plan-only 仍按原有只读集合拦截普通 `load_skill`。这与 HEAD 上的 `READ_ONLY_TOOLS` 一致。`inline` 注入和 plan-only 下的 `fork` 只读工具集不受影响。 | 普通对话里模型在 plan-only 下主动调用 `load_skill` 仍会被拦住。 | 规格 09 要求不放宽也不收紧现有 plan-only；本次保持原行为。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 09 的核心改动都能映射到本规格任务，不构成 GATE D1。覆盖矩阵没有 Unknown。证明文件中没有发现真实密钥、令牌或密码。非目标保持成立：无 frontmatter 的单文件不加载，不按 Skill 切换模型，不改名 `load_skill`，不取消 `/<name>`，不拼接 `references/`，不引入 `.mewcode/`，不改网页三栏布局。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`07ff983`  
对照基线：`07ff983`  
工作区：规格 09 的实现、证明和本验证报告尚未提交。`.cursor/`、`evaluation/reports/` 和 `mcp-server.pid` 不在提交范围内。

本次按工作区相对 `07ff983` 的改动做映射。

### 规格 09 直接改动的文件

核心实现：

```text
microcode/skills/__init__.py
microcode/skills/parser.py
microcode/skills/loader.py
microcode/skills/executor.py
microcode/skills/activation.py
microcode/workspace/skills.py
microcode/tools/load_skill.py
microcode/tools/__init__.py
microcode/agent/prompt.py
microcode/commands/catalog.py
microcode/commands/loader.py
microcode/commands/review.py
microcode/app/repl.py
microcode/app/main.py
microcode/context/manager.py
README.md
docs/design.md
```

本规格测试与支持文件：

```text
tests/conftest.py
tests/test_skills.py
tests/test_command_skills.py
tests/test_web_commands.py
tests/test_plan_only.py
tests/test_context_alignment.py
docs/skill-alignment-checklist.md
docs/specs/09-spec-skill-alignment/**
```

### 独立复跑的证明命令

```text
pytest tests/test_skills.py -q
18 passed in 3.26s

pytest tests/test_skills.py tests/test_command_skills.py tests/test_web_commands.py tests/test_context_alignment.py tests/test_permission_alignment.py -q
99 passed in 9.13s

pytest tests/test_context_alignment.py tests/test_permission_alignment.py -q
51 passed in 6.04s

pytest tests/test_command_skills.py -q
15 passed in 3.43s

pytest tests/test_command_skills.py tests/test_command_files.py tests/test_skills.py tests/test_plan_only.py -q
44 passed in 4.85s

pytest tests/test_command_skills.py tests/test_web_commands.py -q
30 passed in 7.15s

pytest tests/test_permission_alignment.py tests/test_permissions.py tests/test_permission_rules.py tests/test_turn_cancel.py tests/test_external_cancel.py tests/test_tool_timeout.py tests/test_plan_only.py tests/test_mcp.py tests/test_mcp_alignment.py tests/test_context_alignment.py tests/test_compact.py -q
158 passed in 33.55s

pytest -q
721 passed in 158.01s (0:02:38)
```

独立检查：

```text
MODULE True
FIELDS ['name', 'description', 'prompt_body', 'mode', 'model', 'context', 'source_path', 'is_directory']
DEFAULTS inline full None
README True
NESTED True
YAML_NAME yaml-skill
YAML_DESC YAML first body line.
YAML_REF True
OVERRIDE Project commit skill.
HOME_USED True
EMPTY_PROJECT []
PROMPT_LOAD True
EXPAND /pytest focus
INLINE_ROLES ['user', 'assistant_tool_call', 'tool_result', 'assistant']
INLINE_USER /pytest focus on cli
RECENT_COUNT 5
RECENT_NO_TOOL True
FULL_CLIP True
FORK_NO_TASK True
PLAN_READONLY True
MAX_STEPS 20
FORK_CALLS 1
FORK_CHILD_HAS_ARGS True
SOP_FIRST_USER Review auth.
SKILLS_ACTIVATED True
TUI_INLINE_ROLES ['user', 'assistant_tool_call', 'tool_result', 'assistant']
TUI_FORK [('user', '/audit'), ('assistant', 'tui fork done')]
MEWCODE False
```

CLI：

```text
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/pytest focus on cli"
EXIT=0
会话角色：
user                  /pytest focus on cli
assistant_tool_call   load_skill  skill-inline-pytest-1
tool_result           load_skill  skill-inline-pytest-1
assistant             Tool result: ...

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/audit"
EXIT=0
会话角色：
user        /audit
assistant   Workspace contents: ...
标准错误含 → tool list_files {}，主会话没有该工具结果。
```

网页构建：

```text
cd web
npm run build
✓ 17 modules transformed.
✓ built in 286ms
```

### 文件检查

- 四个父任务均为 `[x]`。
- 四份证明文件都存在，并且先写结论再给命令输出。
- 证明文件中未发现 API key、token 或 password。
- 临时目录和 `MICROCODE_HOME` 都指向系统临时路径。
- 工作区没有 `.mewcode/`。
- 网页仍是三栏布局。

**验证完成时间：** 2026-12-25 2:02 PM UTC+8  
**验证执行者：** Grok 4.7
