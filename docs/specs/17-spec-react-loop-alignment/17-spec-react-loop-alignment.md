# 17-spec-react-loop-alignment.md

## 简介/概述

本规格把理论学习文档《ReAct 范式与 Agent Loop》中值得借鉴的实践，增量吸收到 MicroCode 现有的 LangGraph 编排框架中。参考文档的 while 循环主链路不改用替代 `microcode/agent/graph.py` 的 `StateGraph`；本规格只在其 `TurnState`、条件边、`Send` 并发调度、事件发射和系统提示装配上做四项改进：补齐事件流的 `usage` 与工具耗时、把稳定环境信息与 `plan-mode` 做成独立提示模块并把日期放到消息层、用工具并发安全声明实现严格有序的并发分批、增加未知工具与重复失败调用检测。

已拍板的 5 个关键点见 `docs/specs/17-spec-react-loop-alignment/17-questions-1-react-loop-alignment.md`：一份规格覆盖全部 4 项（1A）；工具声明并发安全并严格按模型顺序分批（2A）；只声明现有只读工具集合（3A）；连续 3 次异常调用结束回合并新增 `loop_detected`（4A）；稳定环境进 system prompt、日期进消息层、`plan_only` 独立提示模块（5A）。

## 目标

- 事件流在不删除、不重命名任何现有事件类型和字段的前提下，新增 `usage` 事件，并让 `tool_result` 事件携带真实 `duration_ms`，让 CLI、TUI 和网页实时获得 token 用量与工具耗时。
- 系统提示新增独立 `environment` 模块（工作目录、操作系统、shell）和只在 `plan_only=True` 时出现的 `plan-mode` 模块；当前日期不进入系统提示，而是在模型请求副本的最后一条用户消息中附带，保证系统提示跨天稳定、不破坏提示缓存前缀。
- 工具通过声明函数 `is_concurrency_safe(input)` 表示并发安全（默认 `False`）；把模型返回的工具调用按模型顺序切成连续批次，安全调用合并并行、其他调用单独串行，批次顺序严格不重排，并全部由现有 LangGraph `StateGraph` / `Send` / 条件边完成。
- 新增异常调用检测：连续 3 次请求未知工具，或同一 `toolName + input` 连续 3 次且结果均为错误时，提前结束当前回合，记录 `loop_detected` 停止原因并映射到现有状态词 `Failed`。
- 保持全部现有 CLI / TUI / 网页行为、checkpoint、中断恢复、plan-only 硬拦截和全量回归测试兼容，不引入新第三方依赖。

## 用户故事

- **作为使用 CLI/TUI/网页的开发者**，我想在模型每次调用后立即看到本轮和会话累计 token 用量、在工具卡片上看到耗时，这样我不用打开 tape 文件也能判断成本与性能。
- **作为维护缓存成本的工程师**，我想让系统提示只包含会话内稳定的环境信息，而把每天变化的日期放在消息层，这样跨天使用时系统提示前缀缓存仍然有效。
- **作为开启 Plan Mode 的用户**，我想模型在规划阶段收到明确的只读探索指令、不反复尝试被拦截的写操作，同时保留现有的节点级硬拦截兜底。
- **作为在同一轮内让模型“先读、再改、再读”的用户**，我想工具按模型给出的顺序执行，只把相邻的只读调用并发执行，不被实现偷偷重排成“所有读先跑、所有写后跑”。
- **作为担心 Agent 陷入死循环浪费 API 费用的用户**，我想连续多次调用不存在的工具或连续重复同一个失败调用时提前终止回合并看到 `Failed` 状态，而不是等到 `max_steps`。
- **作为维护 MicroCode 的工程师**，我想所有改动都在现有 LangGraph 图中完成、复用现有 reducer 和检查点机制，不引入第二套编排框架。

## 可演示工作单元

### 单元 1：事件流补齐 `usage` 与工具耗时

**目的：** 让 Agent 事件流具备与参考文档事件表等价的观测字段，同时完全兼容现有消费端。

**功能需求：**

- 系统应在 `microcode/types.py` 的 `AgentEvent.type` 中新增 `usage` 事件类型，并新增可选字段：`model`（字符串）、`input_tokens`、`output_tokens`（本次模型调用 token）、`total_input_tokens`、`total_output_tokens`、`calls`（会话或当前回合累计）、`estimated`（布尔，表示 token 是否来自估算）、`duration_ms`（整数，工具调用耗时）。现有字段 `text / name / input / output / is_error / reason / detail` 及现有事件类型保持不变。
- 默认 LangGraph 引擎应在每次成功获得模型响应后（`model_node` 中完成 `usage.record` 或等价记账之后）发出且只发出一次 `usage` 事件；上下文溢出重试时只为最终成功的模型调用发出一次。本次调用的 token 优先取 `AgentStep.usage`，缺失时用现有 `estimate_tokens` 估算并把 `estimated` 置为 `True`。
- `usage` 事件的累计字段：传入 `UsageLedger` 时应等于记账后的会话累计 `input_tokens / output_tokens / calls`；未传入 `UsageLedger` 时应等于当前回合内累计值，且回合开始从 0 计数。
- `tool_result` 事件应在所有路径携带整数 `duration_ms`（实际耗时，毫秒，最小 0），包括串行 `tool_node`、并行 `run_tool` + `join_tools`、`plan_only` 拦截结果、未知工具结果和工具异常结果；`tool_start` 事件可省略 `duration_ms` 或携带 0。不得改变 `on_tool_start(name, input)` 与 `on_tool_result(name, output, is_error)` 回调签名。
- 现有事件消费端（CLI `_print_event`、TUI `on_event`、网页 `_emit_agent_event` 及 SSE）对未识别的附加字段或新事件类型应安全忽略；网页端可把 `usage` 事件透传为同名 SSE 事件，消费端无需强制展示。

**证明产物：**

- Test: 脚本模型完成一次带工具调用和一次最终回复的回合，`on_event` 收到 2 次 `usage` 事件；第一次的 `input_tokens / output_tokens` 等于脚本 `TokenUsage`，累计 `calls` 为 1；第二次累计为 2；传入 `UsageLedger` 时累计字段与 ledger 一致。
- Test: 模型没有返回 `usage` 时，`usage` 事件仍发出一次且 `estimated` 为 `True`、token 为正整数；未传 `UsageLedger` 时同一回合两次调用的累计值递增。
- Test: 工具调用在串行、两个及以上只读并行、`plan_only` 拦截、未知工具和工具抛异常五条路径下，`tool_result` 事件都包含非负整数 `duration_ms`，且并行场景中耗时来自实际执行而非 0。
- Test: 不传 `on_event` 时所有现有回合测试行为不变；现有 `tests/test_agent_events.py`、`tests/test_web_turns.py`、`tests/test_async_graph.py` 中依赖旧事件字段的断言继续通过。

### 单元 2：稳定环境提示、`plan-mode` 模块与消息层日期

**目的：** 把参考文档的环境信息、Plan Mode 提示落到现有 `PromptModule` 槽位，同时遵守提示缓存稳定性最佳实践。

**功能需求：**

- `microcode/agent/prompt.py` 应新增独立 `environment` 模块，优先级 20（`base=10` 之后、`custom-instructions=80` 之前），内容包含：当前工作目录（规范化绝对路径）、操作系统名称、默认 shell（POSIX 为 `/bin/sh`，Windows 为 `cmd.exe`）。该模块内容在相同工作目录、操作系统和 shell 下必须字节稳定，不得包含当前日期、时间、时间戳或随机值。
- `build_prompt_modules` 与 `build_system_prompt` 应接受 `plan_only: bool = False` 参数；当 `plan_only=True` 时新增独立 `plan-mode` 模块（优先级 70），内容说明当前处于只读规划模式：只能用只读工具探索并产出计划，不得尝试写文件、修改配置或执行修改命令，越权调用会被拦截。`plan_only=False` 时该模块不得出现。不得修改现有 `custom-instructions=80`、`init=90`、`long-term-memory=100`、`skills=110`、`deferred-mcp=120`、`compact-hint=130` 的相对顺序。
- 所有调用 `build_system_prompt` 的运行路径（CLI 启动 `microcode/app/main.py`、REPL `/init` 重建、`_prepare_user_turn`）应传入当前 `plan_only` 状态；未传 `plan_only` 的旧调用点默认 `False`，行为与现有一致。
- 现有 `plan_only` 节点级硬拦截（非只读调用返回拒绝结果）必须完整保留，`plan-mode` 提示只用于减少无效调用，不得替代硬拦截。
- 系统应在构造发给模型的请求副本时，把本地日期上下文附加到该请求中最后一条 `user` 消息的末尾（例如另起一段 `Current date: YYYY-MM-DD (Weekday)`），日期取本地时间。该附加只作用于发送副本，不得修改会话历史中的 `ChatMessage`、SQLite 会话内容、tape、`user_message` / `text` / `final` 事件或 UI 展示文本；系统提示中不得出现日期或时间。
- 日期注入应同时覆盖默认 LangGraph 引擎与同步 `loop` 引擎的模型调用路径，使 CLI、TUI 和网页行为一致；请求中没有 `user` 消息时不做任何修改；日期格式与星期语言由实现固定为稳定格式，测试通过注入固定日期或 monkeypatch 时钟断言。

**证明产物：**

- Test: `build_system_prompt("base", cwd)` 输出包含 `environment` 模块与 `cwd` 绝对路径、操作系统名称和对应 shell；模块顺序为 `base` → `environment` → `custom-instructions` → `init` → `long-term-memory` → `skills` → `deferred-mcp` → `compact-hint`；同一 cwd 连续两次构造输出逐字节相同，且不包含日期格式或时间戳。
- Test: `build_system_prompt("base", cwd, plan_only=True)` 包含 `plan-mode` 模块且位于 `environment` 之后、`custom-instructions` 之前；`plan_only=False` 或未传时输出不含该模块；三端调用点传入 `plan_only` 后系统消息包含模块，关闭后 `/plan off` 下一次请求不再包含。
- Test: 固定时钟为 `2026-12-29` 时，脚本模型收到的请求最后一条用户消息内容包含该日期，而传入 `run_user_turn` / `arun_user_turn` 的消息列表、`user_message` 事件和持久化会话中用户消息仍为原始文本；系统消息内容不含日期。
- Test: 同一会话跨天重跑（mock 时钟推进到次日）时系统提示逐字节相同，仅最新一条用户消息请求副本的日期文本变化；`plan_only=True` 时写工具调用仍被节点拦截并返回拒绝结果。
- Demo: 在临时工作区启动 mock 会话调用一次模型，打印请求副本，可看到系统提示含环境模块、最后一条用户消息末尾含当前日期，而会话历史中不含日期文本。

### 单元 3：工具并发安全声明与有序并发分批

**目的：** 修正当前混合批次“所有读先并行、写最后串行”的顺序问题，并让工具自行声明并发安全性。

**功能需求：**

- 工具契约应支持并发安全声明：`ToolDefinition`（及 `make_tool`）提供 `is_concurrency_safe(input_data) -> bool` 声明或等价可调用字段，未声明时返回 `False`；`ToolRegistry` 暴露统一查询方法（如 `is_concurrency_safe(name, input_data)`）。未知工具、MCP 工具、`Bash`、`git` 和未声明工具默认并发不安全。
- 现有只读工具 `list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`、`ToolSearch` 应声明为并发安全；`Agent` 工具保留现有判定：非后台且 `subagent_type` 属于 `plan / explore`（`PLAN_ONLY_AGENT_TYPES`）时并发安全，否则不安全。现有 `READ_ONLY_TOOLS` 常量和其它使用处语义保持不变。
- 系统应提供纯函数（例如 `plan_tool_batches(calls, is_safe)`）把一次模型响应中的工具调用按**模型返回顺序**切分为有序批次：相邻的并发安全调用合并为同一并行批；任何并发不安全调用各自单独成为一批；批次顺序与调用顺序严格一致，不得把后面的读调用提前到前面的写调用之前。示例：`[Read, Read, Edit, Read, Read]` → 3 批（2 并行、1 串行、2 并行）；`[Read, Edit, Read]` → 3 批，执行顺序必须是 Read → Edit → Read。
- `TurnState` 应维护有序批次队列；`model_node` 产出工具调用时计算批次并只调度第一批；`after_model` 在当前批为至少 2 个并发安全调用时用 `Send("run_tool", ...)` 并行扇出，其余情况路由到串行 `tool_node`。不得再使用“混合批次把所有读调用提前并行”的旧策略。
- `join_tools`（并行批结果写回）与 `tool_node`（串行批单调用完成后）应在当前批完成后直接调度下一批，而不是回 `model`；只有全部批次执行完才返回 `model`。批次之间保留现有独立检查点语义；同步 `loop` 引擎可按同一批次规划函数串行执行全部批次（保证顺序一致，不做并行）。
- 并行批内结果必须按原始调用顺序写回消息与事件，保持现有中断行为：取消或中断时生成的中断结果消息仍按调用顺序输出，且不执行尚未开始的后续批次。`plan_only` 拦截、未知工具结果、工具异常仍作为单调用批次的一部分按顺序处理。
- `max_steps` 语义保持不变：仍按模型轮次计数，不因拆批消耗额外模型步；图递归上限应确保合法批次数量下不会提前触发递归限制，并在测试中验证多批场景。

**证明产物：**

- Test: `plan_tool_batches` 对 `[Read, Read, Edit, Read, Read]` 返回 `[[Read, Read], [Edit], [Read, Read]]`，对 `[Read, Edit, Read]` 返回三个单/批序列且顺序不变；未知工具和 `Bash`、`git` 被判断为不安全；`Agent(subagent_type="explore")` 安全、`Agent(subagent_type="general")` 与后台 `Agent` 不安全。
- Test: 脚本模型依次返回 `[read_file A, edit_file B, read_file C]`，工具执行日志顺序严格为 A → B → C，且 B 执行完成前 C 未开始；模型不在三批之间被调用，仅在所有批完成后收到一次结果并继续。
- Test: 返回 `[read_file A, read_file B, read_file C]` 时三个只读调用并发执行（用同步屏障或时间断言至少两个调用重叠），结果与事件按 A、B、C 顺序写回。
- Test: 返回 `[read_file A, edit_file B, read_file C, read_file D]` 时执行日志为 A → B → C 与 D 并行（C、D 在 B 之后），且最终消息顺序为 A、B、C、D。
- Test: 中断发生在并行批或批间时，已产生结果按调用顺序输出，后续批次不执行；`plan_only=True` 下多批调用中写调用仍被拦截并保持顺序；现有 `tests/test_tool_batch.py`、`tests/test_async_graph.py`、`tests/test_lc_graph.py`、`tests/test_plan_only.py` 回归通过。
- Demo: 用脚本模型和会记录调用时间戳的测试工具演示“读 → 写 → 读”严格顺序执行与多读并发执行两种场景。

### 单元 4：异常调用检测与 `loop_detected` 停止

**目的：** 在模型迷失时提前终止回合，避免无效循环浪费 API 调用，并用统一状态词反馈给用户。

**功能需求：**

- 默认 LangGraph 引擎应在回合状态中维护两个连续计数：连续未知工具调用计数、相同失败调用计数。回合开始时均为 0；恢复到暂停回合时从检查点状态继续，不因断点恢复丢失计数。
- 未知工具判定保持现状：工具名不在注册表中（`tools.find(name) is None` 且不是隐藏 MCP 工具）时返回 `ToolResult(ok=False, output="Unknown tool: <name>")`；每次该结果使连续未知计数加 1，任何一次已知工具调用结果（无论成功或失败）将其重置为 0。隐藏 MCP 工具返回的“先 ToolSearch”提示不属于未知工具，不计入该计数。
- 相同失败调用判定：把 `toolName` 与 `input` 规范化为稳定签名（例如 `json.dumps(input, sort_keys=True, ensure_ascii=False)`）；当一次调用结果 `ok=False` 且签名与上一次失败调用相同，计数加 1；签名不同时以新签名重新计数为 1；任何 `ok=True` 的结果将计数重置为 0。只有连续失败才触发，单次失败或与其它调用交错时不计满。
- 当连续未知工具计数达到 3，或相同失败调用计数达到 3 时，系统应在记录第 3 次调用的错误工具结果（写回消息、发 `tool_result`、写 tape）之后立即结束本回合：不再调用模型、不执行同一响应中尚未执行的后续批次。终止行为包括：记录 `tape.record_stop("loop_detected", ...)`；发出 `stop` 事件且 `reason="loop_detected"`；追加并持久化一条助手说明消息（说明因连续未知工具或重复失败调用而停止）；通过 `on_assistant_message` 输出该说明并发出 `final` 事件。第 3 次调用仍在规则边界内被允许执行，因此单次统计阈值是“第 3 次异常即终止”。
- 单次或连续 2 次未知工具/相同失败调用保持现有行为：返回错误结果让模型在下一轮自我修正，不终止回合。
- 新增停止原因 `loop_detected`：`microcode/turn_status.py` 的 `status_from_stop_reason` 将其映射为现有公开状态词 `Failed`，`reason_label` 返回可读说明（如“连续异常调用已停止”）；不新增公开状态词。CLI、TUI 和网页在收到该停止原因时统一显示 `Failed`。
- 同步 `loop` 引擎应复用同一检测规则与阈值，行为与默认图引擎一致（同一停止原因与说明文案）。

**证明产物：**

- Test: 脚本模型连续 3 轮调用不存在的工具 `missing_tool`，前 2 次回合继续，第 3 次后回合结束；工具结果消息包含 3 条 `Unknown tool: missing_tool`，`stop` 事件 `reason="loop_detected"`，tape 记录 `loop_detected`，助手说明消息存在且已持久化。
- Test: 脚本模型调用未知工具 2 次后调用一个正常工具成功，再调用未知工具 2 次，不触发终止；未知计数在成功调用后重置。
- Test: 脚本模型连续 3 轮以相同 `toolName + input` 调用一个返回 `ok=False` 的工具（如 `read_file` 不存在的路径），第 3 次后 `loop_detected`；相同调用仅 2 次后换成不同参数的失败调用，不触发；成功结果会重置计数；不同 `input` 的键顺序（`{"a":1,"b":2}` 与 `{"b":2,"a":1}`）视为相同签名。
- Test: 某次模型响应包含 `[未知工具, 未知工具, 未知工具, 已知写工具]` 时按顺序执行到第 3 个未知工具后立即终止，后续写工具批次不执行；响应包含 `[未知工具, 未知工具, 已知读工具, 未知工具]` 时已知工具会重置未知计数，不触发终止。
- Test: `status_from_stop_reason("loop_detected") == "Failed"`，`reason_label("loop_detected")` 返回中文或英文可读说明；CLI `_print_event`、TUI、网页 `_emit_agent_event` 在收到该停止原因后状态为 `Failed`。
- Test: 同步 `loop` 引擎（`engine="loop"`）下连续 3 次未知工具同样提前终止并返回说明消息。

## 非目标（范围外）

1. **不把主链路改回 while 循环**：不替换 `StateGraph`、`Send`、条件边、checkpoint、中断恢复机制；`loop.py` 仅保留为兼容路径并复用同一规则。
2. **不引入参考文档的权限降级策略**：Plan Mode 保持现有节点级硬拦截，不改为“非只读调用降级为用户确认”。
3. **不实现参考文档的迭代上限数值调整**：`max_steps` 默认值和语义不变，不改成固定 50。
4. **不实现 `NEED_CONFIRM` / `RATE_LIMITED` 等新状态分支**：现有 `route` 值与状态词集合不扩展，`loop_detected` 只映射到现有 `Failed`。
5. **不把日期或时间放进系统提示**，不改变提示缓存策略或新增缓存控制字段；不修改 `UsageLedger` 的持久化字段和 `to_dict / from_dict` 格式。
6. **不为 `Bash`、`git` 或 MCP 工具实现只读子命令识别**；它们继续默认串行。
7. **不放宽或改变 `READ_ONLY_TOOLS` 在 plan-only、子代理过滤、Hook 和工具过滤中的现有用途**；不新增依赖。

## 设计考虑

- 所有新增行为都应能在现有三端（CLI/TUI/网页）透明工作：`usage` 与 `duration_ms` 是附加事件字段，旧消费端安全忽略；`loop_detected` 通过现有 `stop` 事件与 `turn_status` 映射到既有状态词 `Failed`，UI 不需要新控件。
- 日期注入只影响发送给模型的请求副本，因此用户界面、会话 SQLite、replay 和 tape 显示仍保持用户原始输入，避免破坏已有测试与会话恢复语义。
- `environment` 与 `plan-mode` 模块复用现有 `PromptModule(name, content, priority)` 槽位与升序拼接规则，不新造提示拼接路径。
- 工具批次执行对用户仍表现为同一模型轮次中的工具调用；顺序一致性优先于极限并发。

## 仓库规范

- 代码风格遵循现有 Python 类型标注（`from __future__ import annotations`、`TypedDict` / `dataclass`）和模块组织：图逻辑在 `microcode/agent/graph.py`，提示在 `microcode/agent/prompt.py`，事件与类型在 `microcode/types.py`，工具契约在 `microcode/tools/registry.py`，状态词在 `microcode/turn_status.py`。
- 测试放在 `tests/`，使用 pytest、`--mock` 或脚本模型，不联网；测试命令为仓库根目录 `.\.venv\Scripts\python.exe -m pytest`。
- 不新增第三方依赖；复用现有 LangGraph / LangChain 和标准库（`platform`、`os`、`json`、`datetime`）。
- 规格与面向用户的说明使用中文；代码标识符、命令、路径和 API 字段保留原文。

## 技术考虑

- **保留 LangGraph 编排**：有序批次通过扩展 `TurnState`、`after_model` 条件边、`join_tools` 路由实现；`Send` 继续负责安全批次的并行扇出，`_merge_outputs` reducer 继续汇总并行结果；不引入新的图执行器。
- **批次调度与检查点**：`tool_node` 当前每个串行调用作为一个步骤以便在调用间保存检查点，新方案在每个串行批只含一个调用，天然保持该特性；并行批仍通过 `run_tool → join_tools` 写回。需核对图递归上限（当前 `max(max_steps * 32 + 32, 100)`）在多批场景下充足，并更新 `_resume_payload`、初始输入与检查点恢复字段，确保新状态键（`batches`、异常检测计数）在暂停恢复时正确初始化或被保留。
- **日期注入时机**：在模型调用前基于发送消息副本处理（`messages_with_hook_prompts` 之后或等价位置），默认图引擎与同步 loop 引擎共用同一辅助函数，确保日期不进入历史与持久化；在 Anthropic 适配器中所有 `system` 消息都会并入顶层 system，因此不能以 system 角色消息承载日期。
- **提示缓存稳定性**：参考 Anthropic Prompt Caching 当前最佳实践（2026 年仍有效），system prompt 属于缓存前缀，任何变化都会使其后内容失效；因此 `environment` 只放会话内稳定字段，日期只出现在每轮末尾的用户消息副本中，跨天不会改变系统提示前缀。
- **事件发射时机**：`usage` 在模型响应与记账之后发出；上下文溢出重试循环中仅成功的那次模型调用发出；工具耗时用 `time.perf_counter()` 计算并转换为非负整数毫秒，覆盖串行、并行、拦截、未知工具和异常路径。
- **异常检测状态**：计数器和签名放在 `TurnState` 并由节点返回更新；批次内多个调用的结果按模型顺序依次应用检测规则；达到阈值后在当前调用结果写回后直接路由到结束，不再调度后续批或模型调用。同步 loop 引擎复用同一规则模块，避免双份阈值实现。
- **性能与兼容**：`plan_tool_batches` 为一次线性扫描；仅在工具调用批次超过 1 个或存在混合安全标记时引入额外路由步；所有现有事件字段、回调签名、`UsageLedger` 格式与 `READ_ONLY_TOOLS` 语义保持不变。
- **非功能要求**：不联网、不调用真实模型；新增逻辑可在无 provider 条件下通过脚本模型和临时目录测试；错误隔离保持现状（工具异常转为错误结果，不中断进程）。

## 安全考虑

- Plan Mode 的节点级硬拦截是安全边界，`plan-mode` 提示模块只作引导；不得因新增提示模块而放宽或删除 `plan_only` 检查。
- 工具并发安全默认值为 `False`，未知工具、MCP 工具和带副作用命令不得默认并行；避免因错误声明造成同轮内竞态或破坏性操作乱序。
- 日期只包含本地日期与星期，不包含凭据、路径或用户敏感输入之外的私有信息；不写入系统提示或对外日志的额外字段。
- 新增事件字段不输出工具完整输出之外的敏感信息；`usage` 事件仅包含 token 数字、模型标签和布尔估算标记。
- 测试与证明材料仅使用临时目录、临时 SQLite、mock 与脚本模型，不提交真实 API Key 或会话数据。

## 成功指标

1. **事件完整性**：脚本模型每个成功模型调用恰好产生 1 次 `usage` 事件；五条工具执行路径的 `tool_result` 事件 100% 携带非负整数 `duration_ms`。
2. **提示稳定性**：相同 cwd/OS/shell 下系统提示跨两次构造、跨天模拟均逐字节相同；系统提示中不出现日期或时间；`plan_only=True` 时 `plan-mode` 模块出现且硬拦截测试通过。
3. **顺序与并发**：`[Read, Edit, Read]` 的执行顺序 100% 等于模型顺序；多个只读调用的批次实际并发执行；所有批次完成后模型仅被调用一次。
4. **异常检测**：连续 3 次未知工具或连续 3 次相同失败调用在 3 次工具调用内终止，`stop.reason` 为 `loop_detected`、状态显示 `Failed`；2 次后成功或改调用不误触发。
5. **回归与兼容**：四个单元证明测试通过，全量 `pytest` 通过；未新增依赖；现有 CLI / TUI / 网页事件消费与 checkpoint 恢复行为不回归。

## 未决问题

1. 终止说明消息的精确文案与日期上下文的具体格式（例如 `Current date: YYYY-MM-DD (Weekday)` 或 `<current_date>` 标签）由实现确定，测试只断言包含日期或原因关键词，不阻塞本规格。
2. 同步 `loop` 引擎是否需要在未来也补齐完整事件流（`tool_start` / `tool_result` / `usage`）属于后续可选增强；本规格只要求它与默认图引擎在日期注入和异常检测上行为一致。
3. 网页端是否立即在 UI 中展示 `usage` 事件和工具耗时字段由后续界面迭代决定；本规格只要求服务端正确发出并可透传，不阻塞验收。
