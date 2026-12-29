# Spec 17 验证报告 - ReAct 范式与 Agent Loop 实践对齐

## 概览

- 规格：`docs/specs/17-spec-react-loop-alignment/17-spec-react-loop-alignment.md`
- 问题澄清：`docs/specs/17-spec-react-loop-alignment/17-questions-1-react-loop-alignment.md`（全部按推荐项 1A、2A、3A、4A、5A 执行）
- 任务清单：`docs/specs/17-spec-react-loop-alignment/17-tasks-react-loop-alignment.md`（单元 1.0–4.0，4 个父任务、17 项子任务已全部勾选）
- 实现提交：`4691ba2..afa1efe`（`2280f6d`、`a5f4fb9`、`1531609`、`afa1efe`）
- 验证日期：2026-12-29
- 结论：**通过**。4 个单元的功能需求、证明测试与 Demo 均已完成；全量回归 `953 passed`；未新增第三方依赖；历史规格 01–16 未修改。

## 证明测试结果

| 单元 | 证明文件 | 命令 | 结果 |
| --- | --- | --- | --- |
| 1.0 事件流补齐 `usage` 与工具耗时 | `17-proofs/17-task-01-proofs.md` | `.\.venv\Scripts\python.exe -m pytest tests/test_agent_events.py tests/test_agent_loop.py tests/test_async_graph.py tests/test_web_turns.py -q --tb=short` | 36 passed in 16.22s |
| 2.0 稳定环境提示、`plan-mode` 模块与消息层日期 | `17-proofs/17-task-02-proofs.md` | `.\.venv\Scripts\python.exe -m pytest tests/test_instructions.py tests/test_prompt_context.py tests/test_plan_only.py tests/test_repl.py tests/test_tui.py -q --tb=short` | 72 passed in 18.12s |
| 3.0 工具并发安全声明与有序并发分批 | `17-proofs/17-task-03-proofs.md` | `.\.venv\Scripts\python.exe -m pytest tests/test_tool_scheduling.py tests/test_tool_batch.py tests/test_async_graph.py tests/test_lc_graph.py tests/test_plan_only.py -q --tb=short` | 58 passed in 9.49s |
| 4.0 异常调用检测、`loop_detected` 停止与文档回归 | `17-proofs/17-task-04-proofs.md` | `.\.venv\Scripts\python.exe -m pytest tests/test_loop_detection.py tests/test_agent_events.py tests/test_agent_loop.py tests/test_async_graph.py tests/test_status.py tests/test_plan_only.py tests/test_tui.py tests/test_web_turns.py -q --tb=short` | 95 passed in 19.98s |

各任务证明文件中的 Demo 均已执行并记录：事件流 `usage`/耗时、提示副本日期与持久化原文、时间戳有序调度与只读并发、`loop_detected` 提前终止与 `Failed` 状态。

## 全量回归

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

**结果：**

```text
........................................................................ [  7%]
...
........................................................................ [ 98%]
.................                                                        [100%]
953 passed in 343.64s (0:05:43)
```

退出码 0，无失败、无跳过（`-q` 汇总）。

## 实现要点核对

### 单元 1.0：事件流与工具耗时

- `microcode/types.py` 的 `AgentEvent` 新增 `usage` 类型及 `model / input_tokens / output_tokens / total_input_tokens / total_output_tokens / calls / estimated / duration_ms` 可选字段；现有事件类型、字段与回调签名未删除或重命名。
- 默认 LangGraph 引擎每次成功模型调用后恰好发出一次 `usage` 事件，优先使用 `AgentStep.usage`，缺失时用 `estimate_tokens` 估算并标记 `estimated=True`；传入 `UsageLedger` 时累计值与 ledger 一致，未传入时按回合从 0 累计；上下文溢出重试只为最终成功调用发出一次。
- 串行 `tool_node`、并行 `run_tool` + `join_tools`、`plan_only` 拦截、未知工具与工具异常五条路径的 `tool_result` 均携带非负整数 `duration_ms`；`on_tool_start` / `on_tool_result` 回调签名不变。
- CLI `_print_event` 与 TUI `on_event` 安全忽略新事件类型与附加字段；网页 `_emit_agent_event` 将 `usage` 透传为同名 SSE 事件。

### 单元 2.0：提示模块与消息层日期

- `microcode/agent/prompt.py` 新增 `environment` 模块（优先级 20）与 `plan-mode` 模块（优先级 70，仅 `plan_only=True` 装配）；`environment` 包含规范化绝对 `cwd`、操作系统名称与默认 shell（POSIX `/bin/sh`、Windows `cmd.exe`），不含日期、时间或随机值，连续构造逐字节稳定。
- CLI 启动与恢复、REPL `/init` 重建及 `_prepare_user_turn` 均传入当前 `plan_only`；`/plan off` 后下一轮移除模块，恢复会话按 `session.plan_only` 保留模块；节点级写工具硬拦截保持不变。
- `microcode/agent/date_context.py` 的纯函数将 `Current date: YYYY-MM-DD (Weekday)` 追加到请求副本最后一条 `user` 消息末尾，默认图引擎与同步 `loop` 引擎共用；无 `user` 消息时原样返回，不原地修改输入。
- 系统提示、消息历史、SQLite、tape、事件与 UI 转写均保持原文；跨天时系统提示逐字节相同，仅请求副本日期变化；离线 `MockModelAdapter` 解析命令前剥离合成日期后缀。

### 单元 3.0：并发安全声明与有序批次

- `ToolDefinition` / `make_tool` 支持 `is_concurrency_safe(input_data) -> bool`（默认 `False`）；`tool_to_langchain` 保留声明并提供 `ToolRegistry.is_concurrency_safe(name, input_data)` 统一查询；未知工具、MCP 工具、`Bash`、`git` 与未声明工具默认不安全。
- `list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`、`ToolSearch` 声明并发安全；`Agent` 仅对非后台且 `subagent_type` 属于 `PLAN_ONLY_AGENT_TYPES`（`explore`、`plan`）声明安全。
- `microcode/agent/scheduling.py` 的 `plan_tool_batches(calls, is_safe)` 按模型返回顺序线性扫描：相邻安全调用合并为并行批，每个不安全调用单独成批；`[Read, Read, Edit, Read, Read]` 切为 3 批，`[Read, Edit, Read]` 切为严格顺序三批。
- `TurnState` 维护 `pending` 当前批与 `batches` 批次队列；`after_model` 仅在当前批至少 2 个安全调用时通过 `Send("run_tool", ...)` 并行扇出，`tool_node` 与 `join_tools` 完成当前批后继续下一批，全部批次完成才回到模型；旧“混合批次提前并行读”策略及辅助函数已移除。
- 图递归上限调整为 `max(max_steps * 128 + 128, 512)`，`max_steps` 仍按模型轮次计数；并行批结果按调用顺序写回，检查点暂停/恢复保留未完成调用与队列；同步 `loop` 引擎按模型顺序串行执行。

### 单元 4.0：异常调用检测与文档回归

- `microcode/agent/loop_guard.py` 统一维护连续未知工具计数与连续相同失败调用计数，阈值均为 3；未知工具只匹配 `Unknown tool:` 结果，隐藏 MCP 的“先 ToolSearch”提示不计入；任何已知工具结果重置未知计数，成功结果重置失败计数；失败签名使用 `toolName + json.dumps(input, sort_keys=True, ensure_ascii=False)`，键序不同视为同一签名。
- 图引擎 `TurnState.loop_guard` 新回合初始化为 0，检查点恢复保留计数；串行 `tool_node` 与并行 `join_tools` 按模型调用顺序逐个应用检测规则。
- 第 3 次异常结果写回消息、发出 `tool_result`、写入 tape 后立即结束回合：不再调用模型、不执行同一响应尚未执行的后续批次；记录 `tape.record_stop("loop_detected", ...)`，发出 `stop(reason="loop_detected")` 与 `final`，输出并持久化助手说明。
- 同步 `loop` 引擎复用同一规则，2 次以内异常仍返回错误结果允许模型自我修正；传入 `on_event` 时发出对应 `stop` / `final` 事件。
- `microcode/turn_status.py` 将 `loop_detected` 映射为 `Failed`，`reason_label` 返回可读说明；CLI `_print_event`、TUI `on_event` 与网页 `_emit_agent_event`/回合完成状态均显示 `Failed`，未新增公开状态词。
- `README.md` 与 `docs/design.md` 已记录有序并发批次、`usage`/`duration_ms` 事件、`environment`/`plan-mode` 提示模块、消息层日期注入、异常检测与 `loop_detected` 状态映射。

## 范围与兼容性核对

- **未新增依赖**：`git diff --name-only 4691ba2..HEAD -- pyproject.toml` 为空。
- **历史规格未回写**：`git diff --name-only 4691ba2..HEAD -- docs/specs` 仅包含规格 17 的 `17-tasks-react-loop-alignment.md` 与 `17-proofs/17-task-0*-proofs.md`。
- **主链路保持 LangGraph**：`StateGraph`、`Send`、条件边、checkpoint 与中断恢复继续使用；同步 `loop` 为兼容路径。
- **非目标未越界**：`max_steps` 默认值与语义未变，未新增公开状态词或权限降级策略，`READ_ONLY_TOOLS` 语义未变，`Bash`/`git`/MCP 仍默认串行，`UsageLedger` 持久化格式未变。
- **工作区说明**：所有实现与文档变更已提交并推送；本地未跟踪产物 `.cursor/`、`evaluation/reports/`、`mcp-server.pid` 不纳入规格 17 提交。
