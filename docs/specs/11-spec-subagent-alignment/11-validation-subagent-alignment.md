# 11-validation-subagent-alignment.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。四个演示单元的 45 条功能需求本次全部复核为 Verified。上次验证中的动态 `subagent_type` 可选值、Skill `fork` 和 Hook `agent` 改接 `microcode/agents/`，本次都已复核关闭。
- **关键指标：**
  - 功能需求已验证：45/45（100%）
  - 证明材料可用：任务清单中的 pytest 证明本次全部复跑通过。CLI 原文写的 `python -m microcode` 因包没有 `microcode.__main__` 不能直接执行，已用仓库现有入口 `microcode.exe` 完成同一证明
  - 变更文件与预期：规格 11 的核心改动在 `microcode/agents/`、`Agent` 工具、定义加载、Fork、后台任务、三端切后台，以及 `README.md` 和 `docs/design.md`。Skill `fork` 和 Hook `agent` 现走 `run_skill_or_hook_agent` / `arun_skill_or_hook_agent`

本次验证在提交 `74509a1` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI `--mock --once`、网页构建，以及全量 `pytest`。工具表只保留延迟加载的 `Agent`，没有 MCP 时也能用 `ToolSearch` 发现它。发现后的 schema 含 `subagent_type.enum`：`explore`、`general`、`plan`。指定 `subagent_type=explore` 后，CLI 先搜索再调用 `Agent`，父对话收回 `Explore summary`。Fork、后台通知、plan-only 只放行 Explore / Plan、Verification 开关、三端定义式调用，以及 Skill / Hook 改接新底座，本次都复核到了。

技能目录里没有 Phase 4 参考文件。本次按本仓库规格 01 至 10 的验证报告格式执行：独立复跑证明、按功能需求建覆盖矩阵、记录 git 状态，并写出通过或失败结论。验证过程不改产品代码。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 新增 `microcode/agents/`，至少拆出解析、加载、过滤、Fork、任务管理和执行。工具注册、Skill `fork`、Hook `agent` 和三端回合都改接到该模块 | Verified | 目录含 `parser.py`、`loader.py`、`filter.py`、`fork.py`、`tasks.py`、`executor.py`、`runtime.py`。`agent_tool.py`、图路径和 loop 路径调用该模块。`skills/executor.py` 和 `hooks/executors.py` 导入 `run_skill_or_hook_agent` / `arun_skill_or_hook_agent`。独立检查 `SKILL_USES_AGENTS True`、`HOOK_USES_AGENTS True`、`SKILL_DIRECT_GRAPH False`、`HOOK_DIRECT_GRAPH False` |
| FR-2 `AgentDef` 含规格列出的字段；frontmatter 的 `name`、`description` 分别映射为 `agent_type`、`when_to_use` | Verified | `microcode/agents/models.py` 的 `AgentDef`；`parser.py` 做字段映射 |
| FR-3 扫描项目级、用户级和包内置定义。设置 `MICROCODE_HOME` 时用户目录走 `$MICROCODE_HOME/agents/`。同名时项目级优先，其次用户级，最后内置级 | Verified | `test_project_definition_overrides_user_and_builtin`；独立检查 `HOME True`、`MISSING_DIR_OK True` |
| FR-4 定义必须带 YAML frontmatter。缺少 `name` 或 `description` 时跳过并提示。单个坏定义不影响其他定义。目录不存在视为该层没有定义 | Verified | `test_missing_frontmatter_is_skipped`；独立检查 `SKIP_NO_DESC True` |
| FR-5 `permissionMode` 只允许规定值。`dontAsk` 按 `bypassPermissions`。未写 `maxTurns` 时默认 200。`isolation` 只允许空或 `worktree`。`inherit` 做大小写归一 | Verified | `test_dontask_and_default_max_turns`；`test_include_escape_invalid_mode_and_team_name_are_rejected`；独立检查 `DEFAULT_MAX True`、`INHERIT_CASE True` |
| FR-6 正文展开 `@include`，且不能读出定义根目录以外的文件。按类型获取时从磁盘重读。重新解析失败时回退上一次成功版本 | Verified | `test_include_and_hot_reload_fallback`；逃逸 include 的定义被跳过 |
| FR-7 `.gitignore` 继续忽略 `.microcode/*`，并放行 `.microcode/agents/`。内置写文件工具不能改写项目 `.microcode/agents/` | Verified | `.gitignore` 含 `!.microcode/agents/` 和 `!.microcode/agents/**`；`tests/test_permission_alignment.py` 的禁写路径含 `.microcode/agents/explore.md` |
| FR-8 主会话只注册 `Agent`，不再注册 `task` 或 `explore`。`prompt` 和 `description` 必填。可选参数齐全。`subagent_type` 的可选值随已加载定义动态生成。`general-purpose` 视为 `general` | Verified | 初始列表不含 `task` / `explore`。缺参校验失败。`test_agent_entry_and_deferred_search` 断言发现后 enum 含 `explore` / `plan` / `general`。独立检查 `DYNAMIC_ENUM ['explore', 'general', 'plan', 'rev2', 'reviewer']`、`SEARCH_HAS_ENUM True`、`ENUM_REFRESH True`、`ALIAS True`、`GENERAL_PURPOSE True gp`。CLI `ToolSearch` 结果含 `"enum": ["explore", "general", "plan"]` |
| FR-9 传入 `isolation: worktree` 或 `team_name` 时明确失败，不创建工作树，也不走团队路径 | Verified | `test_agent_entry_and_deferred_search`；`test_include_escape_invalid_mode_and_team_name_are_rejected` |
| FR-10 `Agent` 默认延迟加载。始终注册 `ToolSearch`。系统提示词列出尚未发现的 `Agent`。搜索命中后下一轮给出完整 schema。未发现时直接调用失败 | Verified | `test_agent_entry_and_deferred_search`；独立检查 `LIST_HIDDEN True`、`PROMPT_AGENT True`、`HIDDEN_MSG Agent is not discovered`、`SCHEMA True` |
| FR-11 mock 模型不再识别 `/task` 和 `/explore`。测试和说明改为调用 `Agent` | Verified | `microcode/model/mock.py` 没有 `/task`、`/explore`。独立检查这两条提示落到 `list_files`。CLI 证明改用 `discover-agent` |
| FR-12 规格 06 中没有 MCP 就不注册 `ToolSearch`、以及 `ToolSearch` 只搜索 MCP 的条款由本规格取代。MCP 自身的延迟加载、评分搜索和审批保持不变 | Verified | `test_no_mcp_means_no_tool_search` 现断言没有 MCP 时仍有 `ToolSearch`；`tests/test_mcp_alignment.py` 本次随单元证明通过 |
| FR-13 指定 `subagent_type` 时走定义式：空白对话，只注入该定义的系统提示和任务。父对话只收回最终摘要 | Verified | `test_defined_explore_blank_conversation` |
| FR-14 子 Agent 内部继续固定走图路径，并使用独立的压缩替换、恢复和熔断状态 | Verified | `executor.run_isolated_agent` 调用 `run_graph_turn(..., nested=True)`，并新建 `ContentReplacementState`、`RecoveryState`、`CompactBreaker` |
| FR-15 模型选择顺序为调用参数、定义、父循环当前模型。`haiku` / `sonnet` / `opus` 读可选环境变量。未配置或建不出客户端时回退父模型 | Verified | `test_child_filters_model_alias_and_explore_git_approval`；独立检查 `MODEL_INHERIT True`、`HAIKU_FALLBACK True`、`CALL_INHERIT True` |
| FR-16 每个子 Agent 使用独立权限追踪。父会话已批准记录不自动带入。需要审批时仍走当前界面回调 | Verified | `test_parent_session_approval_does_not_carry`；`_isolated_permissions` 新建 `PermissionStore(cwd)` |
| FR-17 子 Agent token 单独记账，全局账单仍归同一会话。Hook 引擎、模型客户端和工作区文件系统继续共享。内部工具走共用 `invoke_tool` | Verified | 执行器把子用量累加到父 `UsageLedger`。独立检查子 Agent 写文件后 `CHILD_WRITE True True wrote`、`CHILD_HOOK True` |
| FR-18 工具过滤按 MCP 直通、全局禁止、自定义额外禁止、后台白名单、定义级黑白名单的顺序缩小工具集 | Verified | `filter.py` 按该顺序过滤。任务清单允许当前仓库的自定义额外禁止层为空 |
| FR-19 所有子 Agent 都不能调用 `Agent` 或 `ask_user` | Verified | `test_child_filters_model_alias_and_explore_git_approval`；独立检查 `CHILD_NO_AGENT True`、`SKILL_NO_AGENT True` |
| FR-20 内置 Explore 排除写文件工具。可调用 `git` 的 `status` / `diff` / `log`，以及 `is_safe_command()` 判定为只读的 `run_command`。这些调用仍走现有审批。不能 `git add` / `git commit`，也不能跑未通过只读判定的命令 | Verified | `test_explore_hides_writes_and_blocks_unsafe_command`。`invoke_tool` 在嵌套 Explore 下拦截非只读 `git` / `run_command`。独立检查 `EXPLORE_GIT_ADD` 和 `EXPLORE_GIT_COMMIT` 均为 `Explore cannot run this git call.`；`git status` 仍按现有只读路径执行。`run_command git status` 的 deny 用例本次通过 |
| FR-21 内置 Plan 排除写文件工具和 `Agent`，只做只读规划 | Verified | `builtins/plan.md` 列出写文件黑名单；`filter.py` 对 `plan` 再去掉 `WRITE_TOOLS` |
| FR-22 内置 `general` 不额外限制工具，但仍受全局禁止约束 | Verified | `builtins/general.md` 没有额外黑名单；独立检查 `general-purpose` 可执行并返回 `gp` |
| FR-23 `permission_mode` 为 `default` 时沿用当前会话。`acceptEdits` 只自动批准列出的写文件工具。`bypassPermissions` 不能绕过 deny、`read`、plan-only 和路径禁写 | Verified | 独立检查 `ACCEPT_EDITS True True []`。`test_bypass_cannot_skip_deny_and_definition_background`。独立检查 Fork 在 deny 下 `FORK_DENY True` |
| FR-24 定义式默认前台同步执行，除非调用时 `run_in_background: true`，或定义里 `background: true` | Verified | 定义式 Explore 的 CLI 和测试都在前台等到摘要。定义级 `background: true` 立即返回后台任务标识 |
| FR-25 子 Agent 工具事件继续加类型前缀，tape 继续标记 `via=subagent` | Verified | CLI 输出含 `explore/list_files`。`test_subagent_marks_via` |
| FR-26 `subagent_type` 留空或未提供时走 Fork，不再默认 `general` | Verified | `test_fork_inherits_parent_and_cannot_recall_agent` |
| FR-27 Fork 深拷贝父对话，给未完成工具调用补占位结果，并注入 `<fork_boilerplate>`。boilerplate 含不能再 Fork、不提问、直接使用工具、限定范围，以及最终报告以 `Scope:` 开头 | Verified | 独立检查 `PLACEHOLDER True`、`BOILER True` |
| FR-28 Fork 子 Agent 不能再 Fork，也不能再开定义式子 Agent。压缩后仍扫描历史中的 `<fork_boilerplate>` | Verified | `test_fork_inherits_parent_and_cannot_recall_agent`；独立检查 `COMPACT_BLOCK True` |
| FR-29 Fork 一律后台运行。使用 `bypassPermissions`，但仍受 Unit 2 的上限约束。完成后用 `<task-notification>` 回传 | Verified | 独立检查 `FORK_START True Background task started`。deny 下 `fork.txt` 未写出 |
| FR-30 Skill `fork` 改走同一套子 Agent 底座，不能再调用 `Agent`。继续遵守规格 09 的参数替换、三种 `context`、上限 20 步、前台同步和结果回写 | Verified | `test_fork_none_hides_main_history_and_returns_assistant`、三种 `context`、不能再开 `Agent`、plan-only 只读和双引擎用例本次通过。`skills/executor.py` 调用 `run_skill_or_hook_agent` / `arun_skill_or_hook_agent`，`FORK_MAX_STEPS == 20` |
| FR-31 Hook `agent` 继续遵守规格 10：不能再开 `Agent`，审批向下传，plan-only 下只读，使用当前主循环模型，上限 15 步。最终文本写入通知队列，不自动插入主对话 | Verified | `test_agent_action_cannot_nest_and_respects_plan_only`；`AGENT_MAX_STEPS == 15`。`hooks/executors.py` 调用 `run_skill_or_hook_agent`。最终文本仍作为 Hook 动作结果返回 |
| FR-32 系统提示词改为引导模型先发现并调用 `Agent`，不再提示 `task` / `explore` | Verified | `SYSTEM_PROMPT` 含 `ToolSearch`、`subagent_type=explore` 和留空 Fork。独立检查 `PROMPT_GUIDE True` |
| FR-33 `run_in_background: true` 时立即返回任务 id，主循环继续 | Verified | `test_background_notification_and_task_list`；独立检查 `BG_START True Background task started` |
| FR-34 前台子 Agent 超过 120 秒后自动转后台，不再按规格 03 直接失败 | Verified | `test_subagent_timeout_returns_failure` 现断言结果含 `background`。`SUBAGENT_TIMEOUT_SECONDS == 120` |
| FR-35 取消当前回仍结束本轮并停止前台子 Agent。三端另外提供与取消分开的切后台操作 | Verified | `test_cancel_stops_foreground_and_background_switch_keeps_running`。独立检查 `CLI_BG True`、`TUI_CTRL_B True`。网页有与 Cancel 分开的 Background 按钮，并 `POST .../background` |
| FR-36 提供 `TaskList`、`TaskGet`、`TaskCreate`、`TaskUpdate`。`/jobs` 仍只管后台 shell | Verified | 独立检查 `TASKLIST True`、`TASKGET True`、`TASKCREATE True`、`TASKUPDATE True`；`JOBS No jobs.` |
| FR-37 后台子 Agent 只能使用规格中的基础工具白名单，不能使用 `Agent` 或 `Task*` | Verified | 独立检查 `BG_ALLOW True`。后台子 Agent 调用 `Agent` 得到 `Unknown tool: Agent` |
| FR-38 后台完成后，下一次模型请求前注入 `<task-notification>`，含结果、耗时和 token，超过 5000 字符截断。交互会话在下一轮开始前注入 | Verified | `test_background_notification_and_task_list`。独立检查 `NOTIFY_FIELDS True`、`NOTIFY_TRUNC True`。图路径和 loop 路径在回合开始及模型请求前调用 `inject_pending_notifications` |
| FR-39 CLI `--once` 等到本轮已启动的后台任务结束、通知写入后再退出 | Verified | `main.py` 在 `--once` 结束前调用 `wait_for_background` 和 `inject_pending_notifications`。独立检查 `ONCE_WAIT True`、`ONCE_WAIT_NOTIFY True` |
| FR-40 内置三类改成包内 Markdown。Explore 上限 30 步、模型 `haiku`。Plan 上限 15 步，结尾列出 3 到 5 个关键路径。`general` 使用 `inherit` | Verified | `test_builtin_limits`；三份内置 Markdown 与 `pyproject.toml` package data |
| FR-41 `MICROCODE_ENABLE_VERIFICATION_AGENT` 为真时加载 `verification`，默认关闭。Verification 默认后台，禁止改项目文件，最后输出规定的 `VERDICT` 行 | Verified | `test_verification_switch`。独立检查 `VERIFY_OFF True`、`VERIFY_ON True`、`VERIFY_ENUM True`、`VERIFY_BG True`、`VERIFY_DONE True` |
| FR-42 Plan 子 Agent 与主会话 `/plan` plan-only 继续分开，互不替换 | Verified | Plan 子 Agent 走 `Agent` + `subagent_type=plan`。`/plan` 仍切换会话 `plan_only`。`tests/test_plan_only.py` 两类用例本次都通过 |
| FR-43 plan-only 下只允许只读 Explore / Plan。拦截 Fork、`general`、Verification 和可写后台任务。Explore / Plan 仍不能跑命令。Skill `fork` 继续只读 | Verified | `test_plan_only_allows_explore_and_blocks_fork`。独立检查 `PLAN_ONLY_PLAN True`、`PLAN_VERIFY True`、`PLAN_EXPLORE_CMD` 被 plan-only 拦住。`test_plan_only_fork_cannot_write_or_run_commands` |
| FR-44 CLI `--once`、TUI、网页对同一条定义式 `Agent` 调用给出同类摘要。图路径和 loop 路径都接入 `Agent`、定义加载和后台通知 | Verified | CLI 输出 `Explore summary`。`test_tui_defined_agent_returns_summary`、`test_web_defined_agent_returns_summary`、`test_defined_agent_matches_on_graph_and_loop` |
| FR-45 `README.md` 说明 `Agent`、定义目录、延迟加载、Fork、后台任务和 Verification 开关。`docs/design.md` 补上子 Agent 不能再开 `Agent`，以及 plan-only 下只放行只读预定义类型 | Verified | 两份文档本次已核对 |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、默认 LangGraph 路径和现有 session JSON。子 Agent 主路径集中在 `microcode/agents/`。Skill `fork` 和 Hook `agent` 已改接到该模块 |
| 测试模式 | Verified | 新测试在 `tests/test_agents.py`；用户级目录用 `MICROCODE_HOME`；定义式、Fork 和后台任务用脚本模型或 `--mock`；不调用真实模型 |
| 质量门 | Verified | 全量 `pytest`：772 passed。`web` 下 `npm run build` 成功 |
| 文档 | Verified | 规格、任务、审计和本验证报告都在。`README.md` 和 `docs/design.md` 已更新 |
| 依赖 | Verified | 继续使用已有 PyYAML，没有新增第三方依赖。内置 Markdown 写入 package data |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_agents.py tests/test_mcp_alignment.py tests/test_permission_alignment.py -q` | Verified | 68 passed in 20.24s |
| 1.0 | 项目覆盖、坏定义跳过、`Agent` 入口、延迟发现、动态类型、禁写 Agent 目录 | Verified | 对应用例本次通过。发现后的 schema 含动态 `enum` |
| 2.0 | `pytest tests/test_agents.py tests/test_hooks.py tests/test_turn_tape.py -q` | Verified | 49 passed in 8.53s |
| 2.0 | 空白对话、Explore 过滤、独立审批、模型别名、子 Agent 写文件触发 Hook、tape 标记 | Verified | 对应用例本次通过。子 Agent 写文件的 Hook 另做独立检查 |
| 3.0 | `pytest tests/test_agents.py tests/test_command_skills.py tests/test_hooks.py -q` | Verified | 57 passed in 10.32s |
| 3.0 | Fork 继承父对话、不能再开 `Agent`、Skill `fork` 与 Hook `agent` 的规格 09 / 10 行为 | Verified | 对应用例本次通过。Skill / Hook 已改接新底座 |
| 4.0 | `pytest tests/test_agents.py tests/test_plan_only.py tests/test_tool_timeout.py tests/test_web_commands.py tests/test_tui.py tests/test_command_skills.py tests/test_hooks.py tests/test_tool_contract.py -q` | Verified | 125 passed in 17.66s |
| 4.0 | 后台立即返回、120 秒转后台、取消与切后台分开、通知、Verification、plan-only、双引擎 | Verified | 对应用例本次通过 |
| 4.0 | TUI 和网页执行同一条定义式 `Agent` 调用 | Verified | `test_tui_defined_agent_returns_summary`、`test_web_defined_agent_returns_summary` 本次通过 |
| 4.0 | CLI `--mock --once` 先发现 `Agent` 再调用 Explore | Verified | 退出码 0。输出含 `ToolSearch`、带 `enum` 的 `Agent` schema、`explore/list_files` 和 `Explore summary` |
| 4.0 | 权限、取消、超时、plan-only、MCP、压缩和 Skill 回归 | Verified | 176 passed in 31.10s |
| 4.0 | 全量 pytest | Verified | 772 passed in 149.12s |
| 4.0 | 网页三栏布局 | Verified | `App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane`。Background 按钮加在现有回合控件旁 |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| LOW | `microcode/tools/task.py` 和 `microcode/tools/explore.py` 还留在仓库里，只是不再注册。 | 不影响当前工具表，但旧入口文件还在。 | 确认没有引用后可删掉这两个旧文件。 |
| LOW | 任务清单把 `microcode/model/config.py` 列为别名读取位置，实际别名在 `microcode/agents/executor.py` 的 `_select_model`。 | 文件清单和实现位置不完全重合。 | 如需清单一致，可改任务说明。 |
| LOW | 任务 4.0 的 CLI 证明写成 `python -m microcode`。该入口不能运行。本次改用 `.\.venv\Scripts\microcode.exe`。 | 证明命令原文不能直接复跑。 | 把任务清单里的 CLI 入口改成仓库现用命令。 |
| LOW | `tests/test_tool_timeout.py` 仍保留 `test_subagent_timeout_returns_failure` 这个名字，以及 `Agent timed out after 120 seconds.` 这条旧断言。实际超时已经改成转后台。 | 测试名和旧超时文案容易让人以为 120 秒仍直接失败。 | 可把用例名和文案改成转后台。 |
| LOW | 规划期 Relevant Files 没有列出后来改动的 `microcode/agent/cancel.py`、`tests/test_lc_graph.py`、`tests/test_external_cancel.py` 和 `tests/test_web_async_turns.py`。 | 文件清单和实际改动不完全重合。网页回合现已通过 `create_default_tool_registry(app.state.cwd)` 接到 `Agent`。 | 合并前如需清单一致，可补上实际改动文件。 |
| LOW | `filter.py` 里的 `_ExploreCommandTool` 没有挂到子注册表。Explore 的只读命令限制由 `invoke_tool` 执行。子 Agent 生产路径走图路径的 `invoke_tool`。 | 不影响规格要求的 Explore 命令限制。直接 `registry.execute` 会绕过这层检查。 | 如需两处入口一致，可把包装接到子注册表。 |
| LOW | 工作区仍有未跟踪的 `.cursor/`、`evaluation/reports/` 和 `mcp-server.pid`。它们不是本规格实现文件。本验证报告也还没有提交。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 11。验证报告需要入库时再提交。 |
| LOW | 本机技能目录缺少 Phase 4 参考文件。本次改按仓库既有验证报告格式执行。 | 验证步骤没有对照那份缺失模板逐条勾选。 | 不影响本次对规格 11 的功能复核结论。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 11 的核心改动都能映射到本规格任务，不构成 GATE D1。覆盖矩阵没有 Unknown 或 Partial，所以总体结果是 PASS。证明过程没有发现真实密钥、令牌或密码。上次验证中的动态 `subagent_type` 可选值缺口，以及 Skill `fork` / Hook `agent` 未改接新底座的缺口，本次都已复核关闭。非目标保持成立：工具表只有 `Agent`，不做 Worktree 和团队路径，不做插件级 Agent，子 Agent 内部继续走图路径，不新建按 Agent 划分的文件缓存，`/jobs` 仍只管后台 shell，工作区没有 `.mewcode/`，网页仍是三栏布局。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`74509a1`  
对照基线：`74509a1`  
工作区：规格 11 的实现、规格文档和本验证报告尚未提交。`.cursor/`、`evaluation/reports/` 和 `mcp-server.pid` 不在提交范围内。

本次按工作区相对 `74509a1` 的改动做映射。

### 规格 11 直接改动的文件

核心实现：

```text
microcode/agents/__init__.py
microcode/agents/models.py
microcode/agents/parser.py
microcode/agents/loader.py
microcode/agents/filter.py
microcode/agents/fork.py
microcode/agents/tasks.py
microcode/agents/runtime.py
microcode/agents/executor.py
microcode/agents/builtins/explore.md
microcode/agents/builtins/plan.md
microcode/agents/builtins/general.md
microcode/agents/builtins/verification.md
microcode/tools/agent_tool.py
microcode/tools/task_tools.py
microcode/tools/__init__.py
microcode/tools/registry.py
microcode/tools/tool_search.py
microcode/agent/cancel.py
microcode/agent/graph.py
microcode/agent/loop.py
microcode/agent/prompt.py
microcode/app/main.py
microcode/app/repl.py
microcode/commands/builtins.py
microcode/hooks/executors.py
microcode/hooks/invoke.py
microcode/model/mock.py
microcode/server/app.py
microcode/server/turns.py
microcode/skills/executor.py
microcode/tui/app.py
microcode/tui/keys.py
microcode/tui/state.py
microcode/workspace/edit.py
microcode/workspace/mcp.py
microcode/workspace/mcp_catalog.py
web/src/App.jsx
.gitignore
pyproject.toml
README.md
docs/design.md
```

本规格测试与支持文件：

```text
tests/test_agents.py
tests/test_command_skills.py
tests/test_explore.py
tests/test_external_cancel.py
tests/test_hooks.py
tests/test_lc_graph.py
tests/test_mcp_alignment.py
tests/test_permission_alignment.py
tests/test_plan_only.py
tests/test_task.py
tests/test_tool_contract.py
tests/test_tool_timeout.py
tests/test_tui.py
tests/test_turn_tape.py
tests/test_web_async_turns.py
tests/test_web_commands.py
docs/subagent-alignment-checklist.md
docs/specs/11-spec-subagent-alignment/**
```

### 独立复跑的证明命令

```text
pytest tests/test_agents.py tests/test_mcp_alignment.py tests/test_permission_alignment.py -q
68 passed in 20.24s

pytest tests/test_agents.py tests/test_hooks.py tests/test_turn_tape.py -q
49 passed in 8.53s

pytest tests/test_agents.py tests/test_command_skills.py tests/test_hooks.py -q
57 passed in 10.32s

pytest tests/test_agents.py tests/test_plan_only.py tests/test_tool_timeout.py tests/test_web_commands.py tests/test_tui.py tests/test_command_skills.py tests/test_hooks.py tests/test_tool_contract.py -q
125 passed in 17.66s

pytest tests/test_permission_alignment.py tests/test_permissions.py tests/test_permission_rules.py tests/test_turn_cancel.py tests/test_external_cancel.py tests/test_tool_timeout.py tests/test_plan_only.py tests/test_mcp.py tests/test_mcp_alignment.py tests/test_context_alignment.py tests/test_compact.py tests/test_command_skills.py -q
176 passed in 31.10s

pytest -q
772 passed in 149.12s (0:02:29)
```

独立检查：

```text
MISSING_DIR_OK True
SKIP_NO_DESC True
HOME True
DEFAULT_MAX True
INHERIT_CASE True
ALIAS True
PROMPT_AGENT True
PROMPT_GUIDE True
LIST_HIDDEN True
HIDDEN_MSG Agent is not discovered
SCHEMA True
DYNAMIC_ENUM ['explore', 'general', 'plan', 'rev2', 'reviewer']
ENUM_HAS_CUSTOM True
SEARCH_HAS_ENUM True
MCP_CHILD True
CHILD_NO_AGENT True
BG_ALLOW True
SKILL_NO_AGENT True
PLACEHOLDER True
BOILER True
COMPACT_BLOCK True
NOTIFY_FIELDS True
NOTIFY_TRUNC True
VERIFY_OFF True
VERIFY_ON True
VERIFY_ENUM True
VERIFY_BG True
VERIFY_DONE True
PLAN_VERIFY True
MODEL_INHERIT True
HAIKU_FALLBACK True
CALL_INHERIT True
CLI_BG True
TUI_CTRL_B True
JOBS No jobs.
GENERAL_PURPOSE True gp
BG_START True
TASKLIST True
BG_NO_AGENT True Unknown tool: Agent
TASKGET True
TASKCREATE True
TASKUPDATE True
ENUM_REFRESH True
ACCEPT_EDITS True True []
PLAN_ONLY_PLAN True
FORK_START True
FORK_DENY True
PLAN_EXPLORE_CMD blocked
CHILD_WRITE True
CHILD_HOOK True
EXPLORE_GIT_ADD blocked
EXPLORE_GIT_COMMIT blocked
ONCE_WAIT True
ONCE_WAIT_NOTIFY True
SKILL_USES_AGENTS True
HOOK_USES_AGENTS True
SKILL_DIRECT_GRAPH False
HOOK_DIRECT_GRAPH False
MOCK_TASK list_files
MOCK_EXPLORE list_files
MEWCODE False
FORK_MAX 20
HOOK_MAX 15
```

CLI：

```text
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "discover-agent explore look around"
CLI_EXIT 0
→ tool ToolSearch {'query': 'select:Agent'}
ToolSearch 结果含 Agent，schema 中 subagent_type.enum 为 ["explore", "general", "plan"]
→ tool Agent {'description': 'look around', 'prompt': 'look around', 'subagent_type': 'explore'}
→ tool explore/list_files {}
Explore summary:
file notes.txt
```

网页构建：

```text
cd web
npm run build
✓ 17 modules transformed.
✓ built in 177ms
```

### 文件检查

- 四个父任务均为 `[x]`。
- 本规格没有另写独立证明文件。任务清单中的证明命令本次都已复跑。
- 证明输出中未发现 API key、token 或 password。
- 临时目录和 `MICROCODE_HOME` 都指向系统临时路径。
- 工作区没有 `.mewcode/`。
- 网页仍是三栏布局。

**验证完成时间：** 2026-12-26 7:20 PM UTC+8  
**验证执行者：** Grok 4.7
