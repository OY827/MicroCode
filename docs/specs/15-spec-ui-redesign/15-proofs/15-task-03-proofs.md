# 任务 03 证明 - Diff 先行的审批和按文件审阅

## 任务摘要

本任务把网页审批面板从“中栏展示拟写入正文和摘要”改成“右栏先看 Diff 和原因，中栏只做决策”。写文件和批量改文件触发审批时，`approval_required` 事件现在携带结构化字段：`path`、`proposed`、`action`、`diff`、`added`、`removed`、`reason`、`tool` 以及按文件排列的 `changes`。

右栏按文件展示动作标记（`Added` / `Modified` / `Deleted`）、路径、`+/-` 行数、unified diff 预览和审批原因；中栏只保留 `Yes` / `Session` / `Always` / `Edit` / `No`（命令审批没有 `Edit`）。点 `Edit` 后右栏切到可编辑正文，中栏出现 `Confirm write` / `Back`，确认前不落盘，确认后写入修改后的正文。

网页审批按钮在面板出现后 200ms 内不可点，避免误触；TUI 继续用底部审批条和显式按键，不加延迟。会话变更接口新增按新增、修改、删除分组的 `groups`，每个文件带 `action`、`added`、`removed` 和 `diff`，右栏可以按组展开或收起 Diff。

## 本任务证明了什么

- `microcode/review.py` 新增审批原因提取（优先工具输入里的 `reason` / `why` / `description` / `prompt`，否则使用当前用户请求的短摘录，不编造理由）、Diff 行数统计、单文件 `write_change()` 和批量操作 `pending_changes()`，覆盖新增、修改、删除动作及 Diff。
- `microcode/workspace/edit.py` 的 `render_unified_diff()` 增加可选 `max_lines` 参数，审批预览可以直接复用现有 unified diff 渲染。
- `microcode/server/turns.py` 的 `_approval_payload()` 和 `_revise()` 为审批事件补充 `action`、`diff`、`added`、`removed`、`reason`、`changes`，同时保留 `path`、`proposed`、`summary`。
- `microcode/server/app.py` 的 `/api/sessions/{session_id}/changes` 返回 `files` 和 `groups`（`added` / `modified` / `deleted`），每个文件包含动作、行数和 Diff；批量操作的审批决策也按文件路径做校验并支持写入。
- `web/src/App.jsx` 在右栏 `.approval-review` 中按文件渲染 Diff 和 `Why` 原因；中栏 `.decision-panel` 只渲染决策按钮，按钮带 `disabled={!approvalReady}`，`APPROVAL_DELAY_MS = 200`，`Edit` 只在 `pending.proposed` 存在时显示。
- 点 `Edit` 后右栏渲染 `.approval-edit-area`，确认后提交 `decision: "edit"` 并写入编辑后的正文；取消或返回不写磁盘。第一期只按文件审阅此次拟写入，不提供 hunk 级接受、拒绝或回滚。
- 右栏变更栏按 `Added` / `Modified` / `Deleted` 分组，支持 `Show diff` / `Hide diff` 展开单文件 Diff，并继续显示 `+/-` 计数。
- `microcode/tui/app.py` 审批摘要优先给出“路径 + `+/-` + 原因”，并保留完整 Diff 预览；TUI 靠 `y` / `s` / `a` / `e` / `n` 显式按键确认，不加 200ms 延迟。
- 白名单命令、`yes` 模式、已记住的 `always` 规则和 Hook 拒绝（`pre_tool_use`）都不弹审批；`read` 模式、plan-only、`deny` 规则和路径逃逸继续按原边界失败。
- 审批等待期间仍可取消；取消后 SSE 仍发出 `cancelled`、完成事件和会话状态为 `Stopped`，该次写入不落盘。

## 证据摘要

- 任务 3.0 证明命令：`pytest tests/test_ui_redesign.py tests/test_web_decisions.py tests/test_web_turns.py tests/test_tui.py tests/test_plan_only.py tests/test_permission_alignment.py tests/test_hooks.py -q`：121 passed。
- 相关回归：`pytest tests/test_web_commands.py tests/test_web_tree.py tests/test_checkpoint.py tests/test_mcp_alignment.py -q`：75 passed。
- `web` 下 `npm run build` 成功，`web/package.json` 依赖仍只有 `react` 和 `react-dom`。
- 新增测试覆盖：写文件审批事件的 Diff / 动作 / 原因、缺少原因时回退到用户请求短摘录、`Edit` 取消与确认语义、批量复制逐文件 Diff 和点 `No` 不落盘、`yes` / 白名单 / 已记住 allow / Hook 拒绝跳过审批、`read` 和 `deny` 拒绝、会话变更按新增/修改/删除分组与 Diff 展开、TUI 审批摘要和显式按键。
- 未完成项：本任务未做浏览器鼠标 Demo；右栏 Diff、Edit 正文切换、200ms 按钮延迟和分组展开由接口测试、源码断言与构建核对覆盖。
- 本任务不提交。

## 证据：任务 3.0 测试套件

**证明内容：** Diff 先行的审批、右栏按文件审阅、Edit 正文写入、200ms 按钮延迟、TUI 审批摘要、Hook 拒绝不弹审批、权限边界与取消安全。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_ui_redesign.py tests/test_web_decisions.py tests/test_web_turns.py tests/test_tui.py tests/test_plan_only.py tests/test_permission_alignment.py tests/test_hooks.py -q --tb=short
```

**结果摘要：** 121 个测试全部通过。测试使用临时目录、`--mock`、脚本模型和源码断言，不联网、不调用真实模型。

```text
........................................................................ [ 59%]
.................................................                        [100%]
121 passed in 24.33s
```

## 证据：相关回归

**证明内容：** 会话变更接口、斜杠命令、主仓库文件树、取消后检查点和三栏 class 断言在审批重塑后保持通过。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_commands.py tests/test_web_tree.py tests/test_checkpoint.py tests/test_mcp_alignment.py -q --tb=short
```

**结果摘要：** 75 个测试全部通过。

```text
........................................................................ [ 96%]
...                                                                      [100%]
75 passed in 29.24s
```

## 证据：关键测试用例

| 测试用例 | 证明点 |
| --- | --- |
| `tests/test_web_decisions.py::test_write_approval_event_carries_diff_action_and_reason` | `ask` 下写文件生成 `approval_required`，带 `path`、`action`、`diff`、`added/removed`、`reason`、`changes`；点 `No` 后文件不被改写或创建 |
| `tests/test_web_decisions.py::test_write_reason_falls_back_to_user_request_excerpt` | 工具没有单独原因字段时使用当前用户请求短摘录 |
| `tests/test_web_decisions.py::test_edit_request_does_not_write_until_confirmed_and_writes_edited_text` | 确认前不落盘；`edit` 决策写入右栏修改后的正文而非模型拟写入内容 |
| `tests/test_web_decisions.py::test_batch_write_approval_lists_per_file_diff_and_no_keeps_files` | 批量改文件仍要审批，右栏拿到逐文件 Diff，点 `No` 不产生目标文件 |
| `tests/test_web_decisions.py::test_yes_mode_whitelist_remembered_allow_and_hook_reject_skip_approval` | `yes` 模式、白名单命令、已记住的 allow 和 Hook 拒绝都不弹审批 |
| `tests/test_web_decisions.py::test_read_mode_and_deny_rules_never_prompt_web_write` | `read` 模式和 `deny` 规则直接失败，不弹审批也不写入 |
| `tests/test_web_decisions.py::test_cancel_rejects_pending_write_and_unlocks_session` | 审批等待期间取消后状态为 `Stopped`，写入不落盘且会话锁释放 |
| `tests/test_web_decisions.py::test_session_changes_group_added_modified_deleted_with_diffs` | 会话变更按新增、修改、删除分组，每组文件带 Diff 和计数 |
| `tests/test_ui_redesign.py::test_diff_first_approval_and_grouped_changes_in_source` | 右栏审批 Diff / Edit 区、中栏决策按钮、200ms 延迟和分组 Diff 展开的源码断言 |
| `tests/test_tui.py::test_tui_approval_summary_has_path_counts_reason_and_full_diff_without_delay` | TUI 审批摘要首行为路径、`+/-` 和原因，保留完整 Diff，显式按键立即生效无延迟 |

## 证据：网页构建

**证明内容：** 右栏 Diff 审阅、Edit 正文编辑区、中栏决策按钮和分组变更样式可以构建出静态资源，前端依赖没有增加。

**命令：**

```powershell
cd web
npm run build
```

**结果摘要：** Vite 构建成功，生成 `dist/index.html`、CSS 和 JS 资源。`web/package.json` 的 `dependencies` 仍只有 `react` 和 `react-dom`。

```text
✓ 17 modules transformed.
dist/index.html                   0.45 kB │ gzip:  0.29 kB
dist/assets/index-BJq3aYHE.css   16.46 kB │ gzip:  3.67 kB
dist/assets/index-Nq6gPMy2.js   251.11 kB │ gzip: 77.24 kB
✓ built in 157ms
```
