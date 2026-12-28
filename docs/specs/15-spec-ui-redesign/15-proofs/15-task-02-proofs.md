# 任务 02 证明 - 流式工具卡片、中断和统一状态词

## 任务摘要

本任务把网页工具调用从阶段折叠行改成结构化流式卡片。收到 `tool_start` 时立刻出现带工具名、状态、关键参数和耗时的卡片；`tool_output` 持续追加到同一张卡片；`tool_result` 更新结果状态和耗时，失败卡片默认展开错误输出。

网页、TUI 和 CLI 统一使用 `Idle`、`Working`、`Waiting`、`Stopped`、`Failed`、`Done` 这组用户可见状态词，工具卡片使用 `Running`、`Done`、`Failed`、`Stopped`、`Waiting`。会话摘要新增状态、最新步骤、开始时间、结束时间、时长和结束原因；网页会话行显示状态与时长，悬停卡片显示完整标题、最新步骤、运行时长、结束原因和时间。

运行中、等待审批和等待回答期间都能取消；取消后用户可见状态为 `Stopped`，SSE 事件名仍保留 `cancelled`，且不会自动执行 `/undo`，已写入的文件仍留在变更结果里。

## 本任务证明了什么

- `microcode/turn_status.py` 集中定义状态词、停止原因映射、结束原因文案和时长格式（不足 1 分钟显示 `12s`，超过 1 分钟显示 `1m 12s`）。
- `microcode/session/store.py` 与 `microcode/server/sessions.py` 为会话摘要补上 `status`、`latest_step`、`started_at`、`finished_at`、`duration_ms`、`duration`、`reason`、`full_title`。
- `microcode/server/turns.py` 跟踪当前回合的开始时间、最新步骤、工具耗时、等待状态和取消标记，并在 `done` 事件和会话文件中写入最终状态与结束原因。
- 网页在 `tool_start` 后立刻创建 `.tool-card`，显示工具名、关键参数、状态和实时耗时；`tool_output` 追加到同一张卡片，`tool_result` 后显示最终耗时。
- 关键参数优先提取路径、命令、队员名、匹配模式等方向字段，不把整段原始 JSON 当作唯一展示；没有可提取字段时才回退为紧凑输入摘要。
- 中栏标题、左栏会话行、悬停卡片、工具卡片和结束行共用同一套状态词；网页用户可见文案不再出现 `cancelled`。
- 中栏在运行、等待审批和等待回答时都保留取消入口；取消请求后立即显示 `Stopped`，最终结束行显示结束原因和时长。
- TUI 运行中页脚使用 `Working`，等待时使用 `Waiting`，取消后使用 `Stopped`，失败使用 `Failed`，正常完成使用 `Done`；工具行继续保留 `ok` / `err` 短标记，同时显示统一状态词。
- CLI 保持原有过程输出格式，只在 `[stop]` 结束用语输出 `Stopped`、`Failed` 或 `Done`。
- 网页构建通过，`web/package.json` 依赖仍只有 `react` 和 `react-dom`。

## 证据摘要

- `pytest tests/test_ui_redesign.py tests/test_web_turns.py tests/test_web_sessions.py tests/test_tui.py tests/test_repl.py -q`：65 passed。
- `pytest tests/test_web_decisions.py tests/test_web_async_turns.py -q`：15 passed；另一次相关回归 `tests/test_web_decisions.py tests/test_web_commands.py tests/test_web_async_turns.py tests/test_checkpoint.py tests/test_mcp_alignment.py tests/test_web_tree.py`：90 passed。
- `web` 下 `npm run build` 成功。
- CLI `--mock --once --no-tui "list the workspace"` 的结束用语为 `[stop] Done`；`tests/test_repl.py` 直接核对 `cancelled` → `Stopped`、`error` → `Failed`、正常结束 → `Done`，且不输出 `cancelled`。
- 新增测试覆盖：会话状态从 `Idle` → `Waiting` → `Stopped` → `Done` → `Failed` 的生命周期、等待审批期间取消不落盘、会话摘要时长和结束原因、TUI 状态词、网页工具卡片与统一状态词源码断言。
- 未完成项：本任务未再做浏览器鼠标 Demo；工具卡片流式追加、取消和会话悬停信息由源码断言、SSE 接口测试和构建核对覆盖。
- 本任务不提交。

## 证据：任务 2.0 测试套件

**证明内容：** 流式工具卡片、取消、统一状态词、会话摘要、TUI 和 CLI 结束用语。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_ui_redesign.py tests/test_web_turns.py tests/test_web_sessions.py tests/test_tui.py tests/test_repl.py -q --tb=short
```

**结果摘要：** 65 个测试全部通过。测试使用临时目录、`--mock` 和源码断言，不联网、不调用真实模型。

```text
.................................................................        [100%]
65 passed in 13.26s
```

## 证据：审批与异步回合回归

**证明内容：** 等待审批取消、`ask_required` 等待期间取消、慢模型生成中取消和异步回合接口保持通过。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_decisions.py tests/test_web_async_turns.py -q --tb=short
```

**结果摘要：** 15 个测试全部通过。

```text
...............                                                          [100%]
15 passed in 11.05s
```

## 证据：CLI 结束用语

**证明内容：** CLI `--once --no-tui` 完成路径输出统一状态词，过程输出格式保持原样；单元测试覆盖取消、失败和完成三种结束用语。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd $env:TEMP --mock --once --no-tui "list the workspace"
```

**结果摘要：** 工具过程行仍为 `→ tool list_files {}`、`← list_files [ok]` 等原格式，结束行为 `[stop] Done`。`tests/test_repl.py::test_cli_stop_event_uses_unified_status_words` 通过：`cancelled` 输出 `[stop] Stopped` 且不含 `cancelled`，`error` 输出 `[stop] Failed`，正常结束输出 `[stop] Done`。

## 证据：网页构建

**证明内容：** 工具卡片、会话行状态/时长、悬停卡片和结束行样式可以构建出静态资源，前端依赖没有增加。

**命令：**

```powershell
cd web
npm run build
```

**结果摘要：** Vite 构建成功，生成 `dist/index.html`、CSS 和 JS 资源。`web/package.json` 的 `dependencies` 仍只有 `react` 和 `react-dom`。

```text
✓ 17 modules transformed.
dist/index.html                   0.45 kB │ gzip:  0.29 kB
dist/assets/index-6cjJF3YT.css   13.51 kB │ gzip:  3.25 kB
dist/assets/index-CzdJhAjc.js   248.11 kB │ gzip: 76.53 kB
✓ built in 119ms
```
