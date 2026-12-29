# 17 澄清文档 - ReAct 范式与 Agent Loop 实践对齐

> 参考文档：`D:\ProjectStudy\理论学习：ReAct 范式与 Agent Loop.md`。该文档的 while 循环、ReAct 状态机和并发分批思路值得借鉴，但 MicroCode 保留现有 LangGraph 编排（`microcode/agent/graph.py` 的 `StateGraph`），不把主链路改回同步 while 循环。
>
> 基于代码现状，候选改进有 4 项：
> 1. 事件流补齐 `usage` 与工具耗时；
> 2. 系统提示增加稳定环境信息，并在 `plan_only` 时追加独立提示模块；
> 3. 按工具并发安全声明做**有序**并发分批，修正当前“读全部先跑、写后跑”的顺序问题；
> 4. 增加未知工具与重复调用的异常检测，提前结束迷失的回合。
>
> 下面只列 **5 个需要你拍板的点**，其余细节按每题标注的推荐项收口。请直接在对应选项前勾选（`- [ ]` 改为 `- [x]`），或直接回复“全部按推荐”。未改动的题按每题标注的推荐项执行。

## 需要你拍板的 5 个点

### 1. 本次规格的范围

`ReAct 与 Agent Loop` 文档中的多数能力（四种停止条件、AgentEvent 事件流、Plan Mode 硬拦截、ReAct 消息结构）在 MicroCode 中已有等价或更强的实现；本次只吸收 4 项增量改进。

- [x] **1A（推荐）一份规格覆盖全部 4 项**：分为 4 个可演示单元交付，分别是提示模块、事件流、有序并发分批、异常调用检测；全部在现有 LangGraph 图内增量扩展，不改回 while 循环
- [ ] 1B 只做低风险两项：事件流补齐 + 提示模块
- [ ] 1C 只做调度与异常检测：有序并发分批 + 异常调用检测
- [ ] 1D 拆成两份规格先后实施（提示/事件 17，调度/异常 18）
- [ ] 1E 其他（请说明）

**推荐 1A。** 这 4 项共享同一目标“对齐 ReAct Agent Loop 实践”，都能在现有 `TurnState`、条件边和事件发射点上独立测试；放在同一份规格里可以统一约束事件字段兼容性和停止原因，不会因为拆成两份规格产生跨规格接口漂移。

### 2. 有序并发分批与并发安全声明方式

现状：`microcode/agent/graph.py` 只判断“混合批次里是否有多于 1 个读调用”，然后用 `Send("run_tool")` 把所有读调用并行发出，写调用等读调用结束后再进入 `tool_node` 串行。因此 `[Read A, Edit B, Read C]` 会让 Read A 和 Read C 并行，早于 Edit B 执行。

- [x] **2A（推荐）工具声明并发安全 + 严格有序批次**：给工具增加并发安全声明（如 `is_concurrency_safe(input)`，默认 `False`）；把模型返回的调用列表切成连续批次，相邻的并发安全调用合并为并行批，其他调用单独串行；批次严格按模型返回顺序执行，`join_tools` 结束后路由到下一批而不是直接回 `model`
- [ ] 2B 只把 `READ_ONLY_TOOLS` 硬编码集合替换为工具声明，但仍维持“读先并行、写后串行”的现状，不强制严格交错顺序
- [ ] 2C 所有工具调用严格串行，不再使用并行
- [ ] 2D 其他（请说明）

**推荐 2A。** 这是文档中最有价值的结构改进，且完全用现有 LangGraph 的 `StateGraph`、`Send` 和条件边实现：`TurnState` 增加有序 `batches` 队列，`after_model` 只调度队首批次，`join_tools` 写回后决定继续下一批还是回到 `model`。它能避免同轮内隐藏的顺序依赖被破坏，也更利于 checkpoint 与中断恢复。

### 3. 哪些工具声明为并发安全

现状：`microcode/agents/models.py` 中的 `READ_ONLY_TOOLS` 固定包含 `list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`、`ToolSearch`；`Agent` 按子代理类型做特殊判断。

- [x] **3A（推荐）只声明现有只读集合**：上述只读工具 + 现有 `plan/explore` 只读 `Agent` 判定；`Bash`、`git`、MCP 工具和未知工具默认串行，后续再按需要逐个声明
- [ ] 3B 在 3A 基础上把 `Bash` / `git` 的只读子命令也识别为并发安全（需要参数白名单和更复杂的校验）
- [ ] 3C 所有内置工具都默认声明并发安全，仅写文件、交互、销毁类工具显式串行
- [ ] 3D 其他（请说明）

**推荐 3A。** 默认安全的并发策略可以保证 MCP 工具、未知工具以及带副作用的命令不会因为错误声明而并行执行；`Bash` 和 `git` 的同轮顺序语义（例如先写再编译、先 status 再 diff）容易被误判，先保持串行风险最低。

### 4. 异常调用检测的阈值与动作

文档的第四种停止条件指出：连续多次请求不存在的工具，说明模型已经迷失，应提前终止。现状只返回 `Unknown tool: <name>` 文本，靠 `max_steps` 兜底；反复失败的相同调用也没有检测。

- [x] **4A（推荐）连续 3 次异常即结束回合**：连续 3 次请求未知工具，或同一 `toolName + input`（规范化后）连续 3 次且结果均为错误时，提前结束当前回合；新增 stop reason `loop_detected`，状态词映射到 `Failed`，并在最终消息说明原因；单次未知工具仍按现状返回错误文本让模型自行修正
- [ ] 4B 阈值改为连续 5 次，动作同 4A
- [ ] 4C 任何同一 `toolName + input` 连续 3 次（不论成功或失败）即提前结束
- [ ] 4D 只检测未知工具，不检测重复失败调用
- [ ] 4E 其他（请说明）

**推荐 4A。** 3 次是“给模型两次自我纠正机会”的常用阈值；只在结果全部为错误时计数，可以避免把“重复读取同一文件”或“分页查询”这类正常行为误杀；计数器放在 `TurnState` 内，只需模型节点或工具节点返回字段，不需要改图结构。

### 5. 提示模块、环境信息与缓存稳定性

文档建议把工作目录、操作系统、当前时间放进 system prompt。当前最佳实践（Anthropic Prompt Caching 文档及官方技能指南，2026 年仍有效）：缓存按前缀精确匹配，system prompt 中放入时间戳、当前时刻等每次请求变化的内容会让后续整段前缀缓存失效。

- [x] **5A（推荐）稳定环境进 system，日期进消息层**：system prompt 新增独立 `environment` 模块（工作目录、操作系统、shell），优先级在 `base` 之后；当前日期不写入 system prompt，而是在用户消息内容中附带当天日期或日期变化提醒；`plan_only` 开启时追加独立 `plan-mode` 提示模块，同时保留现有图节点硬拦截
- [ ] 5B 严格照文档：把工作目录、操作系统、当前时间都放进 system prompt（接受缓存前缀失效）
- [ ] 5C 只加稳定环境模块（工作目录、操作系统、shell）和 `plan-mode` 提示模块，不在任何位置注入当前日期
- [ ] 5D 其他（请说明）

**推荐 5A。** 工作目录、操作系统、shell 在一个会话内基本不变，适合放进 system prompt 早期位置；日期变化频率低但会跨天失效，放进每条用户消息末尾既不破坏 system 前缀缓存，又能让模型感知日期。`plan_only` 的提示模块用于减少无效工具调用，但不会削弱现有节点级硬拦截。

## 已按推荐确定、无需逐项勾选的适配

如对下面任一项有异议，可在回复中直接指出。

- **保留 LangGraph 编排**：不把 `microcode/agent/graph.py` 改造成 while 循环，不替换 `StateGraph`、`Send`、条件边、checkpoint 和现有中断/恢复机制；同步 `microcode/agent/loop.py` 保持兼容路径，若需要验证语义一致，可复用同一批次规划函数。
- **事件流兼容**：保留现有 `AgentEvent` 的 `thinking / text / tool_start / tool_output / tool_result / final / error / stop` 类型与字段；新增字段均为附加字段，不删除、不重命名旧字段，未识别新事件类型的旧消费端应安全忽略。
- **新增停止原因**：`loop_detected` 写入 `stop` 事件与 tape，`turn_status.status_from_stop_reason` 映射到现有状态词 `Failed`，`reason_label` 给出可读说明；不新增公开状态词。
- **`usage` 事件语义**：每次模型调用结束后发出一次，携带本次调用与当前会话累计的 input/output tokens 及模型调用次数；不改变现有 `UsageLedger` 的持久化格式。
- **工具耗时语义**：`tool_start` 与 `tool_result` 事件携带 `duration_ms`（结果事件为实际耗时，开始事件为 0 或省略）；不改现有 `on_tool_start` / `on_tool_result` 回调签名。
- **提示模块优先级**：新增的 `environment` 模块排在 `base` 之后（例如优先级 20），`plan-mode` 模块作为独立模块在 `plan_only=True` 时装配；不修改现有 `custom-instructions=80`、`init=90`、`long-term-memory=100`、`skills=110`、`deferred-mcp=120`、`compact-hint=130` 的相对顺序。
- **Plan Mode 安全边界**：保留现有 `plan_only` 节点级拦截（非只读调用直接返回拒绝结果），不照搬文档“权限降级为用户确认”的弱约束策略。
- **测试约定**：不联网、不调用真实模型；使用临时目录、脚本模型和 mock，测试命令为仓库根目录下 `.\.venv\Scripts\python.exe -m pytest`。
- **不新增依赖**：仅使用现有 LangGraph、LangChain 和标准库；不引入第三方并发工具或新的提示词库。
