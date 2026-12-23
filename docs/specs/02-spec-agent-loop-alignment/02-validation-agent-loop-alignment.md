# 02-validation-agent-loop-alignment.md

## 1) Executive Summary

- **Overall:** PASS
- **Gates tripped:** 无
- **Implementation Ready:** Yes。四个演示单元的功能需求本次全部复核通过，任务清单中的证明命令可复跑，当前分支相对规格 02 开始前没有引入范围外的运行时代码。
- **Key metrics:**
  - Functional Requirements Verified: 30/30（100%）
  - Proof Artifacts Working: 任务清单中的 30 项证明本次全部复跑通过
  - Files Changed vs Expected: 核心实现文件都能映射到任务或功能需求；规划期 Relevant Files 中未改动的回归文件和依赖文件保持原样

本次验证在提交 `3dc1d4e` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI、网页控件和全量 `pytest`。默认图路径的事件、读/写批次、plan-only 和取消行为与规格一致。`MICROCODE_AGENT_ENGINE=loop` 的循环体没有改写。

## 2) Coverage Matrix

### Functional Requirements

| Requirement ID/Name | Status | Evidence |
| --- | --- | --- |
| FR-1 默认图路径继续按 ReAct 运转：有工具则回填后再请求模型，无工具则结束 | Verified | `pytest tests/test_agent_events.py`：6 passed；`test_react_ends_without_tools_and_continues_after_tool_results` |
| FR-2 等完整响应和完整工具参数后再执行工具 | Verified | 同上；`test_tools_wait_for_complete_streamed_response` |
| FR-3 循环发出用户消息、thinking、模型文本、工具开始、工具结果、最终回复、错误 | Verified | `pytest tests/test_agent_events.py -k events`：6 passed；`test_events_include_user_text_tools_and_final` |
| FR-4 CLI、TUI、网页都能看到上述事件 | Verified | CLI `--mock` 看到 `list_files` 过程和 `[stop] no_tool_calls`；`pytest tests/test_tui.py -k events`：1 passed；`pytest tests/test_web_turns.py -k events`：1 passed；浏览器回合显示用户消息、`list_files` 和最终回复 |
| FR-5 有 thinking 才发 thinking 事件，回放内容不被改写 | Verified | `pytest tests/test_agent_events.py -k thinking`：1 passed |
| FR-6 终止原因能区分无工具调用、供应商结束原因、最大轮数、取消、出错 | Verified | `pytest tests/test_agent_events.py -k stop_reason`：2 passed |
| FR-7 供应商没有结束原因字段时，仍按无工具调用结束且不报错 | Verified | 同上；`test_stop_reason_covers_end_max_cancel_error_and_missing_provider_field` |
| FR-8 loop 引擎保持现状 | Verified | `pytest tests/test_agent_loop.py tests/test_lc_graph.py`：19 passed；`loop.py` 的 `for` 循环体相对 `4991db2` 未改，只转发图路径参数并增加 `_interrupt_calls` |
| FR-9 读类仅包括现有六人名单 | Verified | `microcode/tools/task.py` 中 `READ_ONLY_TOOLS` 仍为这六个名字；该文件相对 `4991db2` 无 diff |
| FR-10 名单外工具一律视为写类 | Verified | `pytest tests/test_tool_batch.py -k write_class`：1 passed |
| FR-11 同一批多个读类先并发执行 | Verified | `pytest tests/test_tool_batch.py -k read_parallel`：1 passed |
| FR-12 写类在该批读类完成后按原顺序串行 | Verified | `pytest tests/test_tool_batch.py -k mixed_batch`：1 passed |
| FR-13 回填结果保持模型原来的调用顺序 | Verified | `read_parallel` 与 `mixed_batch` 用例都断言回填顺序 |
| FR-14 单工具或没有可并发的多个读类时保持现有执行方式 | Verified | `pytest tests/test_tool_batch.py -k single_tool`：1 passed；`pytest tests/test_lc_graph.py -k test_read_only_tools_run_in_parallel_and_keep_call_order`：1 passed |
| FR-15 并发只改变读类时机，工具仍须参数完整后执行 | Verified | FR-2 与 FR-14 的证明同时覆盖 |
| FR-16 plan-only 与 `/mode read` 分开，并跟随当前会话 | Verified | `tests/test_plan_only.py`、`tests/test_session.py` 通过；CLI `/plan` 会话能显示开关 |
| FR-17 CLI / TUI 用 `/plan`，网页有对应控件 | Verified | CLI 依次显示 off / on / off；`tests/test_tui.py` 含 `/plan` 用例；浏览器点 On 显示 `Plan only: on`，点 Off 显示 `Plan only: off` |
| FR-18 plan-only 只跑读类，写类拦截且不改工作区 | Verified | `pytest tests/test_plan_only.py -k intercept`：1 passed |
| FR-19 `/mode read` 现有含义不变 | Verified | `pytest tests/test_permissions.py`：16 passed |
| FR-20 回合结束交出有序计划清单和最终规划说明 | Verified | `pytest tests/test_plan_only.py -k plan_list`：2 passed |
| FR-21 批准只记录认可，不关闭 plan-only，也不自动写文件 | Verified | `pytest tests/test_plan_only.py -k approve`：1 passed |
| FR-22 真正改动须先关闭 plan-only，再发送继续执行的消息 | Verified | `pytest tests/test_plan_only.py -k continue_after_off`：1 passed |
| FR-23 拒绝或未明确批准后保持 plan-only 打开 | Verified | `pytest tests/test_plan_only.py -k reject`：1 passed |
| FR-24 计划清单只用于展示和审批，plan-only 期间不得执行 | Verified | `intercept` 与 `plan_list` 用例通过 |
| FR-25 三端都能在模型生成、工具执行、审批或提问等待中取消 | Verified | `pytest tests/test_turn_cancel.py` 四个取消子集通过；网页取消子集 4 passed；浏览器审批等待中点 Cancel 后回合结束 |
| FR-26 取消后保留已完成结果，未完成调用记为取消 | Verified | `pytest tests/test_turn_cancel.py -k cancel_during_tool`：1 passed |
| FR-27 取消后会话可继续对话，不留下半截未记录的成功写入 | Verified | `pytest tests/test_turn_cancel.py -k session_consistent`：1 passed；浏览器取消写入后 `notes.md` 不存在 |
| FR-28 晚到的同步工具结果不得改写已结束的本轮 | Verified | `cancel_during_tool` 断言晚到标记不改写消息 |
| FR-29 现有超时保持不变，且与取消可区分 | Verified | `pytest tests/test_tool_timeout.py tests/test_tools.py -k timeout`：10 passed；超时文案仍是 `{name} timed out after {shown} seconds.`，取消文案是 `Interrupted by user.` |
| FR-30 Ctrl+C 仍能结束当前轮，并与取消终止原因一致 | Verified | `pytest tests/test_tool_errors.py -k interrupt tests/test_lc_graph.py -k interrupt`：4 passed；`tests/test_tui.py` 覆盖忙碌时 Ctrl+C 取消 |

### Repository Standards

| Standard Area | Status | Evidence & Compliance Notes |
| --- | --- | --- |
| Coding Standards | Verified | 继续使用 `microcode/` 包结构、默认图路径、现有 `ToolRegistry` / `ToolContext` |
| Testing Patterns | Verified | 新测试位于 `tests/test_*.py`，用仓库 `.venv` 运行 pytest，不联网、不调用真实模型 |
| Quality Gates | Verified | 全量 `pytest`：531 passed；`web/` 下 `npm run build` 成功 |
| Documentation | Verified | 规格、任务、审计、四份证明和本验证报告都在 `docs/specs/02-spec-agent-loop-alignment/` |
| Dependencies | Verified | `git diff 4991db2 -- pyproject.toml web/package.json` 无输出；未新增第三方依赖 |

### Proof Artifacts

| Unit/Task | Proof Artifact | Status | Verification Result |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_agent_events.py` | Verified | 6 passed |
| 1.0 | `pytest tests/test_agent_events.py -k events` | Verified | 6 passed。模块名含 `events`，因此该过滤会选中整个文件 |
| 1.0 | `pytest tests/test_agent_events.py -k thinking` | Verified | 1 passed |
| 1.0 | `pytest tests/test_agent_events.py -k stop_reason` | Verified | 2 passed |
| 1.0 | `pytest tests/test_web_turns.py -k events` | Verified | 1 passed |
| 1.0 | `pytest tests/test_tui.py -k events` | Verified | 1 passed |
| 1.0 | CLI `--mock` 过程输出 | Verified | 看到 `list_files` 过程和最终回复，并以 `no_tool_calls` 结束 |
| 1.0 | loop / 图路径回归 | Verified | 19 passed |
| 2.0 | `read_parallel` / `mixed_batch` / `write_class` / `single_tool` | Verified | 各 1 passed |
| 2.0 | 原有整批只读并行 | Verified | 1 passed |
| 3.0 | `intercept` / `plan_list` / `approve` / `continue_after_off` / `reject` | Verified | `plan_list` 2 passed，其余各 1 passed |
| 3.0 | CLI `/plan`、`/plan on`、`/plan off` | Verified | 先显示关闭，打开后显示打开，关闭后再次显示关闭 |
| 3.0 | 网页 plan 用例和控件 | Verified | 2 passed；浏览器 On/Off 切换成功，三栏布局保持 |
| 3.0 | `pytest tests/test_permissions.py` | Verified | 16 passed |
| 4.0 | `cancel_during_model` / `cancel_during_tool` / `session_consistent` / `cancel_during_wait` | Verified | 各 1 passed |
| 4.0 | 现有超时子集 | Verified | 10 passed |
| 4.0 | 网页非等待状态取消 | Verified | 4 passed；浏览器进行中出现 Cancel，审批 Cancel 后文件未写入 |
| 4.0 | Ctrl+C / interrupt 回归 | Verified | 4 passed |
| 4.0 | 全量 `pytest` 与依赖不变 | Verified | 531 passed；`pyproject.toml` 无 diff |

## 3) Validation Issues

| Severity | Issue | Impact | Recommendation |
| --- | --- | --- | --- |
| MEDIUM | 任务 1.0 的 `pytest tests/test_agent_events.py -k events` 会因模块名匹配选中该文件全部 6 个测试。证明文件已改用 `test_events_include_user_text_tools_and_final`，并注明了这一点。本次两种跑法都通过。 | 审阅者若只看 `-k events` 的数量，会以为过滤没有收窄。 | 后续证明命令可继续写具体测试名。 |
| MEDIUM | 任务 1.9 规定套件在 1.0 证明中是 53 个测试，本次复跑是 56 个；任务 3.10 规定套件从 72 个变为 73 个。原因是后续任务给 `tests/test_tui.py`、`tests/test_web_turns.py` 追加了用例。这些命令本次仍然通过。 | 旧证明数字和当前套件对不上。 | 如需材料与当前套件完全一致，可在旧证明里补一句后续任务追加了用例。 |
| LOW | 规划期 Relevant Files 没有列出后来新增或改动的 `microcode/agent/events.py`、`microcode/server/sessions.py`、`microcode/tui/keys.py`、`microcode/tui/state.py`、`web/src/App.css`。这些文件分别对应统一事件、网页 plan-only 字段、TUI 取消和取消按钮样式。 | 文件清单和实际改动不完全重合，但不妨碍需求复核。 | 合并前如需清单一致，可把这些文件补进任务说明。 |
| LOW | 任务 3.0 和 4.0 的提交说明能对应功能，但没有使用 `Related to T[task-number] in Spec 02` 句式。任务 1.0 和 2.0 使用了该句式。 | 不影响功能验证。 | 后续提交如需更整齐，可补任务编号。 |
| LOW | 网页输入框在回合刚开始、`turnId` 尚未返回时，Cancel 会短暂处于禁用。审批面板上的 Cancel 和网页取消接口测试覆盖了进行中的取消。 | 不影响“进行中可以取消”的验收。 | 若要消除这一瞬间，可在发出回合请求后立刻允许取消。 |
| LOW | 工作区仍有未跟踪的规格 01 验证报告和 `evaluation/reports/`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 02。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。未列入 Relevant Files 的核心改动都能映射到本规格任务，不构成 GATE D1。

## 4) Evidence Appendix

### Git commits analyzed

| Commit | Summary | Mapping |
| --- | --- | --- |
| `6819160` | feat: emit unified graph events and stop reasons | Task 1.0 |
| `c059833` | docs: mark spec 02 task 1.0 complete | Task 1.0 |
| `5f1c7cb` | feat: run mixed tool batches as parallel reads then serial writes | Task 2.0 |
| `f966587` | docs: mark spec 02 task 2.0 complete | Task 2.0 |
| `2528cb6` | feat: add session plan-only switch with write intercept and plan approval | Task 3.0 |
| `e7abc30` | docs: mark spec 02 task 3.0 complete | Task 3.0 |
| `8729ace` | feat: cancel a running turn from CLI, TUI, and web | Task 4.0 |
| `3dc1d4e` | docs: mark spec 02 task 4.0 complete | Task 4.0 |

当前分支：`cursor/langgraph-web-ui`  
HEAD：`3dc1d4e`  
对照基线：`4991db2`（规格 01 拆分完成后的分支顶端）  
工作区：验证报告尚未提交。本地仍有未跟踪的规格 01 验证报告和 `evaluation/reports/`。

### Current branch diff vs `4991db2`

核心实现：

```text
microcode/agent/cancel.py
microcode/agent/events.py
microcode/agent/graph.py
microcode/agent/loop.py
microcode/app/main.py
microcode/app/repl.py
microcode/model/langchain.py
microcode/model/messages.py
microcode/model/mock.py
microcode/server/app.py
microcode/server/sessions.py
microcode/server/turns.py
microcode/session/plan.py
microcode/session/store.py
microcode/tools/registry.py
microcode/tui/app.py
microcode/tui/commands.py
microcode/tui/keys.py
microcode/tui/state.py
microcode/types.py
web/src/App.jsx
web/src/App.css
```

本规格测试与支持文件：

```text
tests/test_agent_events.py
tests/test_agent_loop.py
tests/test_lc_model.py
tests/test_plan_only.py
tests/test_repl.py
tests/test_session.py
tests/test_tool_batch.py
tests/test_tui.py
tests/test_turn_cancel.py
tests/test_web_commands.py
tests/test_web_decisions.py
tests/test_web_turns.py
docs/specs/02-spec-agent-loop-alignment/**
```

Relevant Files 中保持未改动、且本次回归仍通过的文件：

```text
microcode/tools/task.py
tests/test_lc_graph.py
tests/test_permissions.py
tests/test_tool_timeout.py
tests/test_tool_errors.py
pyproject.toml
web/package.json
```

### Independent proof reruns

```text
pytest tests/test_agent_events.py -q
6 passed in 0.92s

pytest tests/test_agent_events.py -k events -q
6 passed in 0.90s

pytest tests/test_agent_events.py -k thinking -q
1 passed, 5 deselected in 0.81s

pytest tests/test_agent_events.py -k stop_reason -q
2 passed, 4 deselected in 0.81s

pytest tests/test_web_turns.py -k events -q
1 passed, 5 deselected in 1.23s

pytest tests/test_tui.py -k events -q
1 passed, 19 deselected in 0.86s

pytest tests/test_agent_loop.py tests/test_lc_graph.py -q
19 passed in 1.46s

pytest tests/test_agent_events.py tests/test_web_turns.py tests/test_tui.py tests/test_lc_model.py tests/test_agent_loop.py tests/test_lc_graph.py -q
56 passed in 3.66s

pytest tests/test_tool_batch.py -k read_parallel -q
1 passed, 3 deselected in 0.96s

pytest tests/test_tool_batch.py -k mixed_batch -q
1 passed, 3 deselected in 0.99s

pytest tests/test_tool_batch.py -k write_class -q
1 passed, 3 deselected in 1.03s

pytest tests/test_tool_batch.py -k single_tool -q
1 passed, 3 deselected in 1.15s

pytest tests/test_lc_graph.py -k test_read_only_tools_run_in_parallel_and_keep_call_order -q
1 passed, 10 deselected in 0.96s

pytest tests/test_tool_batch.py tests/test_lc_graph.py -q
15 passed in 2.37s

pytest tests/test_plan_only.py -k intercept -q
1 passed, 5 deselected in 0.92s

pytest tests/test_plan_only.py -k plan_list -q
2 passed, 4 deselected in 1.03s

pytest tests/test_plan_only.py -k approve -q
1 passed, 5 deselected in 0.93s

pytest tests/test_plan_only.py -k continue_after_off -q
1 passed, 5 deselected in 0.93s

pytest tests/test_plan_only.py -k reject -q
1 passed, 5 deselected in 1.01s

pytest tests/test_web_commands.py tests/test_web_turns.py -k plan -q
2 passed, 14 deselected in 1.29s

pytest tests/test_permissions.py -q
16 passed in 1.19s

pytest tests/test_plan_only.py tests/test_permissions.py tests/test_session.py tests/test_repl.py tests/test_tui.py tests/test_web_commands.py tests/test_web_turns.py -q
73 passed in 3.69s

pytest tests/test_turn_cancel.py -k cancel_during_model -q
1 passed, 3 deselected in 1.04s

pytest tests/test_turn_cancel.py -k cancel_during_tool -q
1 passed, 3 deselected in 1.34s

pytest tests/test_turn_cancel.py -k session_consistent -q
1 passed, 3 deselected in 1.52s

pytest tests/test_turn_cancel.py -k cancel_during_wait -q
1 passed, 3 deselected in 0.94s

pytest tests/test_tool_timeout.py tests/test_tools.py -k timeout -q
10 passed, 27 deselected in 4.13s

pytest tests/test_web_turns.py tests/test_web_decisions.py -k cancel -q
4 passed, 10 deselected in 1.61s

pytest tests/test_tool_errors.py -k interrupt tests/test_lc_graph.py -k interrupt -q
4 passed, 14 deselected in 0.90s

pytest tests/test_turn_cancel.py tests/test_tool_timeout.py tests/test_tools.py tests/test_tool_errors.py tests/test_lc_graph.py tests/test_web_turns.py tests/test_web_decisions.py -q
73 passed in 9.54s

pytest -q
531 passed in 95.53s (0:01:35)
```

CLI mock：

```text
.\.venv\Scripts\microcode.exe --once --mock --no-tui --yes "列出 microcode 目录"
→ tool list_files {}
← list_files [ok]
[stop] no_tool_calls
Workspace contents:
...
exit 0
```

CLI plan：

```text
/plan -> plan-only: off
/plan on -> plan-only: on
/plan -> plan-only: on
/plan off -> plan-only: off
```

`/exit` 后进程以 1 结束，因为最后一条消息不是 assistant。这是现有 REPL 收口，任务 3.0 证明里已经记录。

网页：

```text
npm run build
✓ built in 203ms
dist/assets/index-DyJeSF7j.css
dist/assets/index-D-b-Umwl.js

浏览器 http://127.0.0.1:8765/
新建会话 20261223-065654
On -> Plan only: on
Off -> Plan only: off
发送 list the workspace -> 显示用户消息、list_files 和最终回复；进行中出现 Cancel
发送 /write notes.md::cancel-check -> 审批面板出现 Yes/Always/Edit/No/Cancel
点 Cancel -> 面板关闭，记录 cancelled，notes.md 不存在
文件树、编辑区和对话区仍在
```

### File checks

- 任务清单 Relevant Files 均存在。
- `READ_ONLY_TOOLS` 仍是六个读类名字。
- 网页取消接口在回合已结束后仍返回 409，文案是 `Turn {id} is not running`。
- 证明文件中未发现 API key、password 或真实密钥。
- `git diff 4991db2 -- pyproject.toml web/package.json microcode/tools/task.py` 无输出。

**Validation Completed:** 2026-12-23 3:00 PM UTC+8  
**Validation Performed By:** Grok 4.7
