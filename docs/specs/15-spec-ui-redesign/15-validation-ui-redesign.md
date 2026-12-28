# 15-validation-ui-redesign.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。四个演示单元的 47 条功能需求本次全部复核为 Verified。网页已改为 `nav-pane` / `chat-pane` / `result-pane` 三栏指挥中心，支持拖动分隔条、本地记忆宽度、双击复位和 900px 窄屏三页切换；工具调用改为流式卡片，网页、TUI、CLI 统一状态词；审批改为右栏 Diff 先审、中栏决策、按文件 Edit；左栏接入普通子 Agent 与团队/队员谱系，中栏队员只读，右栏只读查看 Worktree，主仓库文件树和保存边界保持不变。
- **关键指标：**
  - 功能需求已验证：47/47（100%）
  - 证明材料可用：四份任务证明与本次独立复跑全部通过；任务清单四个父任务均为 `[x]`
  - 全量回归：`879 passed in 349.71s (0:05:49)`
  - 网页构建：`npm run build` 成功，`web/package.json` 依赖仍只有 `react` 和 `react-dom`
  - 浏览器核对：在临时工作区启动 mock 网页服务，实测 1280px 三栏宽度 280/600/360px；拖动导航分隔条后变为 360/520/360px，刷新后保持；双击分隔条恢复 280/600/360px；891px 视口出现 Nav / Chat / Result 切换；点击文件在右栏打开编辑器
  - 历史规格 01 到 14 未修改
- **变更文件与预期：** 规格 15 的核心改动集中在 `web/src/App.jsx`、`web/src/App.css`、`web/src/index.css`，以及 `microcode/turn_status.py`、`microcode/review.py`、`microcode/server/lineage.py`、`microcode/server/app.py`、`microcode/server/sessions.py`、`microcode/server/turns.py`、`microcode/session/store.py`、`microcode/session/checkpoint.py`、`microcode/workspace/edit.py`、`microcode/tui/`、`microcode/app/`、`microcode/agents/`、`microcode/teams/`、`microcode/tools/team_tools.py`、`README.md`、`docs/design.md`、相关既有测试和新增 `tests/test_ui_redesign.py`

本次验证在工作区独立复跑了任务 1.0 至 4.0 的证明命令、全量 `pytest`、网页构建、CLI 团队 mock 调用、源码不变量检查，以及浏览器中的拖动、刷新、双击复位、窄屏切换和右栏文件打开。验证过程不改产品代码，只在临时目录创建过验收工作区并在结束后清理。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1.1 页面保持三栏，class 为 `nav-pane`、`chat-pane`、`result-pane`，不再使用 `tree-pane` / `editor-pane` 作为布局标识 | Verified | `tests/test_ui_redesign.py::test_web_layout_uses_new_pane_classes`、`tests/test_mcp_alignment.py`；独立检查 `PANES True OLD_LAYOUT False` |
| FR-1.2 左栏显示当前工作区、会话列表和主仓库文件树；不新增多项目切换和 PR 面板 | Verified | 左栏含 `workspace-label`、Sessions、Files；浏览器在 Nav 页看到临时工作区路径、Sessions、Files 与 `README.md` |
| FR-1.3 会话列表显示由首条用户消息生成的短标题，截到 40 字符，无用户消息时回退会话 id | Verified | `microcode/server/sessions.py`、`tests/test_web_sessions.py`、`test_session_list_renders_short_titles` |
| FR-1.4 中栏保留对话、输入区、斜杠命令补全、plan-only、查看、批准、驳回、会话删除、Background 和 `ask_required` 回答 | Verified | `tests/test_web_commands.py`、`tests/test_web_sessions.py`、`tests/test_web_turns.py`、`test_file_editor_lives_in_result_pane_and_keeps_unsaved_confirm`；套件本次 46 / 71 passed |
| FR-1.5 右栏未审批时可打开主仓库文件并编辑保存；未保存切换仍先确认；保存拒绝路径逃逸和 `.env` | Verified | `microcode/server/app.py` 的 `_protected_write`；`tests/test_web_tree.py`、`test_main_repo_file_roundtrip_still_binds_workspace`；浏览器点击 `README.md` 后右栏编辑器加载内容；独立检查 `ENV_PROTECTED True` |
| FR-1.6 左栏点文件时在右栏打开，不再占用中栏 | Verified | 右栏含 `file-editor-head` 和 `saveWorkspaceFile`；浏览器点击文件后 Result 页出现 `README.md` 编辑器与 Save |
| FR-1.7 左右竖向分隔条可拖动；三栏有最小宽度，中栏吃剩余空间 | Verified | `test_pane_resize_persistence_and_narrow_switch` 校验 280/360 默认值、200/240/320 最小宽度；浏览器拖动导航分隔条后 280/600/360 → 360/520/360 |
| FR-1.8 宽度写入浏览器本地，刷新后保持；双击分隔条恢复默认 | Verified | `microcode.paneWidths` 与 `onDoubleClick={resetWidths}`；浏览器拖动后 `localStorage` 为 `{"nav":360,"result":360}`，刷新后保持，双击后恢复 `{"nav":280,"result":360}` 与 280/600/360 |
| FR-1.9 视口窄于 900px 时三栏可切换为 Nav / Chat / Result 三页，不退回单栏聊天 | Verified | `NARROW_BREAKPOINT = 900`、`mobile-switch`、CSS `max-width: 900px`；浏览器 891px 视口出现 `Nav` / `Chat` / `Result` 按钮且隐藏分隔条 |
| FR-1.10 网页整体为浅色卡通工作台：圆角卡片、厚描边、软阴影、浅底和高饱和点缀；代码和 Diff 保持等宽 | Verified | `test_cartoon_shell_keeps_monospace_and_no_new_frontend_deps` 校验 `--bg: #fff6e8`、`border-radius: 22px`、`ui-monospace`；浏览器 `body` 背景为 `rgb(255, 246, 232)` |
| FR-1.11 卡通外观只使用现有 CSS 和 React/Vite，不新增依赖 | Verified | `web/package.json` 依赖仍为 `react`、`react-dom`；独立检查 `DEPS ['react', 'react-dom']`；`git diff` 无 `web/package.json` / `pyproject.toml` 变更 |
| FR-1.12 网页根布局铺满可用窗口，不再限制为居中窄栏 | Verified | `web/src/index.css` 的 `#root` 为 `width: 100%`，无 `1126px` 限制；`test_pane_resize_persistence_and_narrow_switch` |
| FR-2.1 模型文本增量继续在生成时出现 | Verified | `tests/test_web_turns.py` 流式事件测试；套件本次 71 passed |
| FR-2.2 工具调用显示为结构化卡片，含工具名、状态、关键参数、输出和耗时；`tool_start` 后立刻出现 | Verified | `test_tool_cards_stream_and_unified_status_words_in_source` 校验 `tool-card`、`tool-name`、`tool-status`、`tool-params`、`tool-output`、`tool-duration`；`test_web_turns.py` 覆盖 SSE 工具事件 |
| FR-2.3 关键参数至少覆盖路径、命令、队员名，默认不把整段原始 JSON 作为唯一展示 | Verified | `App.jsx` 工具参数提取字段与源码断言；`test_tool_cards_stream_and_unified_status_words_in_source` |
| FR-2.4 `Bash`、`test_runner` 等 `tool_output` 输出边跑边追加到同一卡片 | Verified | `tests/test_web_turns.py` 校验 `tool_output` 追加；`test_ui_redesign.py` 断言工具卡片输出区 |
| FR-2.5 工具卡片使用 `Running` / `Done` / `Failed` / `Stopped` / `Waiting`，失败卡片默认展开错误 | Verified | `test_tool_cards_stream_and_unified_status_words_in_source`；`microcode/turn_status.py`；任务 2.0 套件通过 |
| FR-2.6 网页运行、等待审批或等待回答时始终可取消，取消后用户可见状态为 `Stopped` | Verified | `tests/test_web_turns.py`、`tests/test_web_decisions.py`；`cancelled` SSE 事件保留，界面显示 `Stopped` |
| FR-2.7 取消不自动 `/undo`；已写入文件仍留在变更结果 | Verified | `tests/test_checkpoint.py`、`tests/test_web_turns.py`；全量回归通过 |
| FR-2.8 会话和回合状态统一为 `Idle` / `Working` / `Waiting` / `Stopped` / `Failed` / `Done`；会话摘要含状态、最新步骤、开始/结束时间、时长和原因；会话行直接显示状态和时长 | Verified | `microcode/turn_status.py`、`microcode/session/store.py`、`microcode/server/sessions.py`；`tests/test_web_sessions.py` |
| FR-2.9 悬停显示完整标题、最新步骤、运行时长；结束后显示结束原因和时间，时长区分不足 1 分钟和超过 1 分钟 | Verified | `formatDuration`、`session-hover-card`、`full_title`、`latest_step`、`finished_at`；`tests/test_ui_redesign.py` 与 `tests/test_web_sessions.py` |
| FR-2.10 左栏、中栏标题、工具卡片、悬停卡片和结束行使用同一套状态词；网页不再以 `cancelled` 作为用户可见结束状态 | Verified | `test_tool_cards_stream_and_unified_status_words_in_source` 断言统一词且不含 `>cancelled<`；任务 2.0 套件通过 |
| FR-2.11 TUI 页脚和结束说明对齐状态词，工具行保留 `ok` / `err` 短标记；TUI 不改成三栏或卡通 | Verified | `tests/test_tui.py`；`microcode/tui/state.py`、`transcript.py`、`app.py`；任务 2.0 / 4.0 套件通过 |
| FR-2.12 CLI 保持布局和过程输出格式，只把取消、失败、完成结束用语改成统一状态词 | Verified | `tests/test_repl.py::test_cli_stop_event_uses_unified_status_words`；CLI `--mock --once --no-tui` 完成路径输出 `[stop] Done`，过程行仍为原有 `→ tool` / `←` 格式 |
| FR-3.1 审批决策保持 Yes / Session / Always / Edit / No；命令审批没有 Edit 正文 | Verified | `tests/test_web_decisions.py`；`App.jsx` 在 `pending.proposed !== undefined` 时才显示 Edit；任务 3.0 套件 125 passed |
| FR-3.2 `ask` 下写文件、批量改文件和未放行命令仍审批；`yes`、白名单、已记住 allow、Hook 拒绝不弹审批 | Verified | `tests/test_web_decisions.py::test_yes_mode_whitelist_remembered_allow_and_hook_reject_skip_approval`、`tests/test_hooks.py` |
| FR-3.3 `read`、plan-only、deny、黑名单和路径沙箱继续有效 | Verified | `tests/test_plan_only.py`、`tests/test_permission_alignment.py`、`tests/test_web_tree.py`、`tests/test_web_decisions.py::test_read_mode_and_deny_rules_never_prompt_web_write` |
| FR-3.4 写文件或批量改文件审批时右栏先按文件展示 Diff 和原因；中栏只留决策按钮和取消 | Verified | `test_diff_first_approval_and_grouped_changes_in_source` 校验 `approval-review`、`approval-diff`、`approval-reason`、`decision-panel`、`Review changes`；`tests/test_web_decisions.py` 校验真实事件载荷 |
| FR-3.5 “改了什么”含路径、动作和 Diff；“为什么改”优先工具摘要，否则使用当前用户请求短摘录，不编造理由 | Verified | `microcode/review.py`、`microcode/server/turns.py::_approval_payload`；`test_write_approval_event_carries_diff_action_and_reason`、`test_write_reason_falls_back_to_user_request_excerpt` |
| FR-3.6 会话变更结果按新增 / 修改 / 删除分组，可展开 Diff，保留 `+/-` 计数，基准仍是首次快照到当前内容 | Verified | `microcode/server/app.py` 返回 `files` 与 `groups`；`test_session_changes_group_added_modified_deleted_with_diffs`；`App.jsx` 有 `CHANGE_GROUP_ORDER`、`Show diff`、`toggleFileDiff` |
| FR-3.7 按文件审阅；不做 hunk 级接受、拒绝或回滚 | Verified | `test_diff_first_approval_and_grouped_changes_in_source`；`tests/test_web_decisions.py`；源码无 hunk 级操作入口 |
| FR-3.8 点 Edit 右栏从 Diff 切到可编辑正文；中栏保留确认写入和返回；确认前不落盘，确认后写入修改后的正文 | Verified | `APPROVAL_DELAY_MS` 相邻的 Edit 流程、`approval-edit-area`、`Confirm write`、`Back`；`test_edit_request_does_not_write_until_confirmed_and_writes_edited_text` |
| FR-3.9 网页审批按钮在面板出现后 200ms 才可点；TUI 审批条留底部，显式按键不加延迟 | Verified | 独立检查 `APPROVAL_DELAY_200 True`；`disabled={!approvalReady}` 与 `setTimeout(..., 200)`；`tests/test_tui.py::test_tui_approval_summary_has_path_counts_reason_and_full_diff_without_delay` |
| FR-3.10 TUI 审批条摘要先给路径、`+/-` 和原因，完整 Diff 仍可查看 | Verified | `tests/test_tui.py` 审批摘要用例；`microcode/tui/app.py` |
| FR-3.11 审批等待期间仍可取消；取消后状态 `Stopped`，该次写入不落盘 | Verified | `tests/test_web_decisions.py::test_cancel_rejects_pending_write_and_unlocks_session` |
| FR-4.1 左栏按当前工作区列会话，当前会话下有普通子 Agent 或活动团队时列对象及状态；无空节点 | Verified | `microcode/server/lineage.py`、`/api/sessions/{id}/agents`；`test_web_subagents_are_listed_for_their_session_only` 校验空谱系返回空列表和 `team: null` |
| FR-4.2 普通子 Agent 与队员可区分；队员显示在团队节点下 | Verified | `App.jsx` 使用 `subagent-node` 与 `teammate-node`，团队节点嵌套队员；`test_agent_lineage_and_read_only_views_in_source` |
| FR-4.3 选中普通子 Agent 后中栏仍是主会话，右栏显示状态、摘要和结果；不新做完整内部对话回放 | Verified | `test_agent_lineage_and_read_only_views_in_source`；`test_web_subagents_are_listed_for_their_session_only` 校验详情返回状态、摘要和结果 |
| FR-4.4 选中队员后中栏只读显示 transcript；输入框仍属 Lead，不能从只读视图发消息 | Verified | `.teammate-transcript.read-only`、禁用输入框与 `Read-only teammate view — return to Lead to send`、`Back to Lead`；`test_agent_lineage_and_read_only_views_in_source` |
| FR-4.5 选中队员后右栏只读显示 Worktree 路径、分支、未合并改动，并能只读打开文件和 Diff | Verified | `test_web_team_worktree_is_read_only_and_sandboxed` 校验 transcript、文件列表、只读文件、Diff 和改动状态 |
| FR-4.6 主仓库文件树仍列主仓库文件，选中队员不切换文件树根，`/api/tree` 行为不变 | Verified | `tests/test_web_tree.py::test_tree_lists_one_level_and_skips_tool_dirs`；`test_web_team_worktree_is_read_only_and_sandboxed` 选中团队后 `/api/tree` 仍列主仓库 |
| FR-4.7 只读接口读取子 Agent、活动团队、transcript 和 Worktree 文件，路径不能逃出根目录，失败关闭不回退主仓库 | Verified | `microcode/server/lineage.py` 的根目录沙箱与 `LineageError`；`test_web_team_worktree_is_read_only_and_sandboxed` 校验路径逃逸 400、未知队员 404 |
| FR-4.8 网页保存入口不能写入队员 Worktree，主仓库文件仍可保存 | Verified | `microcode/server/app.py::_worktree_write` 拒绝 `.microcode/worktrees/`；`test_web_team_worktree_is_read_only_and_sandboxed` 验证网页保存 Worktree 失败且文件不变、主仓库保存成功 |
| FR-4.9 进程重启后不把旧团队目录恢复为当前活动团队，左栏不画旧团队为活动团队 | Verified | `tests/test_teams.py`、`test_web_team_worktree_is_read_only_and_sandboxed` 重置管理器后返回 `team: null` |
| FR-4.10 `README.md` 和 `docs/design.md` 更新为左导航、中对话、右结果、状态词和卡通工作台说明 | Verified | 本次直接读取两份文档，均含卡通三栏工作台、左/中/右职责、统一状态词、只读边界、TUI 默认交互面与历史规格不回写说明 |
| FR-4.11 CLI、TUI、网页对同一工具调用和审批给出同类结果；图路径和 loop 路径工具语义不变 | Verified | CLI `discover-team crew alice` 退出 0；`tests/test_web_commands.py::test_web_team_create_spawn_and_send_message`；`tests/test_ui_redesign.py::test_cli_mock_team_call_keeps_same_semantics`；图/loop 回归在 `tests/test_agents.py` 与全量测试中通过 |
| FR-4.12 历史规格验收记录保持原文，不回写 | Verified | 独立检查 `git status` 与 `git diff`：`docs/specs/` 下无 01 到 14 的改动；`HISTORICAL_SPECS_CHANGED []` |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包结构、Python 3.11+、pytest、React 19 + Vite、现有 session JSON 和 LangGraph 默认路径；新增逻辑集中在 `turn_status.py`、`review.py`、`server/lineage.py` |
| 测试模式 | Verified | 证明使用临时目录、临时 Git 仓库、`--mock`、脚本模型和源码断言，不联网、不调用真实模型；浏览器验收也使用临时工作区和 mock 服务 |
| 质量门 | Verified | 全量 `pytest`：879 passed；任务 1.0–4.0 套件全部通过；`web` 下 `npm run build` 成功 |
| 文档 | Verified | 规格、任务、审计、四份证明与本验证报告齐全；`README.md` 与 `docs/design.md` 已同步新三栏职责、状态词、卡通工作台和只读边界；SDD 文档使用中文 |
| 依赖 | Verified | `pyproject.toml` 与 `web/package.json` 未新增依赖；前端只有 `react`、`react-dom` |
| 安全边界 | Verified | `.env` 保存拒绝；路径逃逸拒绝；Worktree 保存拒绝；只读谱系接口路径沙箱；审批、`read`、plan-only、Hook、MCP 与黑名单未放宽 |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_ui_redesign.py tests/test_web_sessions.py tests/test_web_tree.py tests/test_mcp_alignment.py -q` | Verified | 本次独立复跑 46 passed（任务证明记录实现当时 40 passed，后续任务追加了用例） |
| 1.0 | 三栏 class、短标题、右栏编辑保存、`/api/tree` 与 `/api/file`、`.env` 拒绝、分隔条持久化、卡通样式 | Verified | 对应用例本次通过；浏览器实测拖动、刷新保持、双击恢复、891px 窄屏切换和右栏打开文件 |
| 1.0 | `cd web; npm run build` | Verified | 本次构建成功（180ms，17 modules transformed） |
| 2.0 | `pytest tests/test_ui_redesign.py tests/test_web_turns.py tests/test_web_sessions.py tests/test_tui.py tests/test_repl.py -q` | Verified | 本次独立复跑 71 passed（任务证明记录 65 passed，后续任务追加了用例） |
| 2.0 | 工具卡片、`tool_output` 追加、取消后 `Stopped` 且文件保留、等待状态 `Waiting`、TUI/CLI 状态词 | Verified | 对应用例本次通过；CLI 完成路径输出 `[stop] Done` |
| 2.0 | 网页构建 | Verified | 本次构建成功 |
| 3.0 | `pytest tests/test_ui_redesign.py tests/test_web_decisions.py tests/test_web_turns.py tests/test_tui.py tests/test_plan_only.py tests/test_permission_alignment.py tests/test_hooks.py -q` | Verified | 本次独立复跑 125 passed（任务证明记录 121 passed，后续任务追加了用例） |
| 3.0 | Diff 先行审批、原因回退、Edit 确认、批量逐文件 Diff、200ms 延迟、分组变更、取消不落盘 | Verified | 对应用例本次通过；独立检查 `APPROVAL_DELAY_200 True` |
| 4.0 | `pytest tests/test_ui_redesign.py tests/test_web_commands.py tests/test_web_tree.py tests/test_teams.py tests/test_agents.py tests/test_tui.py -q` | Verified | 本次独立复跑 106 passed |
| 4.0 | 代理谱系、只读 transcript、只读 Worktree、路径逃逸 400 / 未知 404、Worktree 保存拒绝、重启不恢复旧团队 | Verified | 对应用例本次通过 |
| 4.0 | CLI 临时 Git 仓库执行 `microcode --cwd <tmp> --once --mock --yes --no-tui "discover-team crew alice"` | Verified | 退出码 0；生成 `crew` 团队与 `alice`（`team-crew/alice` Worktree）配置，主仓库 `server.py` 保持 `print('main')` |
| 4.0 | `README.md`、`docs/design.md` | Verified | 本次直接核对两份文档包含新三栏职责、右栏结果、状态词、卡通外观、TUI 默认面与历史记录说明 |
| 4.0 | 全量 pytest | Verified | 本次独立复跑 `879 passed in 349.71s (0:05:49)` |
| 4.0 | 网页构建 | Verified | 本次构建成功，产物 CSS / JS 正常生成 |

任务 1.0 至 3.0 的证明文件记录的是实现当时的测试计数，本次复跑计数更高，因为任务 2.0 至 4.0 持续往 `tests/test_ui_redesign.py` 追加了用例；这属于用例增长，不是回归失败。

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| LOW | 任务 1.0 至 3.0 证明文件中记录的测试计数（40 / 65 / 121）小于本次独立复跑计数（46 / 71 / 125） | 不影响通过结论；本次以实际复跑输出为准 | 不必改产品代码；如需统一计数可另开文档清理 |
| LOW | 任务 1.0 证明记录中浏览器鼠标拖动、刷新保持和双击复位 Demo 当时未完成 | 本次验收已补做浏览器核对：事件拖动、刷新保持、双击复位、891px 窄屏切换和右栏文件打开均符合预期 | 已覆盖，不遗留风险；可在后续证明中补记本次浏览器结果 |
| LOW | 工作区在 `cursor/langgraph-web-ui` 分支、HEAD `b310224` 上仍有未提交改动，规格 13、14、15 相关实现混在工作区 | 不影响本次功能复核，但合并前需要按用户要求划分提交范围 | 不要把无关本地目录（`.cursor/`、`evaluation/reports/`、`mcp-server.pid`）带入规格 15 提交 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 15 的核心改动都能映射到任务清单，不构成 GATE D1 / D2。覆盖矩阵没有 Unknown 或 Partial，历史规格 01 到 14 未被改写，总体结果是 PASS。证明过程未发现真实密钥、令牌或密码。

非目标保持成立：不做多项目工作台和内置 PR 面板；不把 TUI 改成三栏或卡通；不重做 CLI 布局和过程输出；不做 hunk 级接受/拒绝/回滚；取消后不自动 `/undo`；不在队员只读视图直接发消息；不让网页保存队员 Worktree，也不把主文件树切到队员 Worktree；不新做普通子 Agent 完整内部对话回放；不新增前端框架、编辑器内核、图标库或第三方依赖；不重开审批种类、plan-only、`read`、Hook、MCP、团队后端或 Coordinator 开关；不回写历史规格 01 到 14 的验收记录。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`b310224`  
工作区：规格 15 的实现、测试、规格文档均尚未提交；`README.md`、`docs/design.md`、`microcode/`、`tests/`、`web/src/` 有修改，`microcode/review.py`、`microcode/server/lineage.py`、`microcode/turn_status.py`、`tests/test_ui_redesign.py`、`docs/specs/15-spec-ui-redesign/`、`docs/ui-alignment-checklist.md`、`docs/ui-redesign-design.md` 为新增。历史规格 01 到 14 与 `pyproject.toml`、`web/package.json` 无改动。

### 规格 15 直接改动的文件

核心实现：

```text
microcode/review.py
microcode/server/lineage.py
microcode/turn_status.py
microcode/server/app.py
microcode/server/sessions.py
microcode/server/turns.py
microcode/session/store.py
microcode/session/checkpoint.py
microcode/workspace/edit.py
microcode/agents/executor.py
microcode/agents/tasks.py
microcode/app/main.py
microcode/app/repl.py
microcode/teams/manager.py
microcode/teams/models.py
microcode/teams/spawn.py
microcode/tools/team_tools.py
microcode/tui/app.py
microcode/tui/state.py
microcode/tui/transcript.py
microcode/tui/types.py
web/src/App.jsx
web/src/App.css
web/src/index.css
README.md
docs/design.md
```

规格 15 测试与文档：

```text
tests/test_ui_redesign.py
tests/test_mcp_alignment.py
tests/test_repl.py
tests/test_tui.py
tests/test_web_commands.py
tests/test_web_decisions.py
tests/test_web_sessions.py
tests/test_web_tree.py
tests/test_web_turns.py
docs/ui-alignment-checklist.md
docs/ui-redesign-design.md
docs/specs/15-spec-ui-redesign/**
```

### 独立复跑的证明命令

```text
pytest tests/test_ui_redesign.py tests/test_web_sessions.py tests/test_web_tree.py tests/test_mcp_alignment.py -q
46 passed

pytest tests/test_ui_redesign.py tests/test_web_turns.py tests/test_web_sessions.py tests/test_tui.py tests/test_repl.py -q
71 passed

pytest tests/test_ui_redesign.py tests/test_web_decisions.py tests/test_web_turns.py tests/test_tui.py tests/test_plan_only.py tests/test_permission_alignment.py tests/test_hooks.py -q
125 passed

pytest tests/test_ui_redesign.py tests/test_web_commands.py tests/test_web_tree.py tests/test_teams.py tests/test_agents.py tests/test_tui.py -q
106 passed

pytest -q
879 passed in 349.71s (0:05:49)
```

独立源码与不变量检查：

```text
PANES True OLD_LAYOUT False
SPLIT_PERSIST True DBLCLICK True MOBILE_900 True
APPROVAL_DELAY_200 True
DEPS ['react', 'react-dom']
PROOFS 4
PARENTS_CHECKED True
HISTORICAL_SPECS_CHANGED []
ENV_PROTECTED True
```

Worktree 保存保护由 `microcode/server/app.py` 的 `_worktree_write(root, target)` 实现：检查目标相对路径前两段为 `.microcode` 与 `worktrees`，并由 `tests/test_ui_redesign.py::test_web_team_worktree_is_read_only_and_sandboxed` 断言网页保存返回 400 且文件内容不变。

### 浏览器验收核对

在临时工作区 `C:\Users\83596\AppData\Local\Temp\mc-ui-accept` 启动 `microcode-web --cwd <tmp> --port 8799 --mock`，使用浏览器核对后停止服务并删除临时目录：

```text
视口 1280px：nav=280px, chat=600px, result=360px, splitters=2, stored={"nav":280,"result":360}, body bg=rgb(255, 246, 232)
拖动导航分隔条（mousedown → mousemove +80px → mouseup）：nav=360px, chat=520px, result=360px, stored={"nav":360,"result":360}
刷新页面：nav=360px, chat=520px, result=360px, stored={"nav":360,"result":360}
双击分隔条：nav=280px, chat=600px, result=360px, stored={"nav":280,"result":360}
点击 README.md：右栏出现 README.md 编辑器，内容为 "# acceptance workspace\n\nhello\n"
视口 891px：出现 mobile-switch 按钮 ["Nav", "Chat", "Result"]，splitters=0
```

### 网页构建

```text
cd web
npm run build

> web@0.0.0 build
> vite build

vite v8.4.1 building client environment for production...
✓ 17 modules transformed.
dist/index.html                   0.45 kB │ gzip:  0.29 kB
dist/assets/index-BUMyTECQ.css   21.53 kB │ gzip:  4.36 kB
dist/assets/index-BgjlEosz.js   261.52 kB │ gzip:  79.22 kB
✓ built in 180ms
```

### 文件检查

- 四个父任务（1.0、2.0、3.0、4.0）均为 `[x]`。
- 四份任务证明都在，且先写结论再给命令输出。
- 证明输出与验收过程未发现 API key、token 或 password。
- 临时目录指向系统临时路径，验收后已清除。
- 历史规格 01 到 14 没有被回写。
- `web/package.json` 与 `pyproject.toml` 没有新增依赖。
- 工作区没有 `.mewcode/` 目录，也未把 `tree-pane` / `editor-pane` 恢复为布局标识。

**验证完成时间：** 2026-12-27 20:51 UTC+8  
**验证执行者：** Grok Build 验收助手
