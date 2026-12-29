# Task 03 Proofs - 工具并发安全声明与有序并发分批

## 任务摘要

本任务为工具层补齐显式并发安全声明，并在 LangGraph 编排层落地严格有序的并发分批调度：相邻并发安全调用合并为一个并行批，每个不安全调用单独成批，批次与批内顺序均保持模型返回顺序。`ToolDefinition` / `make_tool` 新增 `is_concurrency_safe(input_data) -> bool`，未声明时默认返回 `False`；只读内置工具声明安全，`Agent` 仅对非后台且属于 `PLAN_ONLY_AGENT_TYPES`（`explore`、`plan`）的调用声明安全；未知工具、MCP 工具、`Bash`、`git` 与未声明工具默认串行。

## 本任务证明内容

- `plan_tool_batches(calls, is_safe)` 按模型返回顺序线性扫描：`[Read, Read, Edit, Read, Read]` 切为 `[[Read, Read], [Edit], [Read, Read]]`，`[Read, Edit, Read]` 切为 `[[Read], [Edit], [Read]]`，空列表、单调用、全安全、全不安全与 `Agent` 条件安全均按约定分批。
- `list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`、`ToolSearch` 声明并发安全；`Agent(subagent_type="explore")` 与 `Agent(subagent_type="plan")` 非后台时安全，`Agent(subagent_type="general")` 与后台 `Agent` 不安全；未知工具、`Bash`、`git` 与 MCP 工具默认不安全。
- `TurnState` 使用有序批次队列与当前批状态，`model_node` 产出批次后仅调度第一批，`after_model` 仅在当前批包含至少 2 个并发安全调用时通过 `Send("run_tool", ...)` 并行扇出，`tool_node` 与 `join_tools` 完成当前批后继续调度下一批，全部批次完成后才返回模型。
- `[Read, Edit, Read]` 严格按模型顺序执行；`[Read, Edit, Read, Read]` 执行写后并行尾批；三个只读调用并发执行并按调用顺序写回结果与事件；模型仅在全部批次完成后收到一次结果并继续。
- 并行批或批间中断时结果按调用顺序输出且后续批次不执行；`plan_only=True` 下多批写调用按序拦截；未知工具与异常作为单调用批次按序处理；多批场景不触发图递归上限，`max_steps` 仍按模型轮次计数；同步 `loop` 引擎保持模型顺序串行执行。
- `README.md` 已同步为严格有序的并发分批说明。

## 证据摘要

- 任务 3 相关证明与回归测试全部通过（58 passed）。
- 脚本模型与带时间戳工具 Demo 验证了“读 → 写 → 读”严格串行、三个只读调用并发执行，以及“读 → 写 → 两个读并行”的执行日志与结果顺序。

## 产物：任务证明与回归测试

**证明内容：** 工具并发安全声明、纯函数分批规划、LangGraph 有序批次调度、中断与边界场景以及同步 `loop` 引擎一致性均由自动化测试覆盖。  
**重要性：** 证明只读并发与写操作串行在模型返回顺序约束下同时成立，未知或未声明工具不会被误并行，多批调用不会提前触发递归限制。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_scheduling.py tests/test_tool_batch.py tests/test_async_graph.py tests/test_lc_graph.py tests/test_plan_only.py -q
```

**结果摘要：** 58 个测试全部通过，覆盖新增调度与批次测试以及异步图、LangGraph、计划模式既有回归。

```text
..........................................................               [100%]
58 passed in 7.47s
```

## 产物：脚本模型有序调度 Demo

**证明内容：** 在真实 LangGraph 引擎下运行脚本模型，工具记录开始与结束时间戳，验证“读 → 写 → 读”不重叠且严格按序，多个只读调用时间区间重叠并发执行，结果按调用顺序写回。

**重要性：** 直观展示严格有序批次与相邻只读并发的实际执行时序，而非仅验证规划结果。

**结果摘要：** “读 → 写 → 读”场景 A → B → C 依次开始，区间无重叠，模型仅调用 2 轮；三个只读场景 A、B、C 同时开始并全部完成后按 A、B、C 顺序返回；写后并行尾批场景 A → B → (C、D 并行)，结果顺序为 A、B、C、D。

```text
=== read -> write -> read strict order ===
model_rounds: 2
start A @ 664170.437
end   A @ 664170.488
start B @ 664170.492
end   B @ 664170.542
start C @ 664170.547
end   C @ 664170.597
results: ['read_file:A', 'edit_file:B', 'read_file:C']
overlap: False
=== three reads concurrent ===
model_rounds: 2
start A @ 664170.615
start B @ 664170.616
start C @ 664170.617
end   C @ 664170.698
end   A @ 664170.698
end   B @ 664170.698
results: ['read_file:A', 'read_file:B', 'read_file:C']
overlap: True
=== read -> write -> read -> read tail concurrent ===
model_rounds: 2
start A @ 664179.391
end   A @ 664179.441
start B @ 664179.445
end   B @ 664179.495
start C @ 664179.501
start D @ 664179.501
end   C @ 664179.551
end   D @ 664179.552
results: ['read_file:A', 'edit_file:B', 'read_file:C', 'read_file:D']
```

## 审查结论

任务 3.0 已满足规格第 3 单元：并发安全声明覆盖工具层与统一查询入口，批次规划纯函数按模型顺序切分，LangGraph 通过有序批次队列实现严格顺序与相邻只读并发，并完成中断、`plan_only`、未知工具、异常、递归上限与 `max_steps` 语义回归。
