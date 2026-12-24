# 08-validation-slash-command-alignment.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。四个演示单元的功能需求本次全部复核通过。任务清单中的证明命令可复跑。规格 08 新增的核心实现都能映射到注册中心、三类分发、会话与 Plan 命令，或文件命令与 Skill 命令。
- **关键指标：**
  - 功能需求已验证：38/38（100%）
  - 证明材料可用：任务清单中的证明命令本次全部复跑通过；部分计数因后续任务追加用例而高于旧证明
  - 变更文件与预期：规格 08 的核心改动在 `microcode/commands/`、`repl.py`、`main.py`、`tui/`、`server/`、`session/switch.py`、`plan.py`、`mock.py`、`web/src/App.jsx`、`README.md` 和 `docs/design.md`

本次验证在提交 `9a18ce4` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI 斜杠命令、文件命令、网页 `/api/commands`，以及全量 `pytest`。这是合并前审阅之后的复核：`PROMPT` 只在进入模型回合时展开一次；交互式 CLI 不再把构造后的文本当快捷方式执行；`/plan <任务文本>` 把任务文本原样发给模型，即使这段文本看起来像 `/review`。项目里放了与内置 `/review` 同名的 `review.md` 后，命令仍被跳过，CLI 启动、`/help`、`/help review`、TUI `/help` 和网页 `/help` 都能看到 `Skipped /review from project_file: already used by /review.`。`/skills reload` 继续提示 Skill 重名。

技能目录里没有 Phase 4 参考文件。本次按本仓库规格 01 至 07 的验证报告格式执行：独立复跑证明、按功能需求建覆盖矩阵、记录 git 状态，并写出通过或失败结论。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 新增 `microcode/commands/`，含注册、解析和补全；CLI、TUI、网页通过该模块识别命令 | Verified | 目录含 `registry.py`、`parser.py`、`completion.py`、`dispatch.py`；`repl.py`、`tui/app.py`、`server/turns.py` 调用注册中心；内置命令没有拆成一个 handler 一个文件 |
| FR-2 每个命令含名称、说明、类型、处理入口、别名、用法、缺参提示和隐藏标记；类型只能是三类 | Verified | `Command` 含这些字段；`test_existing_commands_have_one_of_three_types`；独立检查规格列出的命令都有类型 |
| FR-3 命令名和别名冲突时注册失败 | Verified | `test_register_rejects_alias_conflicts` |
| FR-4 查找先主名称再别名；`/h`、`/?` 找到 `/help` | Verified | `test_find_uses_name_then_alias`；独立检查 `ALIAS_H help`、`ALIAS_QMARK help` |
| FR-5 解析去掉 `/`、命令名转小写、参数保持原样；只输入 `/` 列出可见命令且不调用模型 | Verified | `test_parse_command_lowercases_name_and_keeps_args`；CLI `--mock --once /` 列出命令 |
| FR-6 未知命令在 CLI、TUI、网页提示 `/help`，不交给模型 | Verified | `test_help_alias_and_unknown_slash_do_not_call_model`；CLI 输出 `Unknown command. Type /help.`；TUI `submit_line("/no-such-cmd")` 含 `/help`；网页返回 400 且文本含 `/help` |
| FR-7 缺少必填参数时显示用法或缺参提示 | Verified | 独立检查 `parse_tool_shortcut("/read")` 返回 `Usage: /read <path>`；`/session delete` 无参数显示用法；`/skills info` 无名称显示用法 |
| FR-8 别名 `/h`、`/?`、`/s`、`/c`、`/p`、`/quit`；`/skills` 仍是主命令 | Verified | `builtins.py`；独立检查六个别名；`registry.find("skill")` 为 `None` |
| FR-9 补全匹配主名称和别名，去重，字母序，最多 8 条；网页选择后填入主命令 | Verified | `test_complete_matches_alias_and_limits_to_eight`；`test_matching_slash_commands_filters_prefix`；`App.jsx` 过滤别名并 `slice(0, 8)`，`complete()` 填入 `command.name` |
| FR-10 `/api/commands` 返回当前可见命令和别名，含文件命令和 Skill 命令 | Verified | `test_commands_endpoint_matches_slash_commands`；`test_commands_endpoint_lists_file_and_skill_commands`；独立检查网页含 `/hello`、`/pytest` 和 `/h` |
| FR-11 现有命令和快捷方式全部注册并标注类型 | Verified | 独立检查规格列出的 `LOCAL` / `LOCAL_UI` / `PROMPT` 名称均存在且类型正确；`/read` 为 `LOCAL`，`/plan` 为 `LOCAL_UI`，`/review` 为 `PROMPT` |
| FR-12 `LOCAL` 本地执行；`/compact` 仍属 `LOCAL`，并按规格 07 强制压缩 | Verified | `compact` 类型为 `LOCAL`；`test_slash_compact_still_runs_below_5000_tokens` |
| FR-13 工具快捷方式继续本地调用对应工具，不改成 `PROMPT`，审批保持原样 | Verified | `/ls` 等 `source="shortcut"` 且类型 `LOCAL`；`test_repl_ls_does_not_call_the_model`；`test_shortcut_ls_runs_without_model`；`test_write_approval_then_undo_and_redo` |
| FR-14 `/help` 列出可见命令；`/help <cmd>` 或别名显示名称、别名、说明和用法；隐藏命令不进列表但仍可查看 | Verified | `test_help_lists_visible_commands_and_shows_alias_details`；`test_hidden_command_is_omitted_from_help_list_but_findable`；CLI `/help` 与 `/help status` |
| FR-15 `/status` 保留现有字段并增加当前可用工具数 | Verified | `test_status_includes_available_tool_count`；CLI `/status` 打印 `tools: 24` |
| FR-16 `/memory` 仍用 `add|search|maintain`；继续使用 `/permissions` 和 `/mode`；`/mcp`、`/rewind` 保持现有行为 | Verified | `test_repl.py` 仍识别这些命令；权限与 MCP 回归通过；CLI `/help` 仍列出 `/permissions`、`/mode`、`/memory` |
| FR-17 `/skills` 列出技能；`/skills info` 显示名称、说明和路径；`/skills reload` 重扫并重建 Skill 命令 | Verified | `test_skills_info_and_reload`；`test_skills_reload_registers_and_unregisters_prompt_commands` |
| FR-18 `/collapse` 在 TUI 收起工具输出；网页给出说明；CLI 提示用于 TUI 和网页 | Verified | TUI `submit_line` 处理 `/collapse`；网页返回 `Nothing to collapse in the web view.`；CLI 输出 `Collapse is available in the TUI and web view.` |
| FR-19 网页 `/exit`、`/quit` 只关闭当前会话视图 | Verified | `App.jsx` 对 `/exit` 和 `/quit` 清空当前会话视图，不请求停止服务 |
| FR-20 `/clear` 和 `/session new` 先保存再新建；旧会话仍可找回 | Verified | `test_clear_starts_new_session_and_keeps_old_file`；CLI `/clear` 打印新 id 和 `previous` |
| FR-21 `/session` 无参数显示当前会话；`/session list` 和 `/sessions` 列出最近会话 | Verified | CLI `/session list` 列出带序号的最近会话；`/sessions` 仍注册为 `LOCAL` |
| FR-22 `/session resume` 无参数列出最近 10 个候选；可用序号或 id 恢复 | Verified | `test_session_resume_lists_then_restores_by_index`；`SESSION_LIST_LIMIT = 10` |
| FR-23 `/session delete` 接受序号或 id；无参数显示用法；删除当前会话后新建并切换 | Verified | `test_session_delete_requires_target_and_replaces_current` |
| FR-24 恢复、新建或删除后，CLI、TUI、网页切到目标会话消息 | Verified | TUI 在 `result.session` 变化时重建 transcript；网页 `/clear` 的 done 事件带新 `session_id` 并 `openSession`；`test_web_clear_switches_to_new_session` |
| FR-25 `/plan` 无参数显示状态；`on|off|approve|reject` 保持原语义；`/do` 关闭 plan-only | Verified | `test_plan_task_opens_plan_only_and_do_closes_it`；既有 plan-only 测试仍通过；CLI `/plan` 与 `/do` |
| FR-26 `/plan <任务文本>` 先打开 plan-only，再把任务文本发给模型 | Verified | `test_plan_task_opens_plan_only_and_do_closes_it`。交互式 CLI、TUI、网页和 `--once` 下，`/plan /review extra` 写入会话的 user 消息都是 `/review extra`，不会再展开成审查提示词 |
| FR-27 `/review` 构造含逻辑、安全、性能、风格的提示词，并追加额外关注点 | Verified | `test_review_prompt_is_stored_and_sent_to_model` |
| FR-28 `PROMPT` 把构造后的提示词写入会话再发给模型；随后工具走现有审批 | Verified | `/review 注意并发` 写入会话的 user 消息含审查要点；文件命令 CLI 会话 user 消息为 `Say hello to world`。交互式 CLI 执行正文为 `/ls` 的文件命令时，会话写入 `/ls` 并进入模型回合。文件命令正文为 `/review extra` 时，三端都只展开一次，会话写入 `/review extra`。写文件审批回归仍通过 |
| FR-29 mock 不再把原文 `/review` 直接转成 `code_review` | Verified | `microcode/model/mock.py` 中已无 `/review` 分支；`test_review_prompt_is_stored_and_sent_to_model` 断言模型看到的是审查提示词 |
| FR-30 扫描用户级和项目级命令目录；项目级覆盖用户级 | Verified | `test_project_file_command_overrides_user_and_names_namespace`；独立检查 `HELLO_SOURCE project_file` |
| FR-31 文件命令可带 `description`、`argument-hint`、`aliases`；无 frontmatter 时用第一个非标题行；子目录变成 `/目录:命令` | Verified | 独立检查 frontmatter 命令说明为 `Project hello`，用法 `/hello <name>`，别名 `hi`；无 frontmatter 的 `note.md` 说明为 `Write a short note.`；`git/log.md` 注册为 `/git:log` |
| FR-32 文件命令是 `PROMPT`；`$ARGUMENTS` 替换；无占位符但有参数时追加 `## User Request`；坏文件跳过 | Verified | `test_file_command_arguments_and_broken_files`；独立检查坏文件 `broken.md` 未注册 |
| FR-33 每次 `/help`、补全和执行斜杠命令前重新扫描文件命令 | Verified | 独立检查：绑定后再写入 `later.md`，随后 `/help` 和补全能看到 `/later` |
| FR-34 启动时把 Skill 注册为 `/<name>` 且类型 `PROMPT`；调用时发送 Skill 内容并追加参数；不做 `fork`；保留 `load_skill` | Verified | `test_skills_reload_registers_and_unregisters_prompt_commands`；独立检查 `/pytest focus on cli` 的提示词含 Skill 正文和参数；`test_load_skill_tool_still_works`；代码中无 Skill `fork` 执行路径 |
| FR-35 `/skills reload` 只清理并重建 Skill 来源的命令 | Verified | `reload_skill_commands` 只 `unregister_sources({"skill"})`；删除 Skill 再 reload 后命令消失 |
| FR-36 重名优先级为内置、快捷方式、项目文件、用户文件、Skill；后者跳过，并在加载文件命令或 `/skills reload` 时给出提示 | Verified | 文件命令和名为 `review` 的 Skill 不能覆盖 `/review`，名为 `read` 的 Skill 不能覆盖 `/read`。`/skills reload` 打印 `Skipped /review` 和 `Skipped /read`。项目放入 `review.md` 后，CLI 启动、`/help`、`/help review`、TUI `/help` 和网页 `/help` 都显示 `Skipped /review from project_file`。`test_file_command_cannot_override_builtin_review` 断言 `/help` 与 `/help review` 含该提示 |
| FR-37 CLI `--once`、TUI、网页对同一条本地命令给出同类结果；网页命令表与补全使用同一份可见命令 | Verified | 三端都走 `apply_local_command` / 注册中心；网页 `/api/commands` 与补全共用该表；未知命令三端都提示 `/help`。`/scan`、`/wrap`、`/plan /ls`、`/plan /review extra` 在交互式 CLI、`--once`、TUI、网页写入会话的 user 消息一致 |
| FR-38 权限、取消、超时、plan-only、MCP 审批和规格 07 压缩不因本次改造而放宽或收紧 | Verified | 指定回归 116 passed；全量 694 passed |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、默认 LangGraph 路径和现有 session JSON。命令识别集中在 `microcode/commands/` |
| 测试模式 | Verified | 新测试在 `tests/test_commands.py`、`tests/test_command_files.py`、`tests/test_command_skills.py`；用户级目录用 `MICROCODE_HOME`；不访问外网、不调用真实模型 |
| 质量门 | Verified | 全量 `pytest`：694 passed。`web` 下 `npm run build` 成功 |
| 文档 | Verified | 规格、任务、审计、四份证明和本验证报告都在 `docs/specs/08-spec-slash-command-alignment/`。`README.md` 已补充 `/help <cmd>`、文件命令和 Skill 命令。`docs/design.md` 已改成未知斜杠命令提示 `/help` |
| 依赖 | Verified | 继续使用已有 PyYAML，没有新增第三方依赖 |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_commands.py -q` | Verified | 8 passed |
| 1.0 | `pytest tests/test_commands.py tests/test_tui.py tests/test_web_commands.py tests/test_repl.py tests/test_shortcuts.py -q` | Verified | 68 passed。任务 1.0 当时是 56 passed；后续任务追加了用例 |
| 1.0 | CLI `--mock --once /` 与 `/no-such-cmd` | Verified | `/` 列出可见命令，含 `/help (/h, /?)`；未知命令输出 `Unknown command. Type /help.` |
| 1.0 | 全量 pytest（任务 1.0 当时） | Verified | 本次以最终全量 694 passed 为准 |
| 2.0 | 三类标注、`/help`、`/status`、`/compact`、`/ls` | Verified | 相关回归 114 passed。任务 2.0 当时是 106 passed |
| 2.0 | CLI `/help`、`/help status`、`/status` | Verified | `/help status` 显示别名 `/s`、说明和用法；`/status` 含 `tools: 24` |
| 2.0 | 全量 pytest（任务 2.0 当时） | Verified | 本次以最终全量 694 passed 为准 |
| 3.0 | `/clear`、`/session resume|delete`、`/plan`、`/do`、`/review` | Verified | 相关回归 90 passed。任务 3.0 当时是 83 passed |
| 3.0 | CLI `/clear`、`/session list`、`/plan`、`/do` | Verified | `/clear` 打印新 id 和 previous；`/session list` 列出带序号会话；`/plan` 与 `/do` 显示 `plan-only: off` |
| 3.0 | 全量 pytest（任务 3.0 当时） | Verified | 本次以最终全量 694 passed 为准 |
| 4.0 | `pytest tests/test_command_files.py tests/test_command_skills.py tests/test_web_commands.py -q` | Verified | 20 passed |
| 4.0 | 文件命令 CLI `--mock --once` | Verified | 会话 user 消息为 `Say hello to world` |
| 4.0 | 权限、取消、超时、plan-only、MCP、压缩回归 | Verified | 116 passed |
| 4.0 | 网页三栏布局 | Verified | `App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane` |
| 4.0 | 全量 pytest | Verified | 694 passed in 149.04s |
| 4.0 | 文件命令重名跳过提示 | Verified | CLI `/help` 与 `/help review` 都输出 `Skipped /review from project_file: already used by /review.` |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| MEDIUM | 任务 1.0、2.0、3.0 的部分证明计数小于本次复跑。原因是后续任务向同一测试文件追加了用例。这些命令本次仍然通过。 | 旧证明数字和当前套件对不上。 | 审阅时以本次验证报告的计数为准。 |
| LOW | 工作区仍有未跟踪的 `.cursor/`、`evaluation/reports/` 和 `mcp-server.pid`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 08。 |
| LOW | 本机技能目录缺少 Phase 4 参考文件。本次改按仓库既有验证报告格式执行。 | 验证步骤没有对照那份缺失模板逐条勾选。 | 不影响本次对规格 08 的功能复核结论。 |
| LOW | 内置命令的 `handler` 字段仍为空，执行继续留在 `repl.py` 和快捷方式模块。 | 与规格“不要求一个内置命令一个 handler 文件”一致。 | 不必为本次补 handler 文件。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 08 的核心改动都能映射到本规格任务，不构成 GATE D1。覆盖矩阵没有 Unknown。证明文件中没有发现真实密钥、令牌或密码。上次验证中的文件命令重名提示缺口已关闭。合并前审阅发现的交互式 CLI 快捷方式误执行、`PROMPT` 二次展开，以及 `/plan /review extra` 被再次展开，本次都已复核关闭。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`9a18ce4`  
对照基线：`9a18ce4`  
工作区：规格 08 的实现、证明和本验证报告相对 `9a18ce4` 的改动已纳入本次提交范围。`.cursor/`、`evaluation/reports/` 和 `mcp-server.pid` 不在提交范围内。

本次按工作区相对 `9a18ce4` 的改动做映射。

### 规格 08 直接改动的文件

核心实现：

```text
microcode/commands/__init__.py
microcode/commands/registry.py
microcode/commands/parser.py
microcode/commands/completion.py
microcode/commands/dispatch.py
microcode/commands/builtins.py
microcode/commands/loader.py
microcode/commands/catalog.py
microcode/commands/review.py
microcode/app/main.py
microcode/app/repl.py
microcode/app/status.py
microcode/model/mock.py
microcode/server/app.py
microcode/server/turns.py
microcode/session/plan.py
microcode/session/switch.py
microcode/tui/app.py
microcode/tui/commands.py
web/src/App.jsx
README.md
docs/design.md
```

本规格测试与支持文件：

```text
tests/conftest.py
tests/test_commands.py
tests/test_command_files.py
tests/test_command_skills.py
tests/test_code_review.py
tests/test_compact.py
tests/test_plan_only.py
tests/test_repl.py
tests/test_review_and_fixture.py
tests/test_session.py
tests/test_shortcuts.py
tests/test_skills.py
tests/test_status.py
tests/test_tui.py
tests/test_web_commands.py
docs/slash-command-alignment-checklist.md
docs/specs/08-spec-slash-command-alignment/**
```

### 独立复跑的证明命令

```text
pytest tests/test_commands.py -q
8 passed in 2.21s

pytest tests/test_commands.py tests/test_tui.py tests/test_web_commands.py tests/test_repl.py tests/test_shortcuts.py -q
68 passed in 8.30s

pytest tests/test_commands.py tests/test_repl.py tests/test_status.py tests/test_shortcuts.py tests/test_compact.py tests/test_skills.py tests/test_web_commands.py tests/test_tui.py tests/test_context_alignment.py -q
114 passed in 9.61s

pytest tests/test_session.py tests/test_plan_only.py tests/test_repl.py tests/test_review_and_fixture.py tests/test_web_commands.py tests/test_code_review.py tests/test_commands.py tests/test_tui.py -q
90 passed in 8.41s

pytest tests/test_command_files.py tests/test_command_skills.py tests/test_web_commands.py -q
20 passed in 3.84s

pytest tests/test_turn_cancel.py tests/test_tool_timeout.py tests/test_external_cancel.py tests/test_plan_only.py tests/test_compact.py tests/test_mcp_alignment.py tests/test_permissions.py tests/test_permission_alignment.py tests/test_mcp.py -q
116 passed in 29.46s

pytest -q
694 passed in 149.04s (0:02:29)
```

独立检查：

```text
TYPES_MISSING []
TYPES_WRONG []
ALIAS_H help
ALIAS_S status
ALIAS_C compact
ALIAS_P plan
ALIAS_QUIT exit
READ_USAGE Usage: /read <path>
COMPLETE_SLASH_LEN 8
CLI_COLLAPSE True Collapse is available in the TUI and web view.
HELLO_SOURCE project_file Project hello /hello <name> ('hi',) CommandType.PROMPT
NOTE_DESC Write a short note.
GIT_LOG git:log CommandType.PROMPT
BROKEN None
REVIEW_SOURCE builtin
FILE_WARNINGS ['Skipped broken command file: broken.md', 'Skipped /review from project_file: already used by /review.']
HELP_SKIP True
HELP_REVIEW_SKIP True
HELP_RESCAN True
COMPLETE_RESCAN True
SKILL_MIDSESSION_WITHOUT_RELOAD False
RELOAD_HAS_COMMIT True
SKILL_PROMPT False True True
NO_OUTSIDE True
MEWCODE False False
TUI_UNKNOWN True
TUI_HELP_SKIP True
WEB_HAS_HELLO True
WEB_HAS_PYTEST True
WEB_UNKNOWN 400 True
WEB_HELP_SKIP True
```

CLI：

```text
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/"
Local commands:
  /help (/h, /?)  Show local commands
  ...
EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/no-such-cmd"
Unknown command. Type /help.
EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/help status"
/status
aliases: /s
description: Snapshot of this chat
usage: /status
EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/status"
tools: 24
EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/clear"
session: 20261224-155856-2
previous: 20261224-155856
EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/session list"
1. 20261224-155859  turns=0  messages=1  2026-12-24T15:58:59Z
...
EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/plan"
plan-only: off
decision: none
EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/do"
plan-only: off
EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/hello world"
FILE_CMD_USER=Say hello to world
EXIT=0
```

文件命令重名提示复核：

```text
# 临时工作区放入 .microcode/commands/review.md
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/help"
Skipped /review from project_file: already used by /review.
# /help 仍列出内置 /review，并在列表末尾重复该提示

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/help review"
/review
aliases: (none)
description: Review the current git diff
usage: /review

Skipped /review from project_file: already used by /review.
```

网页构建：

```text
cd web
npm run build
✓ 17 modules transformed.
✓ built in 127ms
```

### 文件检查

- 四个父任务均为 `[x]`。
- 四份证明文件都存在，并且先写结论再给命令输出。
- 证明文件中未发现 API key、token 或 password。
- 临时目录和 `MICROCODE_HOME` 都指向系统临时路径。
- 工作区没有 `.mewcode/`。
- 网页仍是三栏布局。

**验证完成时间：** 2026-12-25 12:22 AM UTC+8  
**验证执行者：** Grok 4.7
