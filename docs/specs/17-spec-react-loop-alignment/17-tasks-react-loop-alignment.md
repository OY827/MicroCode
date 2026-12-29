# 17-tasks-react-loop-alignment.md

对应规格：`docs/specs/17-spec-react-loop-alignment/17-spec-react-loop-alignment.md`

已拍板选择：`docs/specs/17-spec-react-loop-alignment/17-questions-1-react-loop-alignment.md`（1A、2A、3A、4A、5A）。

实现时采用以下已记录假设：

- 保留现有 LangGraph `StateGraph`、`Send`、条件边、checkpoint 和中断恢复机制；不把主链路改回 while 循环，不引入新依赖。
- 新增事件字段和 `usage` 事件均为向后兼容的增量字段；现有事件类型、字段、回调签名和 `UsageLedger` 持久化格式不变。
- `environment` 模块优先级 20，`plan-mode` 模块优先级 70（仅 `plan_only=True` 时装配），现有模块优先级不变；系统提示不含日期或时间。
- 日期上下文只附加到发给模型的请求副本的最后一条 `user` 消息，不修改会话历史、SQLite、tape、事件或 UI。
- 工具并发安全默认 `False`，只声明现有只读工具与只读 `Agent`；批次严格按模型返回顺序执行，`Bash`、`git`、MCP 和未知工具保持串行。
- 连续 3 次未知工具或同一 `toolName + input` 连续 3 次失败后结束回合，新增停止原因 `loop_detected`，映射到现有状态词 `Failed`；同步 `loop` 引擎复用同一规则。
- 测试不联网、不调用真实模型，使用临时目录、临时 SQLite、`--mock` 与脚本模型；测试命令为仓库根目录 `.\.venv\Scripts\python.exe -m pytest`。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；LangGraph/LangChain 编排；只读工具并行、写操作串行；CLI/TUI/网页共用工具与审批语义；写文件和跑命令需审批；测试不联网、不调用真实模型，`--mock` 可离线；`pytest` 为测试入口 | README 目前写“只读工具并行执行，写操作保持串行”，未描述严格有序批次；任务 3.0 完成后需同步 README 描述，实现以规格 17 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；`pytest` 配置 `pythonpath=["."]`、`testpaths=["tests"]`；已有依赖含 `langgraph`、`langchain-core`、`langchain-anthropic`、`langchain-openai`、`langgraph-checkpoint-sqlite`、`PyYAML`、`mcp`；不新增依赖 | none |
| `.gitignore` | yes | `.microcode/*` 默认忽略，会话库、记忆和工具结果不入库；`.env` 不入库 | none |
| `docs/design.md` | yes | 现有文档记录 LangGraph 图与循环两条执行路径、只读并行与写串行、统一状态词 `Idle/Working/Waiting/Stopped/Failed/Done`、审批与工具语义 | 尚未描述有序批次、`usage`/耗时事件、`loop_detected` 和环境提示模块；任务 4.0 完成后同步 |

规范置信度：中。`README.md`、`pyproject.toml`、`.gitignore`、`docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

父任务按规格的 4 个可演示单元排列，依赖顺序为：事件流可观测性 → 提示与环境/日期 → 调度顺序与并发声明 → 异常调用检测与文档回归。

## Tasks

### [ ] 1.0 事件流补齐 `usage` 事件与工具耗时

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_agent_events.py tests/test_agent_loop.py tests/test_async_graph.py -q` 通过；脚本模型完成一次工具调用加一次最终回复的回合，`on_event` 恰好收到 2 次 `usage` 事件，第一次的 `input_tokens` / `output_tokens` 等于脚本 `TokenUsage`、累计 `calls` 为 1，第二次累计 `calls` 为 2，传入 `UsageLedger` 时累计字段与 ledger 一致。
- Test: 模型未返回 `usage` 时仍发出一次 `usage` 事件且 `estimated=True`、token 为正整数；未传 `UsageLedger` 时同一回合两次调用的累计值递增；上下文溢出重试只为最终成功的模型调用发出一次 `usage` 事件。
- Test: 串行单调用、两个及以上只读并行、`plan_only` 拦截、未知工具和工具抛异常五条路径下，`tool_result` 事件都包含非负整数 `duration_ms`，并行场景中耗时来自实际执行而非 0。
- Test: 不传 `on_event` 时现有回合测试行为不变；`tests/test_agent_events.py`、`tests/test_web_turns.py`、`tests/test_async_graph.py` 中依赖旧事件字段的断言继续通过；CLI `_print_event`、TUI `on_event`、网页 `_emit_agent_event` 能安全忽略新事件类型。
- Demo: 在临时目录用脚本模型运行一次带工具的回合，收集 `on_event` 输出，展示 `usage` 事件字段与每次 `tool_result` 的 `duration_ms`。

#### 1.0 Tasks

TBD

### [ ] 2.0 系统提示环境模块、`plan-mode` 模块与消息层日期

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_instructions.py tests/test_prompt.py tests/test_plan_only.py -q` 通过；`build_system_prompt("base", cwd)` 输出按 `base → environment → custom-instructions → init → long-term-memory → skills → deferred-mcp → compact-hint` 顺序拼接，包含 cwd 绝对路径、操作系统名称和对应 shell，同一 cwd 连续两次输出逐字节相同且不含日期或时间戳。
- Test: `build_system_prompt("base", cwd, plan_only=True)` 包含 `plan-mode` 模块并位于 `environment` 之后、`custom-instructions` 之前；`plan_only=False` 或未传时不含该模块；CLI/TUI/网页调用点在 `/plan on` 与 `/plan off` 后系统消息同步变化；`plan_only=True` 时写工具调用仍被节点硬拦截并返回拒绝结果。
- Test: 固定时钟为 `2026-12-29` 时，脚本模型收到的请求最后一条用户消息末尾包含该日期；传入 `run_user_turn` / `arun_user_turn` 的消息列表、`user_message` 事件、SQLite 会话和 UI 展示文本中用户消息仍为原始文本，系统消息不含日期；mock 时钟推进到次日时系统提示逐字节不变，仅请求副本日期变化。
- Test: 默认 LangGraph 引擎与同步 `loop` 引擎下日期注入结果一致；请求中没有 `user` 消息时不做修改。
- Demo: 在临时工作区用 `--mock` 启动会话打印发给模型的请求副本，展示系统提示的环境模块与最后一条用户消息末尾的日期，同时展示会话历史中不含日期文本。

#### 2.0 Tasks

TBD

### [ ] 3.0 工具并发安全声明与有序并发分批

#### 3.0 Proof Artifact(s)

- Test: 单元测试验证 `plan_tool_batches` 把 `[Read, Read, Edit, Read, Read]` 切为 3 批（2 并行、1 串行、2 并行），`[Read, Edit, Read]` 切为严格按 Read → Edit → Read 执行的三批；未知工具、`Bash`、`git`、MCP 工具默认并发不安全；`Agent(subagent_type="explore")` 与 `Agent(subagent_type="plan")` 非后台时安全，`Agent(subagent_type="general")` 与后台 `Agent` 不安全；现有只读集合 `list_files / file_tree / read_file / grep_files / find_symbols / find_references / ToolSearch` 声明为安全。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_tool_batch.py tests/test_async_graph.py tests/test_lc_graph.py tests/test_plan_only.py -q` 通过；脚本模型返回 `[read_file A, edit_file B, read_file C]` 时工具执行日志严格为 A → B → C，B 完成前 C 未开始，模型仅在所有批完成后收到一次结果并继续。
- Test: 返回 `[read_file A, read_file B, read_file C]` 时三个只读调用并发执行（同步屏障或耗时断言至少两个重叠），结果与事件按 A、B、C 顺序写回；返回 `[read_file A, edit_file B, read_file C, read_file D]` 时执行日志为 A → B → (C、D 并行)，最终消息顺序为 A、B、C、D。
- Test: 并行批或批间发生中断时，已产生结果按调用顺序输出且后续批次不执行；`plan_only=True` 下多批调用仍按顺序拦截；多批场景不触发图递归上限；现有 `max_steps` 仍只按模型轮次计数。
- Demo: 用脚本模型和记录调用时间戳的测试工具演示“读 → 写 → 读”严格顺序执行与多个只读调用并发执行两种场景。

#### 3.0 Tasks

TBD

### [ ] 4.0 异常调用检测、`loop_detected` 停止与文档回归

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_agent_loop.py tests/test_async_graph.py tests/test_status.py tests/test_plan_only.py -q` 通过；脚本模型连续 3 轮调用未知工具 `missing_tool` 时前 2 次继续，第 3 次后回合结束，工具结果含 3 条 `Unknown tool: missing_tool`，`stop` 事件 `reason="loop_detected"`，tape 记录 `loop_detected`，助手说明消息存在且已持久化。
- Test: 未知工具 2 次后调用正常工具成功再调用未知工具 2 次不触发；连续 3 轮相同 `toolName + input`（如 `read_file` 不存在路径）调用返回 `ok=False` 时第 3 次后触发 `loop_detected`；仅 2 次后换不同参数或成功结果会重置计数；`{"a":1,"b":2}` 与 `{"b":2,"a":1}` 视为同一签名。
- Test: 单次响应包含 `[未知工具, 未知工具, 未知工具, 已知写工具]` 时第 3 个未知工具后立即终止且后续写工具不执行；包含 `[未知工具, 未知工具, 已知读工具, 未知工具]` 时已知工具重置计数、不触发终止；隐藏 MCP 工具的“先 ToolSearch”提示不计入未知工具计数。
- Test: `status_from_stop_reason("loop_detected") == "Failed"` 且 `reason_label("loop_detected")` 返回可读说明；CLI `_print_event`、TUI 和网页 `_emit_agent_event` 收到该停止原因后状态显示 `Failed`；同步 `loop` 引擎连续 3 次未知工具同样提前终止并返回说明消息。
- Test: 全量 `.\.venv\Scripts\python.exe -m pytest -q --tb=short` 通过，未新增依赖；`README.md` 与 `docs/design.md` 已更新有序批次、`usage`/耗时事件、环境提示模块、消息层日期与 `loop_detected` 说明；历史规格 01–16 未回写。
- Demo: 用脚本模型在临时目录连续请求不存在的工具，展示第 2 次后继续、第 3 次后以 `loop_detected` 停止并显示 `Failed` 状态。

#### 4.0 Tasks

TBD
