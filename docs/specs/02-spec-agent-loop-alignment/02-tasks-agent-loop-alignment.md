# 02-tasks-agent-loop-alignment.md

对应规格：`docs/specs/02-spec-agent-loop-alignment/02-spec-agent-loop-alignment.md`

实现时采用以下已记录假设：

- 只改默认图路径。`MICROCODE_AGENT_ENGINE=loop` 保持现状。
- 读类名单固定为：`list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`。名单外一律当写类。
- 网页事件名可以沿用现有 SSE 名称，但必须能区分规格列出的事件种类和终止原因。
- 网页上 plan-only 控件和取消按钮的位置，以实现时不破坏现有三栏布局为准。
- 若模型只在最终说明里写了计划、没有发起写类工具，计划清单仍须整理出有序条目，且不得在 plan-only 期间执行。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；用 `pytest` 回归；默认图路径；CLI / TUI / 网页共用会话；写文件和跑命令默认审批 | none |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | 测试目录为 `tests/`；开发依赖只有 pytest；不新增第三方依赖 | none |
| `web/package.json` | yes | 网页用 Vite + React；`npm run build` 产出静态文件；`oxlint` 做前端检查 | none |
| `docs/design.md` | yes | 不写 `.env`；路径不得离开工作区；失败工具可从回合记录查看 | none |

规范置信度：中。根目录 `README.md` 和 `pyproject.toml` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/agent/graph.py` | 默认图路径。本次要在这里发出统一事件、按读/写分组执行、接入 plan-only 拦截和取消。 |
| `microcode/agent/cancel.py` | 本轮取消信号。生成、工具和等待都会轮询它。 |
| `microcode/agent/loop.py` | 旧 loop 引擎。本次保持现状，只做回归确认。 |
| `microcode/types.py` | `AgentStep`、`ModelAdapter` 需要带上结束原因，并允许 thinking 增量回调。 |
| `microcode/model/langchain.py` | 默认模型适配器。流式时要转发 thinking，并在响应收齐后才交出完整工具调用。 |
| `microcode/model/messages.py` | 把模型消息转成 `AgentStep`，并保持 thinking 回放内容不被展示事件改写。 |
| `microcode/model/mock.py` | `--mock` 和测试替身需要能产出工具调用、thinking 和可取消的等待。 |
| `microcode/tools/registry.py` | 执行工具、审批等待和现有超时。plan-only 拦截和取消检查要接到这条执行路径。 |
| `microcode/tools/task.py` | 现有 `READ_ONLY_TOOLS` 名单。本次继续用它判断读类。 |
| `microcode/session/store.py` | 会话要保存 plan-only 开关，并在恢复会话后保持该状态。 |
| `microcode/session/plan.py` | plan-only 命令解析、写类拦截文案和计划清单整理。 |
| `microcode/app/repl.py` | CLI / REPL 斜杠命令。新增 `/plan`、`/plan on`、`/plan off`，并消费循环事件。 |
| `microcode/app/main.py` | CLI 入口。默认引擎回合要把事件接到现有输出。 |
| `microcode/tui/app.py` | TUI 要显示 thinking、工具过程和取消结果。 |
| `microcode/tui/commands.py` | TUI 斜杠命令表要加入 `/plan`。 |
| `microcode/server/turns.py` | 网页回合要把循环事件转成 SSE，并让取消在非等待状态也生效。 |
| `microcode/server/app.py` | 网页取消接口和 plan-only 查看/切换接口。 |
| `web/src/App.jsx` | 网页要显示新增事件，并提供 plan-only 开关和随时可点的取消。 |
| `tests/test_agent_events.py` | 新建：覆盖 ReAct 循环、统一事件、thinking 和终止原因。 |
| `tests/test_tool_batch.py` | 新建：覆盖读类并发、混合批次和写类串行。 |
| `tests/test_plan_only.py` | 新建：覆盖 plan-only 拦截、计划清单、批准和拒绝。 |
| `tests/test_turn_cancel.py` | 新建：覆盖模型生成中、工具执行中、审批等待中的取消。 |
| `tests/test_lc_graph.py` | 现有图路径、只读并行和中断回归。 |
| `tests/test_agent_loop.py` | 现有 loop 引擎回归。 |
| `tests/test_permissions.py` | 现有 `/mode` 和审批回归。 |
| `tests/test_tool_timeout.py` | 现有工具超时回归。 |
| `tests/test_tool_errors.py` | 现有中断和错误收口回归。 |
| `tests/test_web_commands.py` | 网页斜杠命令和 plan-only 开关回归。 |
| `tests/test_web_turns.py` | 网页回合事件和取消回归。 |
| `tests/test_web_decisions.py` | 网页审批等待中的取消回归。 |
| `tests/test_tui.py` | TUI 显示 thinking、工具过程和 `/plan`。 |
| `tests/test_repl.py` | REPL 斜杠命令回归。 |
| `tests/test_session.py` | 会话保存和恢复 plan-only 状态。 |
| `tests/test_lc_model.py` | 模型适配器 thinking 转发回归。 |
| `pyproject.toml` | 确认不新增第三方依赖。 |
| `web/package.json` | 网页改动后按现有脚本构建和检查。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `pytest`。
- 新增测试放在 `tests/`，与现有 `test_*.py` 命名一致。
- 网页改动后运行 `npm run build`；需要时再运行 `npm run lint`。
- 不引入新的第三方依赖。
- 证明材料只用临时目录、`--mock` 和本地 pytest，不写入真实密钥。
- 实现默认图路径时，不要改 `microcode/agent/loop.py` 的现有行为。

## Tasks

### [x] 1.0 让默认图路径发出统一事件，并给出可区分的终止原因

#### 1.0 Proof Artifact(s)

- Test: `pytest tests/test_agent_events.py` 通过，证明默认图路径在无工具调用时结束，在有工具调用时回填后再请求模型，并且仍等完整响应和完整工具参数后才执行工具
- Test: `pytest tests/test_agent_events.py -k events` 通过，证明一轮脚本模型能收到用户消息、模型文本、工具开始、工具结果和最终回复事件
- Test: `pytest tests/test_agent_events.py -k thinking` 通过，证明带 thinking 的脚本响应会发出 thinking 事件，不带 thinking 的响应不发这类事件，且回放用的 thinking 内容不被改写
- Test: `pytest tests/test_agent_events.py -k stop_reason` 通过，证明无工具调用、达到最大轮数、取消、出错时，结束事件或等价结果带有可区分的终止原因；供应商没有结束原因字段时，仍按无工具调用结束且不报错
- Test: `pytest tests/test_web_turns.py -k events` 通过，证明网页 SSE 能区分用户消息、thinking、模型文本、工具开始、工具结果、最终回复和错误
- Test: `pytest tests/test_tui.py -k events` 通过，证明 TUI 能显示 thinking、模型文本和工具过程
- CLI: `microcode --once --mock --no-tui "列出 microcode 目录"` 或等价的默认引擎 `--mock` 命令能看到过程输出和最终回复
- Test: `pytest tests/test_agent_loop.py tests/test_lc_graph.py` 中现有 loop 引擎用例继续通过，证明本次没有改 loop 路径

#### 1.0 Tasks

- [x] 1.1 在 `microcode/types.py` 为模型步骤增加可选结束原因字段；没有该字段时保持现在的 `assistant` / `tool_calls` 行为。
- [x] 1.2 修改 `microcode/model/langchain.py` 和 `microcode/model/messages.py`：流式展示文本和 thinking，但必须等整段响应收齐、工具参数完整后，才返回可执行的工具调用。
- [x] 1.3 在默认图路径增加统一事件出口。至少发出用户消息、模型 thinking、模型文本、工具调用开始、工具结果、最终回复、错误。现有回调可以继续作为适配层。
- [x] 1.4 让 CLI、TUI、网页都消费这些事件。网页可沿用现有 SSE 名称，但必须能区分规格列出的事件种类。
- [x] 1.5 每轮结束后写出终止原因，至少区分：没有工具调用、供应商明确结束原因、达到最大轮数、用户取消、出错。
- [x] 1.6 保持 thinking 回放内容不被展示事件改写。没有 thinking 的模型不发 thinking 事件。
- [x] 1.7 不修改 `microcode/agent/loop.py` 的现有循环行为。
- [x] 1.8 新建 `tests/test_agent_events.py`，并补充 `tests/test_web_turns.py`、`tests/test_tui.py`、`tests/test_lc_model.py` 中与事件和 thinking 相关的用例。
- [x] 1.9 运行 `pytest tests/test_agent_events.py tests/test_web_turns.py tests/test_tui.py tests/test_lc_model.py tests/test_agent_loop.py tests/test_lc_graph.py`，并运行本父任务中的 CLI `--mock` 命令。

### [x] 2.0 让同一批工具先并发读类，再按原顺序串行写类

#### 2.0 Proof Artifact(s)

- Test: `pytest tests/test_tool_batch.py -k read_parallel` 通过，证明一批两个读类替身工具的执行时间重叠，且回填顺序与调用顺序一致
- Test: `pytest tests/test_tool_batch.py -k mixed_batch` 通过，证明一批同时包含读类和写类时，读类先完成，写类随后按原顺序执行，回填顺序仍与调用顺序一致
- Test: `pytest tests/test_lc_graph.py -k test_read_only_tools_run_in_parallel_and_keep_call_order` 通过，证明原来“整批只读可并发”的场景没有被破坏
- Test: `pytest tests/test_tool_batch.py -k write_class` 通过，证明 `code_review`、`git`、`load_skill` 等名单外工具按写类串行，不进入读类并发
- Test: `pytest tests/test_tool_batch.py -k single_tool` 通过，证明只有一个工具，或该批没有可并发的多个读类工具时，仍按现有方式执行

#### 2.0 Tasks

- [x] 2.1 继续用 `microcode/tools/task.py` 里的现有只读名单判断读类。名单外工具一律当写类。
- [x] 2.2 修改默认图路径：同一批里有多个读类工具时，先并发执行这些读类工具。
- [x] 2.3 同一批里的写类工具必须等该批读类全部完成后，再按模型给出的原顺序串行执行。
- [x] 2.4 回填给模型的工具结果保持模型原来的调用顺序，不按完成先后重排。
- [x] 2.5 只有一个工具，或该批没有可并发的多个读类工具时，保持现有执行方式。
- [x] 2.6 新建 `tests/test_tool_batch.py`，覆盖读类并发、混合批次、写类名单、单工具批次和回填顺序。
- [x] 2.7 运行 `pytest tests/test_tool_batch.py tests/test_lc_graph.py`。

### [x] 3.0 增加独立的 plan-only 开关、写类拦截和计划审批

#### 3.0 Proof Artifact(s)

- Test: `pytest tests/test_plan_only.py -k intercept` 通过，证明 `/plan on` 后写类工具被拦截且工作区文件不被修改，读类工具仍可执行
- Test: `pytest tests/test_plan_only.py -k plan_list` 通过，证明 plan-only 回合结束后能读到有序计划清单和最终规划说明；即使模型没有发起写类工具，清单仍有有序条目
- Test: `pytest tests/test_plan_only.py -k approve` 通过，证明批准计划后 plan-only 仍保持打开，且不会自动开始写操作
- Test: `pytest tests/test_plan_only.py -k continue_after_off` 通过，证明要真正改动时，必须先 `/plan off`，再发送继续执行的消息，写类工具才会重新可用
- Test: `pytest tests/test_plan_only.py -k reject` 通过，证明拒绝或未明确批准后，plan-only 仍保持打开
- Test: `pytest tests/test_plan_only.py -k plan_list` 通过，证明计划清单只用于展示和审批，plan-only 打开期间不会拿去执行
- CLI: 在默认引擎会话中运行 `/plan`、`/plan on`、`/plan off`，输出能显示当前会话的打开或关闭状态
- Test: `pytest tests/test_web_commands.py tests/test_web_turns.py -k plan` 通过，证明网页对应控件能查看和切换当前会话的 plan-only 状态
- Test: `pytest tests/test_permissions.py` 通过，证明 `/mode read` 的现有含义没有被改掉

#### 3.0 Tasks

- [x] 3.1 在会话状态中增加与 `permission_mode` 分开的 plan-only 开关，默认关闭，并随会话保存和恢复。
- [x] 3.2 在 CLI / REPL / TUI 增加 `/plan`、`/plan on`、`/plan off`。`/plan` 只查看当前状态。
- [x] 3.3 在网页增加查看、打开、关闭 plan-only 的控件和对应接口。控件位置不得破坏现有三栏布局。
- [x] 3.4 plan-only 打开后，默认图路径只执行读类工具。写类工具被拦截，不改工作区，并提示用户先关闭 plan-only。
- [x] 3.5 不修改 `/mode read` 的现有拦截文案和权限行为。
- [x] 3.6 plan-only 回合结束时生成有序计划清单和最终规划说明。每条清单至少包含写类动作、目标路径或命令摘要、以及原因。
- [x] 3.7 提供批准和拒绝计划的入口。批准只记录认可，不关闭 plan-only，也不执行写类工具。
- [x] 3.8 拒绝或未明确批准时，保持 plan-only 打开，并允许继续只读提问。用户要真正改动时，须先 `/plan off`，再发送一条继续执行的消息。
- [x] 3.9 新建 `tests/test_plan_only.py`，并补充会话、REPL、TUI、网页相关用例。
- [x] 3.10 运行 `pytest tests/test_plan_only.py tests/test_permissions.py tests/test_session.py tests/test_repl.py tests/test_tui.py tests/test_web_commands.py tests/test_web_turns.py`，并运行本父任务中的 CLI `/plan` 命令。网页改动后运行 `npm run build`。

### [x] 4.0 让三端都能在生成、执行和等待中取消，并保留现有超时

#### 4.0 Proof Artifact(s)

- Test: `pytest tests/test_turn_cancel.py -k cancel_during_model` 通过，证明模型生成中发出取消后，本轮以用户取消结束，且不再执行后续工具
- Test: `pytest tests/test_turn_cancel.py -k cancel_during_tool` 通过，证明工具执行中发出取消后，已完成结果保留，未完成调用记为取消
- Test: `pytest tests/test_turn_cancel.py -k session_consistent` 通过，证明取消后会话消息和已完成工具结果仍可继续对话，且没有半截未记录的成功写入
- Test: `pytest tests/test_turn_cancel.py -k cancel_during_wait` 通过，证明审批等待中取消后本轮结束，且不会把这次等待当成批准
- Test: `pytest tests/test_tool_timeout.py tests/test_tools.py -k timeout` 通过，证明现有工具超时仍然有效，且超时失败与用户取消可以区分
- Test: `pytest tests/test_web_turns.py tests/test_web_decisions.py -k cancel` 通过，证明网页在非等待状态下也能取消当前轮，不再只能得到“当前不在等待决定”的拒绝
- Test: `pytest tests/test_tool_errors.py -k interrupt tests/test_lc_graph.py -k interrupt` 通过，证明现有 Ctrl+C / `KeyboardInterrupt` 仍能结束当前轮，并与新的取消终止原因一致
- Test: `pytest` 全量通过，且 `pyproject.toml` 的 dependencies / optional-dependencies 与本次开始前一致

#### 4.0 Tasks

- [x] 4.1 为默认图路径增加本轮取消信号。CLI、TUI、网页都能在模型生成中、工具执行中、审批或提问等待中发出取消。
- [x] 4.2 取消后本轮以“用户取消”终止。已完成的工具结果保留，未完成的调用记为取消。
- [x] 4.3 同步工具若不能立刻停下，本轮仍尽快以取消结束；晚到结果不得再改写已经结束的本轮。
- [x] 4.4 修改网页取消接口：当前轮只要还在进行，就可以取消，不再要求必须正处于等待决定。
- [x] 4.5 保持现有工具超时、内部超时和审批等待不计时的规则。超时失败与用户取消必须能区分。
- [x] 4.6 保持 CLI / TUI 的 Ctrl+C 仍能结束当前轮，并使用与取消相同的终止原因。
- [x] 4.7 新建 `tests/test_turn_cancel.py`，并补充网页取消用例。
- [x] 4.8 运行 `pytest tests/test_turn_cancel.py tests/test_tool_timeout.py tests/test_tools.py tests/test_tool_errors.py tests/test_lc_graph.py tests/test_web_turns.py tests/test_web_decisions.py`。
- [x] 4.9 运行全量 `pytest`，并确认 `pyproject.toml` 的依赖与本次开始前一致。网页改动后运行 `npm run build`。

## Requirement Traceability

| Spec requirement | Task | Planned test artifact |
| --- | --- | --- |
| 默认图路径继续按 ReAct 运转，等完整响应和完整参数后再执行工具 | 1.1, 1.2, 1.8 | `pytest tests/test_agent_events.py` |
| 循环向外吐出用户消息、thinking、模型文本、工具开始、工具结果、最终回复、错误 | 1.3, 1.8 | `pytest tests/test_agent_events.py -k events` |
| CLI、TUI、网页都能看到上述事件 | 1.4, 1.8 | `pytest tests/test_web_turns.py -k events`；`pytest tests/test_tui.py -k events`；CLI `--mock` 过程输出 |
| thinking 及时发出，没有 thinking 则不发，回放内容不被改写 | 1.2, 1.6, 1.8 | `pytest tests/test_agent_events.py -k thinking` |
| 终止原因能区分无工具调用、供应商结束原因、最大轮数、取消、出错 | 1.5, 1.8 | `pytest tests/test_agent_events.py -k stop_reason` |
| 没有供应商结束原因时仍按无工具调用结束，不报错 | 1.1, 1.5 | `pytest tests/test_agent_events.py -k stop_reason` |
| loop 引擎保持现状 | 1.7, 1.9 | `pytest tests/test_agent_loop.py tests/test_lc_graph.py` |
| 读类名单固定，名单外视为写类 | 2.1, 2.6 | `pytest tests/test_tool_batch.py -k write_class` |
| 多个读类先并发执行 | 2.2, 2.6 | `pytest tests/test_tool_batch.py -k read_parallel` |
| 写类在读类完成后按原顺序串行 | 2.3, 2.6 | `pytest tests/test_tool_batch.py -k mixed_batch` |
| 回填结果保持模型原来的调用顺序 | 2.4, 2.6 | `pytest tests/test_tool_batch.py -k "read_parallel or mixed_batch"` |
| 现有整批只读并行不被破坏 | 2.5, 2.7 | `pytest tests/test_lc_graph.py -k test_read_only_tools_run_in_parallel_and_keep_call_order` |
| 单工具或无可并发多读类时保持现有执行方式 | 2.5, 2.6 | `pytest tests/test_tool_batch.py -k single_tool` |
| 并发只改变读类时机，工具仍须参数完整后执行 | 1.2, 2.5 | `pytest tests/test_agent_events.py` |
| 独立 plan-only 开关，CLI / TUI 用 `/plan`，网页有对应控件 | 3.1, 3.2, 3.3 | CLI `/plan` 命令；`pytest tests/test_web_commands.py tests/test_web_turns.py -k plan` |
| plan-only 只跑读类，写类拦截且不改工作区 | 3.4, 3.9 | `pytest tests/test_plan_only.py -k intercept` |
| `/mode read` 含义不变 | 3.5, 3.10 | `pytest tests/test_permissions.py` |
| 回合结束交出有序计划清单和最终规划说明 | 3.6, 3.9 | `pytest tests/test_plan_only.py -k plan_list` |
| 批准计划后不关闭开关、不自动开工 | 3.7, 3.9 | `pytest tests/test_plan_only.py -k approve` |
| 真正改动前须先关闭 plan-only，再发送继续执行的消息 | 3.8, 3.9 | `pytest tests/test_plan_only.py -k continue_after_off` |
| 拒绝或未明确批准后保持 plan-only 打开 | 3.8, 3.9 | `pytest tests/test_plan_only.py -k reject` |
| 计划清单只用于展示和审批，plan-only 期间不得执行 | 3.4, 3.6, 3.9 | `pytest tests/test_plan_only.py -k "intercept or plan_list"` |
| 三端都能在模型生成、工具执行、审批等待中取消 | 4.1, 4.4, 4.7 | `pytest tests/test_turn_cancel.py`；`pytest tests/test_web_turns.py tests/test_web_decisions.py -k cancel` |
| 取消后保留已完成结果，未完成调用记为取消 | 4.2, 4.7 | `pytest tests/test_turn_cancel.py -k cancel_during_tool` |
| 取消后会话可继续对话，不留下半截未记录的成功写入 | 4.2, 4.7 | `pytest tests/test_turn_cancel.py -k session_consistent` |
| 晚到的同步工具结果不得改写已结束的本轮 | 4.3, 4.7 | `pytest tests/test_turn_cancel.py -k cancel_during_tool` |
| 现有超时保持不变，且与取消可区分 | 4.5, 4.8 | `pytest tests/test_tool_timeout.py tests/test_tools.py -k timeout` |
| Ctrl+C 仍能结束当前轮，并与取消终止原因一致 | 4.6, 4.8 | `pytest tests/test_tool_errors.py -k interrupt tests/test_lc_graph.py -k interrupt` |
