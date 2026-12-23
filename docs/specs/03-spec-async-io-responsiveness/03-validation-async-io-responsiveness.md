# 03-validation-async-io-responsiveness.md

## 1) Executive Summary

- **Overall:** PASS
- **Gates tripped:** 无
- **Implementation Ready:** Yes。四个演示单元的功能需求本次全部复核通过，任务清单中的证明命令可复跑，当前工作区相对规格 03 开始前的运行时改动都能映射到本规格任务。
- **Key metrics:**
  - Functional Requirements Verified: 34/34（100%）
  - Proof Artifacts Working: 任务清单中的 19 项证明本次全部复跑通过。其中两条 CLI 原文命令因包没有 `microcode.__main__` 不能直接执行，已用仓库现有入口 `microcode.exe` 完成同一证明。
  - Files Changed vs Expected: 核心实现文件都能映射到任务或功能需求；规划期 Relevant Files 中未改动的回归文件和依赖文件保持原样

本次验证在提交 `2fe9cd1` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI、网页取消、网页增量输出和全量 `pytest`。默认图路径已改为异步整图调用和模型异步流式；命令类工具会边跑边输出，取消或前台超时后进程退出；网页回合在事件循环上推进；HTTP 与 MCP 等待可取消。`MICROCODE_AGENT_ENGINE=loop` 的循环体没有改写。超时数字保持不变。

## 2) Coverage Matrix

### Functional Requirements

| Requirement ID/Name | Status | Evidence |
| --- | --- | --- |
| FR-1 前台 `run_command`、`test_runner`、`git` 运行期间持续交出 stdout/stderr，三端可见 | Verified | `pytest tests/test_command_stream.py`：7 passed；`tests/test_tui.py::test_tui_shows_command_output_before_final_summary` 与 `tests/test_repl.py` 覆盖 CLI / TUI；网页在 `Running` 时看到 `stream-one`。`git.py`、`test_runner.py` 走同一套 `run_streaming` |
| FR-2 命令类工具结束后给出与现在一致的完整结果摘要 | Verified | 同上；CLI 和网页结束后都看到 `exit_code: 0` 以及完整 stdout |
| FR-3 `run_command` 以 `background=true` 启动时立刻返回任务编号 | Verified | `pytest tests/test_command_stream.py -k "background or still_running"`：2 passed；`test_background_job_survives_until_later_await` |
| FR-4 `await_job` 等待期间持续交出增量输出，三端可见 | Verified | `pytest tests/test_command_stream.py -k "cancel or timeout"`：4 passed；`test_await_job_streams_output_and_cancel_kills_process` 在取消前看到 `stream-one` |
| FR-5 取消本轮时立刻结束前台 `run_command`、`git`、`test_runner` 进程 | Verified | `test_foreground_command_cancel_kills_process` 断言进程退出且终止原因为 `cancelled`；`git` / `test_runner` 调用同一 `run_streaming`，取消后走 `stop_process` |
| FR-6 取消时若正在 `await_job`，结束等待并结束该后台进程 | Verified | `test_await_job_streams_output_and_cancel_kills_process` |
| FR-7 未在等待的后台任务，取消本轮时不得一并结束 | Verified | `test_background_job_survives_until_later_await`：取消下一轮后仍可用 `await_job` 收取 |
| FR-8 前台命令、git、测试超时后立刻结束进程，且与取消可区分 | Verified | `test_foreground_command_timeout_kills_process`：文案为 `timed out after 1 seconds`，不含 `Interrupted by user.`，进程已退出 |
| FR-9 `await_job` 超时仍返回仍在运行，不结束进程 | Verified | `test_await_job_timeout_still_running`：结果含 `still running`，任务仍在运行 |
| FR-10 现有超时数字保持不变 | Verified | `run_command` 30/120，`test_runner` 60/180，`git` 30，`await_job` 120/120，`web_fetch` 20，`web_search` 15，MCP 60，执行层兜底 +5 秒，`task` / `explore` 120；`pytest tests/test_tool_timeout.py tests/test_jobs.py` 含在 42 passed 回归中 |
| FR-11 `run_command` 继续不经过 shell，防护、cwd、审批不变 | Verified | `run_streaming` 使用 argv 列表启动进程；`pytest tests/test_command_guard.py` 含在 42 passed 回归中 |
| FR-12 取消后保留已完成结果，晚到进程结果不改写本轮 | Verified | `pytest tests/test_command_stream.py tests/test_turn_cancel.py` 含在任务 2.9 套件 53 passed 中 |
| FR-13 网页在事件循环上推进默认图路径回合 | Verified | `microcode/server/turns.py` 用 `loop.create_task(_arun_turn)`；`pytest tests/test_web_async_turns.py tests/test_web_turns.py tests/test_web_decisions.py`：21 passed |
| FR-14 审批、提问、取消直接唤醒，不以短间隔轮询为主要等待 | Verified | `wait_for_decision` 使用 `decision_event.wait()`；SSE 使用 `asyncio.Event` waiters；`test_approval_wait_wakes_on_decision` 与 `test_approval_wait_wakes_on_cancel` |
| FR-15 回合进行中仍能处理取消和其他界面请求 | Verified | `pytest tests/test_web_async_turns.py -k concurrent_request`：1 passed；`/api/health` 与 `/api/tree` 在模型等待期间于 1 秒内返回 |
| FR-16 同步本地文件读写不得占住网页事件循环 | Verified | `microcode/server/app.py` 的 tree / file 接口使用 `asyncio.to_thread`；`concurrent_request` 同时覆盖树请求 |
| FR-17 CLI / TUI 继续用现有同步入口启动默认图路径 | Verified | `run_graph_turn` 仍是同步包装；`pytest tests/test_tui.py tests/test_repl.py tests/test_command_stream.py`：38 passed；CLI `--mock` 看到 `list_files` 和最终回复 |
| FR-18 三端都能在生成、工具、审批等待中取消，会话状态与规格 02 一致 | Verified | `pytest tests/test_turn_cancel.py tests/test_plan_only.py tests/test_lc_graph.py`：21 passed；网页审批等待中点 Cancel 后出现 `cancelled`，`notes.md` 未创建 |
| FR-19 网页只加载内置工具，不自动连接 MCP | Verified | `microcode/server/app.py` 与 `turns.py` 不含 `connect_mcp`；`test_web_does_not_auto_connect_mcp`；`test_web_still_loads_builtin_tools_only` |
| FR-20 `web_fetch`、`web_search` 等待可取消 | Verified | `pytest tests/test_external_cancel.py`：7 passed；取消后本轮为用户取消，晚到抓取/搜索结果不改写该轮 |
| FR-21 MCP 调用等待可取消 | Verified | `pytest tests/test_external_cancel.py -k mcp`：3 passed |
| FR-22 MCP 晚到结果不得写回已结束的本轮 | Verified | `test_mcp_cancel_ends_turn_and_drops_late_result` |
| FR-23 HTTP / MCP 超时数字不变，超时与取消可区分 | Verified | `test_web_fetch_timeout_continues_and_is_not_cancel`、`test_web_search_timeout_keeps_existing_failure_text`、`test_mcp_timeout_is_not_cancel`；`pytest tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py tests/test_tool_timeout.py`：28 passed |
| FR-24 `web_fetch`、`web_search` 地址限制、审批、格式、文案不变 | Verified | 同上 28 passed；`url_is_allowed` 仍拒绝非 http/https、localhost、回环、私网和链路本地地址 |
| FR-25 MCP 只在 CLI 启动路径连接 | Verified | `microcode/app/main.py` 仍调用 `connect_mcp`；网页路径不连接；`pytest tests/test_mcp.py` 含在 28 passed 回归中 |
| FR-26 取消或超时说明不含秘密 | Verified | `test_mcp_timeout_is_not_cancel` 断言超时文案不含 `token`；证明文件中未发现 API key、password 或真实密钥 |
| FR-27 默认图路径改为异步执行 | Verified | `arun_graph_turn` 使用 `app.ainvoke`；`pytest tests/test_async_graph.py`：5 passed |
| FR-28 模型使用异步流式调用，事件仍按规格 02 交给三端 | Verified | `pytest tests/test_async_graph.py tests/test_agent_events.py tests/test_lc_model.py`：16 passed |
| FR-29 等响应收齐、参数完整后再执行工具 | Verified | `test_tools_wait_until_async_stream_finishes` |
| FR-30 命令、HTTP、MCP 提供可等待、可取消的执行 | Verified | `pytest tests/test_command_stream.py tests/test_external_cancel.py` 本次均通过 |
| FR-31 读并发、写串行、plan-only、统一事件、终止原因保持规格 02 | Verified | `pytest tests/test_agent_events.py tests/test_lc_graph.py` 含在任务 1.8 套件 35 passed 中；`pytest tests/test_plan_only.py` 含在 21 passed 回归中 |
| FR-32 CLI / TUI 同步入口得到与网页同一套异步图行为 | Verified | CLI `--mock` 看到过程输出和 `[stop] no_tool_calls`；`pytest tests/test_async_graph.py tests/test_repl.py` 通过 |
| FR-33 loop 引擎保持现状 | Verified | `pytest tests/test_agent_loop.py tests/test_lc_graph.py`：19 passed；`loop.py` 的 `for` 循环体相对 `2fe9cd1` 未改，只新增 `arun_agent_turn` |
| FR-34 没有 thinking 不发该类事件，回放内容不被改写 | Verified | `tests/test_agent_events.py::test_thinking_events_and_replay_are_unchanged`；`microcode/model/messages.py` 相对 `2fe9cd1` 无 diff |

### Repository Standards

| Standard Area | Status | Evidence & Compliance Notes |
| --- | --- | --- |
| Coding Standards | Verified | 继续使用 `microcode/` 包结构、默认图路径、现有 `ToolRegistry` / `ToolContext`；`run_command` 仍不经过 shell |
| Testing Patterns | Verified | 新测试位于 `tests/test_*.py`，用仓库 `.venv` 运行 pytest，不联网、不调用真实模型；HTTP / MCP 取消用例使用本地替身 |
| Quality Gates | Verified | 全量 `pytest`：559 passed；`web/` 下 `npm run build` 成功 |
| Documentation | Verified | 规格、任务、审计、四份证明和本验证报告都在 `docs/specs/03-spec-async-io-responsiveness/` |
| Dependencies | Verified | `git diff HEAD -- pyproject.toml web/package.json` 无输出；未新增第三方依赖 |

### Proof Artifacts

| Unit/Task | Proof Artifact | Status | Verification Result |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_async_graph.py` | Verified | 5 passed |
| 1.0 | `pytest tests/test_async_graph.py tests/test_agent_events.py tests/test_lc_model.py` | Verified | 16 passed |
| 1.0 | `pytest tests/test_agent_loop.py tests/test_lc_graph.py` | Verified | 19 passed |
| 1.0 | CLI `--mock` 过程输出 | Verified | 任务原文 `python -m microcode` 失败；等价命令 `microcode.exe --mock --once --no-tui "列出 microcode 目录"` 看到 `list_files` 过程和最终回复，并以 `no_tool_calls` 结束 |
| 2.0 | `pytest tests/test_command_stream.py` | Verified | 7 passed |
| 2.0 | `pytest tests/test_command_stream.py -k "cancel or timeout"` | Verified | 4 passed, 3 deselected |
| 2.0 | `pytest tests/test_command_stream.py -k "background or still_running"` | Verified | 2 passed, 5 deselected |
| 2.0 | jobs / guard / git / test_runner / timeout 回归 | Verified | 42 passed |
| 2.0 | CLI 分段命令增量输出 | Verified | 临时目录中先看到 `stream-one`，随后看到 `stream-two`，结束后看到 `exit_code: 0` 和完整摘要 |
| 3.0 | `pytest tests/test_external_cancel.py` | Verified | 7 passed |
| 3.0 | `pytest tests/test_external_cancel.py -k mcp` | Verified | 3 passed, 4 deselected |
| 3.0 | fetch / search / MCP / timeout 回归 | Verified | 28 passed |
| 4.0 | 网页取消、审批唤醒与现有回合回归 | Verified | 21 passed |
| 4.0 | `pytest tests/test_web_async_turns.py -k concurrent_request` | Verified | 1 passed, 5 deselected |
| 4.0 | TUI / REPL / 命令流回归 | Verified | 38 passed |
| 4.0 | 网页等待中取消 | Verified | 审批等待中点 Cancel 后页面出现 `cancelled`，临时目录中没有 `notes.md`，三栏布局保持 |
| 4.0 | 网页分段命令增量输出 | Verified | 命令仍为 `Running` 时页面已出现 `stream-one`，此时还没有 `stream-two`；结束后出现 `exit_code: 0` 和完整 stdout |
| 4.0 | 全量 `pytest` 与依赖不变 | Verified | 559 passed；`pyproject.toml` 无 diff |
| 4.0 | `npm run build` | Verified | Vite 构建成功 |

## 3) Validation Issues

| Severity | Issue | Impact | Recommendation |
| --- | --- | --- | --- |
| MEDIUM | 任务 1.0 和 2.0 的 CLI 原文命令使用 `python -m microcode`。当前包没有 `microcode.__main__`，本次复跑报 `No module named microcode.__main__`。证明文件已改用 `microcode.exe`，本次等价命令通过。 | 审阅者若只跑任务原文，会以为 CLI 证明失败。 | 后续任务清单可直接写 `microcode.exe`。 |
| MEDIUM | 规格 03 的实现和文档目前都还在工作区，没有对应的实现提交。HEAD 仍是 `2fe9cd1`。 | 提交历史暂时对不上四个父任务。 | 需要入库时再按任务提交；本次功能复核不受影响。 |
| LOW | 规划期 Relevant Files 没有列出后来新增或改动的 `microcode/tools/process.py`、`microcode/session/graph_store.py`、`microcode/agent/fixture.py`、`microcode/app/shortcuts.py`、`tests/fake_mcp_server.py`、`tests/test_web_cli_coexist.py`、`tests/test_web_commands.py`、`tests/test_web_sessions.py`。这些文件分别对应进程流式执行、异步 checkpointer、fixture 替身、快捷命令取消，以及 TestClient 保活。 | 文件清单和实际改动不完全重合，但不妨碍需求复核。 | 合并前如需清单一致，可把这些文件补进任务说明。 |
| LOW | `git` 和 `test_runner` 的增量输出、取消杀进程没有单独测试文件，它们走与 `run_command` 相同的 `run_streaming`。现有 git / 测试运行回归本次通过。 | 这两条路径的直接证据少于 `run_command`。 | 若要材料更齐，可补一条 git 或 test_runner 的流式用例。 |
| LOW | 网页输入框在回合刚开始、`turnId` 尚未返回时，Cancel 会短暂处于禁用。审批面板上的 Cancel 覆盖了等待中的取消。 | 不影响“进行中可以取消”的验收。 | 若要消除这一瞬间，可在发出回合请求后立刻允许取消。 |
| LOW | 工作区仍有未跟踪的 `.cursor/` 和 `evaluation/reports/`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 03。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。未列入 Relevant Files 的核心改动都能映射到本规格任务，不构成 GATE D1。

## 4) Evidence Appendix

### Git commits analyzed

当前分支：`cursor/langgraph-web-ui`  
HEAD：`2fe9cd1`  
对照基线：`2fe9cd1`（规格 01 / 02 验证报告入库后的分支顶端）  
工作区：规格 03 的实现、证明和本验证报告尚未提交。本地仍有未跟踪的 `.cursor/` 和 `evaluation/reports/`。

规格 03 没有新的实现提交。本次按工作区相对 `2fe9cd1` 的改动做映射。

### Current branch diff vs `2fe9cd1`

核心实现：

```text
microcode/agent/fixture.py
microcode/agent/graph.py
microcode/agent/loop.py
microcode/app/main.py
microcode/app/repl.py
microcode/app/shortcuts.py
microcode/model/langchain.py
microcode/model/mock.py
microcode/server/app.py
microcode/server/turns.py
microcode/session/graph_store.py
microcode/session/jobs.py
microcode/tools/await_job.py
microcode/tools/git.py
microcode/tools/process.py
microcode/tools/registry.py
microcode/tools/run_command.py
microcode/tools/test_runner.py
microcode/tools/web_fetch.py
microcode/tools/web_search.py
microcode/tui/app.py
microcode/types.py
microcode/workspace/mcp.py
web/src/App.jsx
```

本规格测试与支持文件：

```text
tests/fake_mcp_server.py
tests/test_agent_events.py
tests/test_async_graph.py
tests/test_command_stream.py
tests/test_external_cancel.py
tests/test_lc_model.py
tests/test_repl.py
tests/test_tui.py
tests/test_web_async_turns.py
tests/test_web_cli_coexist.py
tests/test_web_commands.py
tests/test_web_decisions.py
tests/test_web_sessions.py
tests/test_web_turns.py
docs/specs/03-spec-async-io-responsiveness/**
```

Relevant Files 中保持未改动、且本次回归仍通过的文件：

```text
microcode/agent/cancel.py
microcode/agent/events.py
microcode/model/messages.py
pyproject.toml
web/package.json
```

### Independent proof reruns

```text
pytest tests/test_async_graph.py -q
5 passed in 0.80s

pytest tests/test_async_graph.py tests/test_agent_events.py tests/test_lc_model.py -q
16 passed in 1.16s

pytest tests/test_agent_loop.py tests/test_lc_graph.py -q
19 passed in 1.45s

pytest tests/test_async_graph.py tests/test_agent_events.py tests/test_lc_model.py tests/test_agent_loop.py tests/test_lc_graph.py -q
35 passed in 1.68s

pytest tests/test_command_stream.py -q
7 passed in 10.33s

pytest tests/test_command_stream.py -k "cancel or timeout" -q
4 passed, 3 deselected in 5.92s

pytest tests/test_command_stream.py -k "background or still_running" -q
2 passed, 5 deselected in 4.18s

pytest tests/test_jobs.py tests/test_command_guard.py tests/test_git.py tests/test_test_runner.py tests/test_tool_timeout.py -q
42 passed in 15.74s

pytest tests/test_command_stream.py tests/test_jobs.py tests/test_command_guard.py tests/test_git.py tests/test_test_runner.py tests/test_tool_timeout.py tests/test_turn_cancel.py -q
53 passed in 25.40s

pytest tests/test_external_cancel.py -q
7 passed in 4.73s

pytest tests/test_external_cancel.py -k mcp -q
3 passed, 4 deselected in 4.60s

pytest tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py tests/test_tool_timeout.py -q
28 passed in 4.47s

pytest tests/test_external_cancel.py tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py tests/test_tool_timeout.py -q
35 passed in 8.15s

pytest tests/test_web_async_turns.py tests/test_web_turns.py tests/test_web_decisions.py -q
21 passed in 6.18s

pytest tests/test_web_async_turns.py -k concurrent_request -q
1 passed, 5 deselected in 2.35s

pytest tests/test_tui.py tests/test_repl.py tests/test_command_stream.py -q
38 passed in 11.54s

pytest tests/test_web_async_turns.py tests/test_web_turns.py tests/test_web_decisions.py tests/test_tui.py tests/test_repl.py tests/test_command_stream.py -q
59 passed in 16.89s

pytest tests/test_plan_only.py tests/test_turn_cancel.py tests/test_lc_graph.py -q
21 passed in 3.40s

pytest -q
559 passed in 117.32s (0:01:57)
```

CLI：

```text
.\.venv\Scripts\python.exe -m microcode --mock --once --no-tui "列出 microcode 目录"
No module named microcode.__main__; 'microcode' is a package and cannot be directly executed

.\.venv\Scripts\microcode.exe --mock --once --no-tui "列出 microcode 目录"
→ tool list_files {}
← list_files [ok]
[stop] no_tool_calls

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --yes --once --no-tui "/cmd python stream_demo.py"
→ tool run_command {'command': 'python stream_demo.py'}
stream-one
stream-two
← run_command [ok]
exit_code: 0
stdout:
stream-one
stream-two
```

网页：

```text
npm run build
✓ built in 183ms

服务：.\.venv\Scripts\python.exe -u -m microcode.server.main --cwd C:\Users\83596\AppData\Local\Temp\microcode-web-proof --mock
打开 http://127.0.0.1:8765
新建会话 20261223-113707
发送 /write notes.md::cancel-me -> 审批面板出现 Yes/Always/Edit/No/Cancel
点 Cancel -> 页面出现 cancelled，notes.md 不存在
发送 /cmd python stream_demo.py 并批准
命令仍为 Running 时页面出现 stream-one，此时还没有 stream-two
结束后出现 Ran、exit_code: 0，以及 stream-one / stream-two
文件树、编辑区和对话区仍在
```

任务原文网页命令是 `--cwd .`。为避免把证明脚本写进仓库，本次与实现证明一样，改在临时目录启动服务。

### File checks

- 任务清单 Relevant Files 均存在。
- `microcode/agent/loop.py` 的现有 `for` 循环体相对 `2fe9cd1` 未改。
- `microcode/app/main.py` 仍在 CLI 启动后调用 `connect_mcp`。
- `microcode/server/app.py` 与 `microcode/server/turns.py` 不含 `connect_mcp`。
- 超时数字保持：`run_command` 30/120，`test_runner` 60/180，`git` 30，`await_job` 120/120，`web_fetch` 20，`web_search` 15，MCP 60。
- 证明文件中未发现 API key、token、password。
- `git diff HEAD -- pyproject.toml web/package.json` 无输出。

**Validation Completed:** 2026-12-23 7:45 PM UTC+8  
**Validation Performed By:** Grok 4.7
