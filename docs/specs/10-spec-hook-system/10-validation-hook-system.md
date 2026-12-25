# 10-validation-hook-system.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。四个演示单元的功能需求本次全部复核通过。上次验证中 CLI `--once`、TUI `/exit` 和网页关闭缺少 `session_end`，以及 TUI `/exit` 不触发 `command_execute`，本次都已复核关闭。
- **关键指标：**
  - 功能需求已验证：45/45（100%）
  - 证明材料可用：任务清单中的证明命令本次全部复跑通过；部分计数因后续补测而高于旧证明
  - 变更文件与预期：规格 10 的核心改动在 `microcode/hooks/`、loop / 图路径、会话、CLI、TUI、网页和 `/hooks`

本次验证在提交 `e151f4d` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI 拒绝与 `session_start` 注入、TUI `/hooks` 与 `/exit`、网页关闭，以及全量 `pytest`。三层 `hooks.yaml` 追加合并。`pre_tool_use` 拒绝后文件不落盘。`session_start` 提示进入 system prompt，不写会话历史。权限 deny 和 plan-only 仍先于 Hook 拦截。CLI `--once` 退出时先触发 `session_end`，再触发 `shutdown`。TUI 输入 `/exit` 会走 `apply_local_command`，因此同时触发 `command_execute` 和 `session_end`。REPL `/exit` 或 TUI `/exit` 之后再 `shutdown`，`session_end` 仍只触发一次。

技能目录里没有 Phase 4 参考文件。本次按本仓库规格 01 至 09 的验证报告格式执行：独立复跑证明、按功能需求建覆盖矩阵、记录 git 状态，并写出通过或失败结论。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 新增 `microcode/hooks/`，至少拆出事件、模型、条件、执行器、加载和引擎；循环、工具入口、会话切换和斜杠命令通过该模块触发 Hook | Verified | 目录含 `events.py`、`models.py`、`conditions.py`、`executors.py`、`loader.py`、`engine.py`、`runtime.py`、`invoke.py`；loop / 图路径调用 `invoke_tool` 和 `fire` |
| FR-2 从用户级、项目级、本地级三处读取并追加合并；设置 `MICROCODE_HOME` 时用户文件走 `$MICROCODE_HOME/hooks.yaml` | Verified | `test_three_layers_merge_and_later_id_wins`；独立检查 `HOME True` |
| FR-3 三份规则同时生效；同名 `id` 后层覆盖；文件不存在视为该层没有 Hook | Verified | 同上测试；独立检查同名 `shared` 最终来源为 `local`，消息为 `from-local` |
| FR-4 规则必须有 `id`、`event`、`action`；`if` 可省略；动作只能是 `command` / `prompt` / `http` / `agent`，并校验对应必填字段 | Verified | `loader.py` 校验；`test_invalid_rules_are_skipped_and_valid_rules_remain` |
| FR-5 `reject` 只能用于 `pre_tool_use`；`async` 不能用于 `pre_tool_use`；`timeout` 默认 30，正整数，上限 120 | Verified | `test_invalid_rules_are_skipped_and_valid_rules_remain`；`loader.py` 把 timeout 截到 120 |
| FR-6 事件名必须是规格列出的 15 个之一 | Verified | `events.py` 的 `VALID_EVENTS`；非法事件被跳过 |
| FR-7 条件加载时预解析；支持 `==` `!=` `=~` `~=`；`&&` 与 `||` 不能混用；正则可写成 `/pattern/` | Verified | `conditions.py`；混用条件被跳过 |
| FR-8 单条非法规则跳过并提示，提示含路径和 `id`；整份 YAML 无法解析时该文件视为空；其他规则继续加载 | Verified | `test_invalid_rules_are_skipped_and_valid_rules_remain`；`/hooks` 输出含 `Skipped:` |
| FR-9 `.gitignore` 继续忽略 `.microcode/*`，并放行 `.microcode/hooks.yaml`；`hooks.local.yaml` 保持忽略 | Verified | `.gitignore` 含 `!.microcode/hooks.yaml`，没有放行 `hooks.local.yaml` |
| FR-10 内置写文件工具不能改写 `.microcode/hooks.yaml` 和 `.microcode/hooks.local.yaml` | Verified | `test_write_tools_cannot_change_hook_files` |
| FR-11 `/hooks` 列出 `id`、事件、来源和来源文件及跳过原因；来源只用 `user` / `project` / `local`；固定空列表、用法和 reload 措辞；`/help` 说明为 `List, inspect, or reload hooks`；CLI、TUI、网页都能执行 | Verified | `test_hooks_command_lists_and_reloads`；独立检查 CLI 与 TUI `/hooks` 列出 `shared`；`test_web_hooks_command_lists_same_ids_as_cli`；网页独立创建会话后 `/hooks` 回合返回 202 |
| FR-12 每轮模型回合开始前，以及执行 `/hooks` 前，检查三份文件是否变化并重新加载 | Verified | `get_runtime` 比较 mtime；`/hooks` 调用 `reload_hooks`；`/hooks reload` 后新增规则出现 |
| FR-13 条件字段支持 `tool`、`event`、`args.xxx`、`command`；未知字段当空字符串；非法正则该叶子为假；glob 支持 `*` `?` `**`；路径把 `\` 归一成 `/` | Verified | `test_conditions_match_tools_globs_and_windows_paths`；独立检查未知字段为真、非法正则该叶子为假 |
| FR-14 模板支持 `$EVENT` `$TOOL_NAME` `$FILE_PATH` `$MESSAGE` `$ERROR` `$TOOL_ARGS.xxx` `$COMMAND`；`$FILE_PATH` 优先 `args.path`；缺失变量为空 | Verified | `test_templates_expand_and_missing_vars_are_empty`；`fire` 用 `args.path` 填 `$FILE_PATH` |
| FR-15 引擎按合并后列表顺序匹配：事件名、`once`、条件；匹配规则按该顺序执行 | Verified | `engine.find_matching` 按 `self.hooks` 顺序过滤 |
| FR-16 `prompt` 进入提示队列，下一次 `model.next` 前以 `<hook-notification>` 追加到 system prompt；不新增 `role=system`，不写会话历史 | Verified | `test_session_start_prompt_enters_system_not_history`；`test_messages_with_hook_prompts_does_not_add_system_role` |
| FR-17 `session_start` 在新建、`--resume`、`/session resume` 之后触发；`once` 在同一会话只注入一次；恢复后不再注入；新会话重新计算 | Verified | `test_session_start_prompt_enters_system_not_history`；`main.py`、`repl.py`、网页创建会话调用 `start_session_hooks` |
| FR-18 `startup` 在 CLI、TUI、网页服务装配后触发；`startup` 的 `once` 按进程计算 | Verified | `main.py` 与网页 lifespan 调用 `start_process_hooks`；`find_matching` 对 `startup` 使用 `process_once_ids` |
| FR-19 除 `pre_tool_use` 拒绝外，Hook 失败只记执行记录，不中断回合，不改变工具成败，不改写助手回复 | Verified | `test_failed_hook_does_not_stop_turn_and_tape_records_id` |
| FR-20 每条 Hook 执行后向 tape 追加一行，含 `id`、事件、成败、是否拒绝和耗时；tape 关闭或写盘失败时忽略 | Verified | `tape.record_hook`；失败与拒绝用例在打开 tape 后能按 `id` 看到记录 |
| FR-21 当场提示走各端已有通道：CLI stderr，TUI 和网页事件流 | Verified | CLI `_print_event`、TUI `on_event`、网页 `_emit_agent_event` 处理 `type=="hook"`；引擎在有 `on_event` 时不把通知只写 stderr |
| FR-22 通知只记账、只发给当前界面，不等待 `async` Hook，不把通知写入 messages | Verified | `_emit` 立即写 tape 和界面；`async` 走后台线程；`test_async_hook_does_not_block_turn` |
| FR-23 图路径并行只读工具时，引擎保护 `once` 标记和队列 | Verified | `HookEngine` 用 `RLock` 保护匹配、`once` 标记和提示队列；图路径并行工具走同一引擎 |
| FR-24 loop、图路径、`task` / `explore` 和 Skill `fork` 的工具走同一个调用入口 | Verified | `loop.py`、`graph.py` 调用 `invoke_tool`；`task` 与 `fork` 通过 `run_agent_turn` / `run_graph_turn` 进入同一入口 |
| FR-25 工具顺序为未知工具、plan-only / read、`pre_tool_use`、审批、执行、`post_tool_use`、成功写文件后的 `file_change`；deny 已拦截时不再跑 Hook | Verified | `invoke.py` 先处理未知工具、plan-only、read 和 deny，再 `reject_tool`；deny / plan-only 测试中标记文件未写出 |
| FR-26 `pre_tool_use` 同步执行；`reject` 后返回固定措辞，后面的 Hook 不再跑，工具不执行 | Verified | `loader.py` 禁止 `pre_tool_use` 使用 `async`；拒绝测试与 CLI 输出含 `Hook 'no-vendor' rejected write_file: vendor is frozen`；独立检查空原因措辞为 `Hook 'x' rejected write_file` |
| FR-27 Hook 拒绝不得改写 deny、用户点 No、`--yes` 或只读模式的现有结果，也不能把拒绝改成允许 | Verified | deny 测试文件未改；`test_unrejected_write_still_asks_and_user_no_keeps_file`；`invoke_tool` 只追加失败结果 |
| FR-28 权限 deny 或 plan-only 已拦住的调用，不再跑 `pre_tool_use`，也不弹出审批 | Verified | `test_deny_and_plan_only_skip_pre_tool_hooks` |
| FR-29 `permission_request` 在即将向用户要写文件或跑命令审批时触发，不能代替用户决定 | Verified | `ToolContext.approve` 和 `revise_write` 在询问前 `fire("permission_request")` |
| FR-30 `post_tool_use` 在工具返回后触发；`file_change` 只在列出的写文件工具成功落盘后触发 | Verified | `test_successful_write_fires_post_and_file_change_failed_write_does_not` |
| FR-31 `command` 在工作区根目录执行，合并 stdout/stderr，用退出码判断成败；超时结束进程并等待；模板值按 shell 引用；不弹模型审批窗 | Verified | `execute_command` 使用 `cwd`、超时杀进程树并 `communicate`；`test_command_timeout_and_quoted_file_path` |
| FR-32 `http` 默认 POST，展开 URL / body / header，必要时补 `Content-Type`，响应截到 500 字符；非 2xx 记失败但不中断；不卡住图路径事件循环 | Verified | `execute_http`；有事件循环时改到线程执行；`test_http_hook_uses_injected_client` |
| FR-33 `async: true` 的非 `pre_tool_use` 规则在后台执行，主流程不等待 | Verified | `test_async_hook_does_not_block_turn` |
| FR-34 `turn_start` 在用户消息进入模型回合前触发；本地斜杠命令不触发 `turn_start`；`turn_end` 在最终回复、步数上限、中断或报错后触发 | Verified | `test_turn_events_and_local_hooks_command`；loop / 图路径在 `finally` 中 `fire("turn_end")` |
| FR-35 `pre_send` 在每次 `model.next` 前触发，`post_receive` 在每次收到响应后触发 | Verified | 同上测试；loop 与图路径都调用这两次 `fire` |
| FR-36 `compact` 在自动压缩、溢出重试或 `/compact` 实际改写消息后触发 | Verified | `test_compact_command_fires_compact`；loop / 图路径在 `report.compacted` 后 `fire("compact")` |
| FR-37 `error` 在模型失败、工具抛错或其他回合级错误时触发 | Verified | loop / 图路径在模型异常处 `fire("error")`；图路径在 `invoke_tool` 抛错时 `fire("error")`。工具多数失败被 `execute` 收成失败结果，随后走 `post_tool_use` |
| FR-38 `command_execute` 在本地斜杠命令或工具快捷方式被识别并执行时触发；`$COMMAND` 不含 `/` | Verified | REPL `/hooks` 和 TUI `/hooks` 能触发；TUI `/exit` 现走 `apply_local_command`，独立检查 `TUI_EXIT_CMD True`、`REPL_EXIT_CMD True`；快捷方式按不含 `/` 的命令名触发 |
| FR-39 `session_end` 在切换会话、删除当前会话、进程退出前结束当前会话时触发；`shutdown` 在 CLI / TUI 退出或网页服务关闭前触发 | Verified | REPL `/clear`、`/session resume`、删除当前会话和 `/exit` 会 `end_session_hooks`；`shutdown_hooks` 先结束仍打开的会话再 `fire("shutdown")`。独立检查：CLI `--once` 后 `ONCE_SESSION_END True`、`ONCE_SHUTDOWN True`；TUI `/exit` 后 `TUI_EXIT_END True`；网页关闭后 `WEB_SESSION_END end`、`WEB_SHUTDOWN shut`。TUI `/exit` 或 REPL `/exit` 后再 `shutdown`，`session_end` 标记仍为单次 `E` |
| FR-40 `agent` 启动现有嵌套子 Agent，不能再调用 `task` / `explore`；审批向下传；plan-only 只读；使用当前模型；上限 15 步；最终文本进通知队列 | Verified | `create_fork_tool_registry`；`AGENT_MAX_STEPS == 15`；`test_agent_action_cannot_nest_and_respects_plan_only`；最终文本写入 prompt 队列 |
| FR-41 子 Agent 内部工具继续走共用入口，不能绕过项目 Hook | Verified | 子 Agent 走 `run_agent_turn` / `run_graph_turn`，二者调用 `invoke_tool` |
| FR-42 CLI `--once`、TUI、网页对同一份配置给出同类结果：`session_start` 能注入，拒绝能拦住工具，`/hooks` 能列出规则 | Verified | CLI 注入与拒绝证明；TUI `/hooks` 列出规则；网页 `/hooks` 与 `session_start` 测试 |
| FR-43 图路径和 loop 路径都触发 `pre_send`、`post_receive`、`pre_tool_use`、`post_tool_use` 和 `compact` | Verified | 两条路径都调用这些 `fire`；拒绝测试在 `graph` 和 `loop` 下都通过 |
| FR-44 现有权限、取消、超时、MCP 审批、plan-only、Skill `inline` / `fork` 和规格 07 压缩不因 Hook 放宽或收紧 | Verified | 指定回归 175 passed；全量 752 passed |
| FR-45 `README.md` 说明三份 Hook 文件、追加合并、`/hooks` 和 `pre_tool_use` 拒绝；`docs/design.md` 写明 Hook 只能追加拒绝，不能代替审批 | Verified | 两份文档本次已核对 |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、默认 LangGraph 路径和现有 session JSON。Hook 集中在 `microcode/hooks/` |
| 测试模式 | Verified | 新测试在 `tests/test_hooks.py` 和 `tests/test_web_commands.py`；用户级目录用 `MICROCODE_HOME`；HTTP 用替换请求函数；不调用真实模型 |
| 质量门 | Verified | 全量 `pytest`：752 passed。`web` 下 `npm run build` 成功 |
| 文档 | Verified | 规格、任务、审计、四份证明和本验证报告都在。`README.md` 和 `docs/design.md` 已更新。退出事件本次按规格复核通过 |
| 依赖 | Verified | 继续使用已有 PyYAML，没有新增第三方依赖 |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_hooks.py -q` | Verified | 23 passed |
| 1.0 | 三层合并、坏规则跳过、`/hooks`、禁写配置 | Verified | 对应用例本次通过 |
| 2.0 | 条件、glob、Windows 路径、模板 | Verified | 对应用例本次通过 |
| 2.0 | `session_start` 注入、`once`、失败后回合继续、tape 记录 | Verified | 对应用例本次通过 |
| 3.0 | 拒绝后不落盘、deny / plan-only 优先、双引擎同类结果 | Verified | 对应用例本次通过 |
| 3.0 | 成功写文件触发 `post_tool_use` 和 `file_change`；失败写文件不触发 `file_change` | Verified | 对应用例本次通过 |
| 3.0 | CLI `--mock --once` 拒绝 `vendor/**` | Verified | 退出码 0；`vendor/a.py` 不存在；输出含拒绝原因 |
| 4.0 | 回合事件、`/hooks` 的 `command_execute`、`/compact`、`agent` 限制 | Verified | 对应用例本次通过。TUI `/exit` 的 `command_execute` 另做独立检查 |
| 4.0 | 网页 `/hooks` 与 CLI 列出相同 `id`；网页 `session_start` 进入 system prompt | Verified | `tests/test_web_commands.py` 对应用例本次通过 |
| 4.0 | CLI `--mock --once` 后 system prompt 含 `<hook-notification>` | Verified | 捕获到的 system prompt 含该标记和 `read README first` |
| 4.0 | CLI `--once` 与 TUI `/exit` 触发 `session_end` | Verified | 新增用例本次通过；独立检查同样看到退出标记 |
| 4.0 | 权限、取消、超时、plan-only、MCP、压缩和 Skill 回归 | Verified | 175 passed |
| 4.0 | 全量 pytest | Verified | 752 passed in 142.72s |
| 4.0 | 网页三栏布局 | Verified | `App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane`；本规格未改 `web/` |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| LOW | 规划期 Relevant Files 没有列出后来改动的 `microcode/app/shortcuts.py`、`microcode/agent/tape.py`、`microcode/tui/app.py`、`microcode/server/app.py`、`microcode/server/turns.py`、`tests/conftest.py`、`tests/test_tui.py`。 | 文件清单和实际改动不完全重合，但不妨碍需求复核。 | 合并前如需清单一致，可把这些文件补进任务说明。 |
| LOW | 四份任务证明仍写着实现当时的 `21 passed`、`38 passed`、`749 passed`。本次复跑分别是 `23 passed`、`41 passed`、`752 passed`。 | 证明命令仍通过，只是旧计数没有跟着补测更新。 | 若要证明文件和当前计数一致，可在文档修订时改这些数字。 |
| LOW | 工作区仍有未跟踪的 `.cursor/`、`evaluation/reports/` 和 `mcp-server.pid`。它们不是本规格实现文件。本验证报告也还没有提交。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 10。验证报告需要入库时再提交。 |
| LOW | `graph.py` 仍保留未再调用的 `_invoke_tool_node`。当前串行和并行工具路径已经改走 `invoke_tool`。 | 不影响现网路径，但留下一段旧入口。 | 可在后续清理中删掉这段死代码。 |
| LOW | 本机技能目录缺少 Phase 4 参考文件。本次改按仓库既有验证报告格式执行。 | 验证步骤没有对照那份缺失模板逐条勾选。 | 不影响本次对规格 10 的功能复核结论。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 10 的核心改动都能映射到本规格任务，不构成 GATE D1。覆盖矩阵没有 Unknown。证明文件中没有发现真实密钥、令牌或密码。上次验证中的 `session_end` 进程退出缺口和 TUI `/exit` 缺口本次都已复核关闭。非目标保持成立：无 `.mewcode/`，Hook 不写进 `permissions.yaml`，不修改工具参数，不代替审批，不监视用户编辑器改动，不做 Hook 市场，不把 `once` 做成跨项目开关，不改网页三栏布局，不做单独的网页 Hook 面板。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`e151f4d`  
对照基线：`c3a24d4`  
工作区：规格 10 的实现已提交。本验证报告尚未提交。`.cursor/`、`evaluation/reports/` 和 `mcp-server.pid` 不在提交范围内。

本次按 `c3a24d4...HEAD` 的改动做映射。

### 规格 10 直接改动的文件

核心实现：

```text
microcode/hooks/__init__.py
microcode/hooks/events.py
microcode/hooks/models.py
microcode/hooks/conditions.py
microcode/hooks/loader.py
microcode/hooks/executors.py
microcode/hooks/engine.py
microcode/hooks/runtime.py
microcode/hooks/invoke.py
microcode/agent/loop.py
microcode/agent/graph.py
microcode/agent/tape.py
microcode/app/repl.py
microcode/app/main.py
microcode/app/shortcuts.py
microcode/commands/builtins.py
microcode/session/store.py
microcode/tools/registry.py
microcode/tui/app.py
microcode/server/app.py
microcode/server/turns.py
microcode/workspace/edit.py
.gitignore
README.md
docs/design.md
```

本规格测试与支持文件：

```text
tests/conftest.py
tests/test_hooks.py
tests/test_tui.py
tests/test_web_commands.py
docs/hook-system-design.md
docs/specs/10-spec-hook-system/**
```

### 独立复跑的证明命令

```text
pytest tests/test_hooks.py -q
23 passed in 7.98s

pytest tests/test_hooks.py tests/test_web_commands.py -q
41 passed in 8.59s

pytest tests/test_permission_alignment.py tests/test_permissions.py tests/test_permission_rules.py tests/test_turn_cancel.py tests/test_external_cancel.py tests/test_tool_timeout.py tests/test_plan_only.py tests/test_mcp.py tests/test_mcp_alignment.py tests/test_context_alignment.py tests/test_compact.py tests/test_command_skills.py -q
175 passed in 30.27s

pytest -q
752 passed in 142.72s (0:02:22)
```

独立检查：

```text
HOME True
MERGE local from-local True
EMPTY_REJECT Hook 'x' rejected write_file
NONEMPTY_REJECT Hook 'x' rejected write_file: no
UNKNOWN_FIELD True
BAD_REGEX False
LIST_SHARED True
USAGE Usage: /hooks  |  /hooks reload
CLI_HOOKS True
TUI_HOOKS True
TUI_EXIT_END True
TUI_EXIT_CMD True
TUI_THEN_SHUT_END E
TUI_THEN_SHUT S
REPL_EXIT_END True
REPL_EXIT_CMD True
REPL_THEN_SHUT_END E
REPL_THEN_SHUT S
WEB_CREATE 201
WEB_SESSION_END end
WEB_SHUTDOWN shut
MEWCODE False
```

CLI：

```text
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --yes --no-tui "/write vendor/a.py::nope"
REJECT_EXIT 0
FILE_EXISTS False
SESSION_END True
SHUTDOWN True
输出含：Hook 'no-vendor' rejected write_file: vendor is frozen

CLI --mock --once 捕获 MockModelAdapter.next：
PROMPT_EXIT 0
HAS_NOTIFICATION True
HAS_MESSAGE True

CLI --mock --once 普通回合后退出：
ONCE_EXIT 0
ONCE_SESSION_END True
ONCE_SHUTDOWN True
```

网页构建：

```text
cd web
npm run build
✓ 17 modules transformed.
✓ built in 132ms
```

### 文件检查

- 四个父任务均为 `[x]`。
- 四份证明文件都存在，并且先写结论再给命令输出。
- 证明文件中未发现 API key、token 或 password。
- 临时目录和 `MICROCODE_HOME` 都指向系统临时路径。
- 工作区没有 `.mewcode/`。
- 网页仍是三栏布局。

**验证完成时间：** 2026-12-25 5:11 PM UTC+8  
**验证执行者：** Grok 4.7
