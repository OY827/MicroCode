# 17-tasks-react-loop-alignment.md

对应规格：`docs/specs/17-spec-react-loop-alignment/17-spec-react-loop-alignment.md`

已拍板选择：`docs/specs/17-spec-react-loop-alignment/17-questions-1-react-loop-alignment.md`（1A、2A、3A、4A、5A）。

实现时采用以下已记录假设：

- 保留现有 LangGraph `StateGraph`、`Send`、条件边、checkpoint 和中断恢复机制；不把主链路改回 while 循环，不引入新依赖。
- 新增事件字段和 `usage` 事件均为向后兼容的增量字段；现有事件类型、字段、回调签名和 `UsageLedger` 持久化格式不变。
- `environment` 模块优先级 20，`plan-mode` 模块优先级 70（仅 `plan_only=True` 时装配），现有模块优先级不变；系统提示不含日期或时间。
- 日期上下文固定为 `Current date: YYYY-MM-DD (Weekday)`，只附加到发给模型的请求副本的最后一条 `user` 消息，不修改会话历史、SQLite、tape、事件或 UI。
- 工具并发安全默认 `False`，只声明现有只读工具与只读 `Agent`；批次严格按模型返回顺序执行，`Bash`、`git`、MCP 和未知工具保持串行。
- 连续 3 次未知工具或同一 `toolName + input` 连续 3 次失败后结束回合，新增停止原因 `loop_detected`，映射到现有状态词 `Failed`；同步 `loop` 引擎复用同一规则。
- 规格未决问题 2 按“同步 `loop` 只补齐日期注入与异常检测，不要求完整事件流”执行；`usage` 事件只在默认 LangGraph 引擎发出。规格未决问题 3 按“网页只透传 `usage` SSE，不强求界面展示”执行。终止说明文案由共享规则模块固定输出可读英文说明，测试只断言原因关键词与持久化行为。
- 测试不联网、不调用真实模型，使用临时目录、临时 SQLite、`--mock` 与脚本模型；测试命令为仓库根目录 `.\.venv\Scripts\python.exe -m pytest`。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；LangGraph/LangChain 编排；只读工具并行、写操作串行；CLI/TUI/网页共用工具与审批语义；写文件和跑命令需审批；测试不联网、不调用真实模型，`--mock` 可离线；`pytest` 为测试入口 | README 目前写“只读工具并行执行，写操作保持串行”，未描述严格有序批次；任务 3.4 完成后需同步 README 描述，实现以规格 17 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；`pytest` 配置 `pythonpath=["."]`、`testpaths=["tests"]`；已有依赖含 `langgraph`、`langchain-core`、`langchain-anthropic`、`langchain-openai`、`langgraph-checkpoint-sqlite`、`PyYAML`、`mcp`；不新增依赖 | none |
| `.gitignore` | yes | `.microcode/*` 默认忽略，会话库、记忆和工具结果不入库；`.env` 不入库 | none |
| `docs/design.md` | yes | 现有文档记录 LangGraph 图与循环两条执行路径、只读并行与写串行、统一状态词 `Idle/Working/Waiting/Stopped/Failed/Done`、审批与工具语义 | 尚未描述有序批次、`usage`/耗时事件、`loop_detected` 和环境提示模块；任务 4.5 完成后同步 |

规范置信度：中。`README.md`、`pyproject.toml`、`.gitignore`、`docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/types.py` | 扩展 `AgentEvent` 的 `usage` 事件类型与可选字段（含 `duration_ms`），保持现有事件字段不变。 |
| `microcode/model/usage.py` | 提供与 `UsageLedger.record` 一致的单次 token / 累计快照辅助，供 `usage` 事件使用；不改变 `to_dict / from_dict` 格式。 |
| `microcode/agent/graph.py` | 默认 LangGraph 引擎：发送 `usage` 事件、为所有 `tool_result` 补 `duration_ms`、注入日期、有序批次队列与 `join_tools` 路由、异常检测与 `loop_detected` 终止。 |
| `microcode/agent/loop.py` | 同步兼容引擎：在模型调用前注入日期，并复用异常检测规则，行为与图引擎一致。 |
| `microcode/agent/prompt.py` | 新增 `environment`（priority 20）与 `plan-mode`（priority 70）模块，扩展 `build_prompt_modules / build_system_prompt` 的 `plan_only` 参数。 |
| `microcode/agent/date_context.py`（新增） | 构造模型请求副本时把本地日期追加到最后一条 `user` 消息末尾，保证不修改历史对象。 |
| `microcode/agent/scheduling.py`（新增） | 纯函数 `plan_tool_batches(calls, is_safe)` 与基于 `ToolRegistry` 的并发安全查询适配。 |
| `microcode/agent/loop_guard.py`（新增） | 图引擎与 loop 引擎共享的连续未知工具 / 连续相同失败调用检测器、稳定输入签名与停止说明。 |
| `microcode/tools/registry.py` | `ToolDefinition` / `make_tool` 支持 `is_concurrency_safe(input_data)`（默认 `False`），`ToolRegistry` 保留声明并提供统一查询。 |
| `microcode/tools/agent_tool.py` | 为 `Agent` 声明条件并发安全：非后台且 `subagent_type` 属于 `PLAN_ONLY_AGENT_TYPES` 时安全。 |
| `microcode/tools/list_files.py` | 声明 `list_files` 并发安全。 |
| `microcode/tools/file_tree.py` | 声明 `file_tree` 并发安全。 |
| `microcode/tools/read_file.py` | 声明 `read_file` 并发安全。 |
| `microcode/tools/grep_files.py` | 声明 `grep_files` 并发安全。 |
| `microcode/tools/code_nav.py` | 声明 `find_symbols`、`find_references` 并发安全。 |
| `microcode/tools/tool_search.py` | 声明 `ToolSearch` 并发安全。 |
| `microcode/app/main.py` | CLI 启动与恢复会话时向 `build_system_prompt` 传入当前 `plan_only`，`/plan` 状态在恢复后进入系统提示。 |
| `microcode/app/repl.py` | REPL 的 `/init` 重建与 `_prepare_user_turn` 传入 `plan_only`，确保 `/plan off` 后下一轮提示不含 `plan-mode`。 |
| `microcode/server/turns.py` | 网页 `_emit_agent_event` 透传 `usage` 为同名 SSE 事件；验证 `loop_detected` 经现有状态映射显示 `Failed`。 |
| `microcode/tui/app.py` | 验证 TUI `on_event` 忽略 `usage` 与附加字段；`loop_detected` 通过 `status_from_stop_reason` 显示 `Failed`。 |
| `microcode/turn_status.py` | `status_from_stop_reason("loop_detected")` 映射为 `Failed`，`reason_label("loop_detected")` 返回可读说明。 |
| `microcode/agents/models.py` | 复用 `READ_ONLY_TOOLS`、`PLAN_ONLY_AGENT_TYPES` 与 `normalize_agent_type`，保持其现有语义不变。 |
| `tests/test_agent_events.py` | 覆盖 `usage` 事件字段/累计/估算/重试、`tool_result.duration_ms` 五条路径、消费端忽略新事件。 |
| `tests/test_prompt_context.py`（新增） | 覆盖 `environment` / `plan-mode` 模块、提示稳定性、日期注入与不污染历史/SQLite/事件。 |
| `tests/test_instructions.py` | 更新提示模块顺序与优先级断言，加入 `environment` 与 `plan-mode` 场景。 |
| `tests/test_plan_only.py` | 回归 plan-only 节点硬拦截，并覆盖多批调用顺序与 `/plan` 提示开关。 |
| `tests/test_repl.py` | 适配日期后缀导致的精确请求文本断言；验证持久化用户消息仍为原文、提示随 plan 状态更新。 |
| `tests/test_tui.py` | 适配日期后缀断言；验证 TUI 收到 `loop_detected` 停止原因显示 `Failed`。 |
| `tests/test_tool_scheduling.py`（新增） | 覆盖工具并发安全声明、`ToolRegistry` 查询、`Agent` 条件安全与 `plan_tool_batches` 有序分批。 |
| `tests/test_tool_batch.py` | 更新测试工具并发声明，重写混合批次顺序断言，新增有序多批、并行、中断、plan_only 与递归上限测试。 |
| `tests/test_lc_graph.py` | 更新测试工具并发声明，保持 LangGraph 适配与并行回归。 |
| `tests/test_async_graph.py` | 回归异步图执行、事件字段与取消行为。 |
| `tests/test_loop_detection.py`（新增） | 覆盖连续未知工具、相同失败调用、隐藏 MCP 排除、批次中提前终止、检查点计数与同步 loop 行为。 |
| `tests/test_agent_loop.py` | 回归同步 loop 引擎与图/loop 行为一致性。 |
| `tests/test_status.py` | 覆盖 `loop_detected` 到 `Failed` 的状态映射与 `reason_label`。 |
| `tests/test_web_turns.py` | 覆盖 `usage` SSE 透传、`loop_detected` 完成状态与既有事件兼容。 |
| `README.md` | 更新工具并发说明为严格有序批次，并补充事件与提示相关行为描述。 |
| `docs/design.md` | 更新有序批次、`usage`/耗时事件、环境与 plan-mode 提示、消息层日期与 `loop_detected` 设计说明。 |

### Notes

- 实现遵循现有 Python 类型标注（`from __future__ import annotations`、`TypedDict`、`dataclass`）和模块边界：图逻辑在 `microcode/agent/graph.py`，提示在 `microcode/agent/prompt.py`，工具契约在 `microcode/tools/registry.py`，状态词在 `microcode/turn_status.py`。
- 测试放在 `tests/`，使用 pytest、脚本模型、临时目录与临时 SQLite，不联网、不调用真实 provider；命令在仓库根目录执行 `.\.venv\Scripts\python.exe -m pytest`。
- 不新增第三方依赖；日期、平台与 JSON 签名复用标准库（`datetime`、`platform`、`os`、`json`）。
- 修改既有测试时只调整与新规格直接冲突的旧断言（旧混合批次重排、测试工具缺少并发声明、模型请求副本精确文本），不降低既有安全与持久化断言。
- 规格与面向用户的说明使用中文；代码标识符、命令、路径、API 字段保留原文。

## Tasks

父任务按规格的 4 个可演示单元排列，依赖顺序为：事件流可观测性 → 提示与环境/日期 → 调度顺序与并发声明 → 异常调用检测与文档回归。

### [x] 1.0 事件流补齐 `usage` 事件与工具耗时

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_agent_events.py tests/test_agent_loop.py tests/test_async_graph.py tests/test_web_turns.py -q` 通过；脚本模型完成一次工具调用加一次最终回复的回合，`on_event` 恰好收到 2 次 `usage` 事件，第一次的 `input_tokens` / `output_tokens` 等于脚本 `TokenUsage`、累计 `calls` 为 1，第二次累计 `calls` 为 2，传入 `UsageLedger` 时累计字段与 ledger 一致。
- Test: 模型未返回 `usage` 时仍发出一次 `usage` 事件且 `estimated=True`、token 为正整数；未传 `UsageLedger` 时同一回合两次调用的累计值递增；上下文溢出重试只为最终成功的模型调用发出一次 `usage` 事件。
- Test: 串行单调用、两个及以上只读并行、`plan_only` 拦截、未知工具和工具抛异常五条路径下，`tool_result` 事件都包含非负整数 `duration_ms`，并行场景中耗时来自实际执行而非 0。
- Test: 不传 `on_event` 时现有回合测试行为不变；`tests/test_agent_events.py`、`tests/test_web_turns.py`、`tests/test_async_graph.py` 中依赖旧事件字段的断言继续通过；CLI `_print_event`、TUI `on_event`、网页 `_emit_agent_event` 能安全忽略新事件类型。
- Demo: 在临时目录用脚本模型运行一次带工具的回合，收集 `on_event` 输出，展示 `usage` 事件字段与每次 `tool_result` 的 `duration_ms`。

#### 1.0 Tasks

- [x] 1.1 扩展 `microcode/types.py` 的 `AgentEvent` 契约：`type` 字面量新增 `usage`，新增 `model`、`input_tokens`、`output_tokens`、`total_input_tokens`、`total_output_tokens`、`calls`、`estimated` 字段，以及 `tool_result` 使用的可选 `duration_ms: int`；保持现有事件类型与字段不变。在 `microcode/model/usage.py` 增加不改变 `to_dict / from_dict` 的记账快照/单次计数辅助，使 `estimated` 判定与 `UsageLedger.record` 一致。测试：`tests/test_agent_events.py` 校验事件字段类型与记账快照一致性。
- [x] 1.2 在 `microcode/agent/graph.py` 的 `model_node` 中，模型成功返回并完成 `usage.record`（或等价记账）后发出且只发出一次 `usage` 事件；上下文溢出重试只在最终成功调用后发出一次。传入 `UsageLedger` 时累计字段取记账后的会话累计；未传入时使用回合本地累计器从 0 开始计数。单次 token 优先取 `AgentStep.usage`，缺失时用 `estimate_tokens` 估算并置 `estimated=True`。测试：`tests/test_agent_events.py` 覆盖有/无 API usage、有/无 `UsageLedger`、两次调用累计递增、上下文溢出重试只发一次。
- [x] 1.3 为 `microcode/agent/graph.py` 所有 `tool_result` 事件携带 `max(0, int(...))` 的 `duration_ms`（基于 `time.perf_counter()`）：覆盖串行 `tool_node` 正常结果、`plan_only` 拦截结果、未知工具结果、工具异常结果，以及并行 `run_tool` → `join_tools` 路径；保持 `on_tool_start(name, input)` 与 `on_tool_result(name, output, is_error)` 签名不变。测试：`tests/test_agent_events.py` 参数化覆盖五条路径，断言 `duration_ms` 为非负整数且并行场景耗时来自实际执行。
- [x] 1.4 校验并补齐事件消费端兼容性：确认 CLI `_print_event` 与 TUI `on_event` 安全忽略 `usage` 事件和 `duration_ms` 附加字段；在 `microcode/server/turns.py` 的 `_emit_agent_event` 中把 `usage` 透传为同名 SSE 事件（不改动其它分支和既有事件字段）。测试：`tests/test_agent_events.py`、`tests/test_web_turns.py`、`tests/test_async_graph.py` 覆盖不传 `on_event`、旧事件断言回归、新事件忽略与 SSE 透传。

### [x] 2.0 系统提示环境模块、`plan-mode` 模块与消息层日期

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_instructions.py tests/test_prompt_context.py tests/test_plan_only.py tests/test_repl.py tests/test_tui.py -q` 通过；`build_system_prompt("base", cwd)` 输出按 `base → environment → custom-instructions → init → long-term-memory → skills → deferred-mcp → compact-hint` 顺序拼接，包含 cwd 绝对路径、操作系统名称和对应 shell，同一 cwd 连续两次输出逐字节相同且不含日期或时间戳。
- Test: `build_system_prompt("base", cwd, plan_only=True)` 包含 `plan-mode` 模块并位于 `environment` 之后、`custom-instructions` 之前；`plan_only=False` 或未传时不含该模块；CLI/TUI/网页调用点在 `/plan on` 与 `/plan off` 后系统消息同步变化；`plan_only=True` 时写工具调用仍被节点硬拦截并返回拒绝结果。
- Test: 固定时钟为 `2026-12-29` 时，脚本模型收到的请求最后一条用户消息末尾包含该日期；传入 `run_user_turn` / `arun_user_turn` 的消息列表、`user_message` 事件、SQLite 会话和 UI 展示文本中用户消息仍为原始文本，系统消息不含日期；mock 时钟推进到次日时系统提示逐字节不变，仅请求副本日期变化。
- Test: 默认 LangGraph 引擎与同步 `loop` 引擎下日期注入结果一致；请求中没有 `user` 消息时不做修改。
- Demo: 在临时工作区用 `--mock` 启动会话打印发给模型的请求副本，展示系统提示的环境模块与最后一条用户消息末尾的日期，同时展示会话历史中不含日期文本。

#### 2.0 Tasks

- [x] 2.1 在 `microcode/agent/prompt.py` 新增 `PRIORITY_ENVIRONMENT = 20` 与 `environment` 模块并接入 `build_prompt_modules`：内容包含规范化绝对 `cwd`、操作系统名称、默认 shell（POSIX 为 `/bin/sh`，Windows 为 `cmd.exe`），保持字节稳定且不含日期、时间、时间戳或随机值。测试：`tests/test_prompt_context.py` 与 `tests/test_instructions.py` 断言模块优先级/顺序、路径与 shell 内容、连续两次构造逐字节相同且无日期时间戳。
- [x] 2.2 在 `microcode/agent/prompt.py` 为 `build_prompt_modules` / `build_system_prompt` 增加 `plan_only: bool = False`；仅 `plan_only=True` 时装配优先级 70 的 `plan-mode` 模块，内容说明只读规划约束与越权拦截；不改变 `custom-instructions=80` 至 `compact-hint=130` 的相对顺序。更新 `microcode/app/main.py`（启动及恢复会话时按 `session.plan_only` 重建系统提示）、`microcode/app/repl.py`（`/init` 重建与 `_prepare_user_turn`）传入当前 `plan_only`；保留节点级硬拦截。测试：`tests/test_prompt_context.py`、`tests/test_plan_only.py`、`tests/test_repl.py` 覆盖开启、关闭、`/plan off` 后下一轮移除、恢复会话保留以及写工具仍被拦截。
- [x] 2.3 新增 `microcode/agent/date_context.py`，提供纯函数将 `Current date: YYYY-MM-DD (Weekday)` 追加到请求副本最后一条 `user` 消息末尾：支持固定日期注入以便测试，无 `user` 消息原样返回，不原地修改输入列表或消息字典。在 `microcode/agent/graph.py` 的 `model_node` 与 `microcode/agent/loop.py` 的模型调用前（`messages_with_hook_prompts` 之后）接入。测试：`tests/test_prompt_context.py` 覆盖固定日期、跨天仅请求副本日期变化且系统提示逐字节不变、两引擎结果一致、无 `user` 消息路径，以及历史/SQLite/tape/事件/UI 仍为原始文本且系统提示不含日期。
- [x] 2.4 适配现有精确断言模型请求文本的测试：更新 `tests/test_repl.py` 与 `tests/test_tui.py` 的 `RecordingModel` 断言（原始用户文本仍为前缀，请求副本含日期格式），保持持久化消息内容的原文断言；更新 `tests/test_instructions.py` 的模块顺序/优先级约束覆盖 `environment` 与 `plan-mode`。测试：`tests/test_repl.py`、`tests/test_tui.py`、`tests/test_instructions.py`。

### [x] 3.0 工具并发安全声明与有序并发分批

#### 3.0 Proof Artifact(s)

- Test: 单元测试验证 `plan_tool_batches` 把 `[Read, Read, Edit, Read, Read]` 切为 3 批（2 并行、1 串行、2 并行），`[Read, Edit, Read]` 切为严格按 Read → Edit → Read 执行的三批；未知工具、`Bash`、`git`、MCP 工具默认并发不安全；`Agent(subagent_type="explore")` 与 `Agent(subagent_type="plan")` 非后台时安全，`Agent(subagent_type="general")` 与后台 `Agent` 不安全；现有只读集合 `list_files / file_tree / read_file / grep_files / find_symbols / find_references / ToolSearch` 声明为安全。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_tool_scheduling.py tests/test_tool_batch.py tests/test_async_graph.py tests/test_lc_graph.py tests/test_plan_only.py -q` 通过；脚本模型返回 `[read_file A, edit_file B, read_file C]` 时工具执行日志严格为 A → B → C，B 完成前 C 未开始，模型仅在所有批完成后收到一次结果并继续。
- Test: 返回 `[read_file A, read_file B, read_file C]` 时三个只读调用并发执行（同步屏障或耗时断言至少两个重叠），结果与事件按 A、B、C 顺序写回；返回 `[read_file A, edit_file B, read_file C, read_file D]` 时执行日志为 A → B → (C、D 并行)，最终消息顺序为 A、B、C、D。
- Test: 并行批或批间发生中断时，已产生结果按调用顺序输出且后续批次不执行；`plan_only=True` 下多批调用仍按顺序拦截；多批场景不触发图递归上限；现有 `max_steps` 仍只按模型轮次计数。
- Demo: 用脚本模型和记录调用时间戳的测试工具演示“读 → 写 → 读”严格顺序执行与多个只读调用并发执行两种场景。

#### 3.0 Tasks

- [x] 3.1 在 `microcode/tools/registry.py` 为 `ToolDefinition` / `make_tool` 增加 `is_concurrency_safe(input_data) -> bool` 声明（未声明时返回 `False`），在 `tool_to_langchain` 与 `ToolRegistry` 中保留原声明并提供 `ToolRegistry.is_concurrency_safe(name, input_data)` 统一查询；未知工具、MCP 工具、`Bash`、`git` 与未声明工具默认不安全。在 `list_files.py`、`file_tree.py`、`read_file.py`、`grep_files.py`、`code_nav.py`（`find_symbols` / `find_references`）、`tool_search.py`（`ToolSearch`）声明并发安全；在 `agent_tool.py` 仅对非后台且 `subagent_type` 属于 `PLAN_ONLY_AGENT_TYPES` 的 `Agent` 调用声明安全；不改变 `READ_ONLY_TOOLS` 语义与其它引用处。测试：`tests/test_tool_scheduling.py` 覆盖所有只读工具、`Agent` 探索/规划/通用/后台、未知工具、`Bash`、`git` 与 MCP 默认值。
- [x] 3.2 新增 `microcode/agent/scheduling.py`，实现纯函数 `plan_tool_batches(calls, is_safe)`：按模型返回顺序线性扫描，相邻并发安全调用合并为同一批，每个不安全调用单独成批，批次与批内顺序均与调用顺序一致；提供基于 `ToolRegistry` 与 `ToolCall` 的谓词适配。测试：`tests/test_tool_scheduling.py` 覆盖 `[Read, Read, Edit, Read, Read]`、`[Read, Edit, Read]`、空列表、单调用、全安全、全不安全与 Agent 条件安全的分批结果。
- [x] 3.3 重构 `microcode/agent/graph.py` 的有序批次调度：`TurnState` 增加有序批次队列及当前批状态，`_resume_payload`、初始输入与检查点恢复字段同步初始化/保留；`model_node` 产出调用后计算批次并只调度第一批；`after_model` 仅在当前批为至少 2 个并发安全调用时用 `Send("run_tool", ...)` 并行扇出，否则路由串行 `tool_node`；`tool_node` 与 `join_tools` 完成当前批后调度下一批，全部批次完成才返回 `model`；移除“混合批次把读调用提前并行”的旧策略，并核对/调整图递归上限使多批合法调用不提前触发限制且 `max_steps` 仍按模型轮次计数。测试：`tests/test_tool_batch.py` 覆盖 `[Read, Edit, Read]` 严格顺序、`[Read, Edit, Read, Read]` 的写后并行、三只读并发与按序写回、模型仅在全部批次后调用一次、多批不触发递归上限、`max_steps` 语义不变。
- [x] 3.4 适配与补充边界回归测试：在 `tests/test_tool_batch.py`、`tests/test_lc_graph.py` 中让测试工具显式声明并发安全，重写旧的“读先写后”混合批次断言为严格有序批次；补充并行批内/批间中断时结果按调用顺序输出且后续批次不执行、`plan_only=True` 多批调用按序拦截、未知工具与异常作为单调用批次按序处理；确认同步 `loop` 引擎保持模型顺序串行执行（可按需复用 `is_safe`，不引入并行）；运行 `tests/test_async_graph.py`、`tests/test_lc_graph.py`、`tests/test_plan_only.py` 回归；同步 `README.md` 中工具并行说明。测试：上述测试文件与 `README.md` diff。

### [ ] 4.0 异常调用检测、`loop_detected` 停止与文档回归

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_loop_detection.py tests/test_agent_events.py tests/test_agent_loop.py tests/test_async_graph.py tests/test_status.py tests/test_plan_only.py tests/test_tui.py tests/test_web_turns.py -q` 通过；脚本模型连续 3 轮调用未知工具 `missing_tool` 时前 2 次继续，第 3 次后回合结束，工具结果含 3 条 `Unknown tool: missing_tool`，`stop` 事件 `reason="loop_detected"`，tape 记录 `loop_detected`，助手说明消息存在且已持久化。
- Test: 未知工具 2 次后调用正常工具成功再调用未知工具 2 次不触发；连续 3 轮相同 `toolName + input`（如 `read_file` 不存在路径）调用返回 `ok=False` 时第 3 次后触发 `loop_detected`；仅 2 次后换不同参数或成功结果会重置计数；`{"a":1,"b":2}` 与 `{"b":2,"a":1}` 视为同一签名。
- Test: 单次响应包含 `[未知工具, 未知工具, 未知工具, 已知写工具]` 时第 3 个未知工具后立即终止且后续写工具不执行；包含 `[未知工具, 未知工具, 已知读工具, 未知工具]` 时已知工具重置计数、不触发终止；隐藏 MCP 工具的“先 ToolSearch”提示不计入未知工具计数。
- Test: `status_from_stop_reason("loop_detected") == "Failed"` 且 `reason_label("loop_detected")` 返回可读说明；CLI `_print_event`、TUI 和网页 `_emit_agent_event` 收到该停止原因后状态显示 `Failed`；同步 `loop` 引擎连续 3 次未知工具同样提前终止并返回说明消息。
- Test: 全量 `.\.venv\Scripts\python.exe -m pytest -q --tb=short` 通过，未新增依赖；`README.md` 与 `docs/design.md` 已更新有序批次、`usage`/耗时事件、环境提示模块、消息层日期与 `loop_detected` 说明；历史规格 01–16 未回写。
- Demo: 用脚本模型在临时目录连续请求不存在的工具，展示第 2 次后继续、第 3 次后以 `loop_detected` 停止并显示 `Failed` 状态。

#### 4.0 Tasks

- [ ] 4.1 新增 `microcode/agent/loop_guard.py` 共享异常检测模块：维护连续未知工具计数与连续相同失败调用计数，阈值为 3；未知工具判定排除隐藏 MCP 工具的“先 ToolSearch”提示；任何已知工具结果（成功或失败）重置未知计数；成功结果重置失败计数，失败调用使用 `toolName + json.dumps(input, sort_keys=True, ensure_ascii=False)` 形成稳定签名，签名变化时从 1 重新计数；达到阈值返回终止信号及统一可读说明。测试：`tests/test_loop_detection.py` 单元覆盖未知/失败计数增减、键序等价签名、阈值 3、2 次不触发与说明关键词。
- [ ] 4.2 在 `microcode/agent/graph.py` 的 `TurnState` 接入异常检测状态：新回合初始化为 0，恢复检查点时保留计数；在串行 `tool_node`（正常、`plan_only` 拦截、未知工具、工具异常）和并行 `join_tools` 中按模型调用顺序逐个应用结果。第 3 次异常结果写回消息、发出 `tool_result`、写入 tape 后立即结束回合：不再调用模型、不执行同一响应尚未执行的后续批次；调用 `tape.record_stop("loop_detected", ...)`、发出 `stop(reason="loop_detected")`、通过 `on_assistant_message` 输出并持久化助手说明、发出 `final`。测试：`tests/test_loop_detection.py` 覆盖 3 次未知工具、3 次相同失败、2 次后成功/换参不触发、不同键序等价、`[未知, 未知, 未知, 写]` 跳过后续写、`[未知, 未知, 已知读, 未知]` 重置、隐藏 MCP 不计数与检查点恢复保留计数。
- [ ] 4.3 让同步 `microcode/agent/loop.py` 复用 `microcode/agent/loop_guard.py`：按模型顺序逐个处理工具结果（含未知工具、异常与 `plan_only` 拦截），达到阈值时立即终止并返回与图引擎相同的说明消息与 `loop_detected` 语义；若传入 `on_event` 则发出对应的 `stop`/`final` 事件，保持现有回调签名不变；2 次以内异常仍返回错误结果让模型下一轮自我修正。测试：`tests/test_loop_detection.py` 与 `tests/test_agent_loop.py` 覆盖 `engine="loop"` 连续 3 次未知工具提前终止、2 次后成功不终止以及与图引擎说明文案一致。
- [ ] 4.4 在 `microcode/turn_status.py` 中把 `loop_detected` 纳入 `status_from_stop_reason` → `Failed`，并让 `reason_label("loop_detected")` 返回可读说明；确认 CLI `_print_event`、TUI `on_event` 与网页 `_emit_agent_event`/回合完成状态通过现有映射显示 `Failed`，不新增公开状态词。测试：`tests/test_status.py`、`tests/test_agent_events.py`、`tests/test_tui.py`、`tests/test_web_turns.py` 覆盖函数映射与三端停止状态输出。
- [ ] 4.5 更新 `README.md` 与 `docs/design.md`，记录有序并发批次、`usage` / `tool_result.duration_ms` 事件、`environment` / `plan-mode` 提示模块、消息层日期注入、异常检测与 `loop_detected` 状态映射；不修改历史规格 01–16。运行全量 `.\.venv\Scripts\python.exe -m pytest -q --tb=short`，确认无新增依赖且所有新增/既有测试通过。测试：全量 pytest 结果与文档 diff。
