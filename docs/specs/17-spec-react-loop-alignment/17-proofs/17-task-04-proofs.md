# Task 04 Proofs - 异常调用检测、`loop_detected` 停止与文档回归

## 任务摘要

本任务新增共享异常检测模块 `microcode/agent/loop_guard.py`，在默认 LangGraph 引擎与同步 `loop` 引擎中复用同一规则：连续 3 次未知工具调用，或连续 3 次相同 `toolName + input` 且结果失败的调用，第 3 次结果写回消息、发出 `tool_result` 并写入 tape 后立即结束回合，不调用模型、不执行后续批次。新增停止原因 `loop_detected` 映射到现有状态词 `Failed`，并在说明消息、tape、事件流与 CLI/TUI/网页消费端保持一致。同步更新 `README.md` 与 `docs/design.md`，记录有序并发批次、`usage`/`duration_ms` 事件、`environment`/`plan-mode` 提示模块、消息层日期注入与 `loop_detected` 状态映射。

## 本任务证明内容

- `loop_guard` 维护连续未知工具计数与连续相同失败调用计数，阈值为 3；未知工具判定只认 `Unknown tool:` 结果，隐藏 MCP 工具的“先 ToolSearch”提示不计入未知计数；任何非未知工具结果重置未知计数，成功结果重置失败计数，失败签名使用 `toolName + json.dumps(input, sort_keys=True, ensure_ascii=False)`，键顺序不同视为同一签名，签名变化从 1 重新计数。
- 图引擎 `TurnState` 初始化并保留 `loop_guard` 状态；串行 `tool_node` 与并行 `join_tools` 按模型调用顺序逐个应用结果；第 3 次异常结果后追加并持久化助手说明、`on_assistant_message` 输出、发出 `final` 与 `stop(reason="loop_detected")`、tape 记录 `loop_detected`，同一响应后续写工具批次不执行。
- 脚本模型连续 3 轮未知工具、连续 3 次相同失败调用、2 次后成功或换参数重置、不同键序等价、单响应 `[未知, 未知, 未知, 写]` 提前终止、`[未知, 未知, 已知读, 未知]` 重置、隐藏 MCP 不计数、`plan_only` 拦截计入重复失败、工具异常计入重复失败以及检查点暂停恢复保留计数、新回合重置计数均由测试验证。
- 同步 `loop` 引擎连续 3 次未知工具提前终止并返回与图引擎相同的说明消息，2 次以内异常仍返回错误结果让模型自我修正；传入 `on_event` 时发出对应的 `stop`/`final` 事件。
- `status_from_stop_reason("loop_detected") == "Failed"`，`reason_label("loop_detected")` 返回可读说明；CLI `_print_event`、TUI `on_event` 与网页回合完成状态均显示 `Failed`。
- 全量回归测试通过，未新增依赖，历史规格 01–16 未修改。

## 证据摘要

- 任务 4 相关证明与回归测试全部通过（113 passed）。
- 全量测试通过（953 passed in 341.06s）。
- 脚本模型 Demo 展示第 2 次后继续、第 3 次后以 `loop_detected` 停止、状态显示 `Failed` 且 tape 与助手说明一致。

## 产物：任务证明与回归测试

**证明内容：** 异常调用检测共享模块、图引擎多批次与检查点集成、同步 loop 引擎一致性、三端状态映射及文档回归均由自动化测试覆盖。  
**重要性：** 证明模型迷失时能在 3 次异常调用内提前结束回合，不执行后续写操作，并保持图/loop 引擎与既有消费端语义一致。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_loop_detection.py tests/test_agent_events.py tests/test_agent_loop.py tests/test_async_graph.py tests/test_status.py tests/test_plan_only.py tests/test_tui.py tests/test_web_turns.py tests/test_repl.py -q --tb=short
```

**结果摘要：** 113 个测试全部通过，覆盖 Task 4 新增测试与事件、循环、异步图、状态、计划模式、TUI、网页和 CLI 回归。

```text
........................................................................ [ 63%]
.........................................                                [100%]
113 passed in 20.66s
```

## 产物：全量测试与文档回归

**证明内容：** 所有新增与既有测试通过，`README.md` 与 `docs/design.md` 已同步记录本次规格全部四项增量能力，未修改历史规格 01–16。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

**结果摘要：** 全量 953 个测试通过，耗时 341.06s，无新增第三方依赖。

```text
........................................................................ [  7%]
...
........................................................................ [ 98%]
.................                                                        [100%]
953 passed in 341.06s (0:05:41)
```

## 产物：脚本模型 `loop_detected` Demo

**证明内容：** 在临时目录使用脚本模型连续请求不存在的工具，验证前 2 次回合继续、第 3 次后以 `loop_detected` 提前终止，tape 记录停止原因，状态映射为 `Failed`，助手说明已输出。  
**重要性：** 直观展示异常调用检测的实际停止行为、说明文案与状态映射。

**结果摘要：** 模型仅被调用 3 次，产生 3 条 `Unknown tool: missing_tool` 结果；第 3 次后发出 `stop(reason="loop_detected", detail="unknown_tool")`，状态映射为 `Failed`，助手说明为统一文案，tape 记录 `loop_detected`。

```text
model_calls: 3
tool_results: ['Unknown tool: missing_tool', 'Unknown tool: missing_tool', 'Unknown tool: missing_tool']
last_message: Stopped early because of repeated abnormal tool calls: 3 consecutive unknown tools or 3 identical failed calls.
stop_reason: loop_detected detail: unknown_tool
status: Failed
status_reason: Stopped after repeated abnormal tool calls
tape_stop: {'ts': '2026-12-29T04:34:38Z', 'session': 'demo', 'kind': 'stop', 'reason': 'loop_detected', 'detail': 'unknown_tool'}
assistant_callback: ['Stopped early because of repeated abnormal tool calls: 3 consecutive unknown tools or 3 identical failed calls.']
matches_constant: True
```

## 审查结论

任务 4.0 已满足规格第 4 单元：异常调用检测规则在共享模块中统一实现并在图引擎与同步 loop 引擎复用，阈值 3 的终止行为、检查点保留、事件/tape/助手消息、状态映射与三端展示均已验证，文档与全量回归通过。
