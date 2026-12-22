# 01-spec-tool-system-refactor.md

## Introduction/Overview

MicroCode 的工具层目前同时存在两套形态：内置工具是 LangChain `@tool` 函数，MCP 和测试替身走 `ToolDefinition`。注册入口分散，执行层也没有统一超时。本功能把工具收成同一套 Tool 契约，全部经 registry 注册，并在执行时统一处理超时和错误。目标是让后续加工具、查工具、跑工具都走同一条路径，同时保持现有工具名称、参数和对外行为不变。

## Goals

- 提供一份统一的 Tool 契约，内置工具、测试替身和 MCP 工具都满足该契约。
- 所有可调用工具只通过 registry 注册和查找；CLI 启动时仍把 MCP 工具加入同一 registry。
- 为工具执行加上统一超时：无内部超时的普通工具默认 30 秒，`task` / `explore` 默认 120 秒，已有内部超时的工具保留原时限并加更宽的执行层兜底。
- 超时和未捕获异常收成该次工具的失败结果，本轮代理继续；`ToolResult` 仍只使用 `ok` 和 `output`。
- 除新增超时和把未捕获异常收成工具错误外，现有工具名称、参数、成功/失败文案、审批、路径限制和只读并行保持不变。

## User Stories

- **作为维护 MicroCode 的工程师**，我想让每个工具都实现同一份 Tool 契约，这样新增或修改工具时不必再同时维护函数包装和 `ToolDefinition` 两套形态。
- **作为维护 MicroCode 的工程师**，我想通过一个 registry 集中注册和查找工具，这样 CLI、测试和 MCP 扩展不会各自维护一份工具清单。
- **作为使用 MicroCode 改代码的人**，我想在工具卡住时尽快拿到明确的超时失败，而不是让整轮任务一直停住。
- **作为使用 MicroCode 改代码的人**，我想在审批或回答提问时不被普通工具的 30 秒上限打断，这样正常确认不会被误判成超时。
- **作为依赖现有评测和测试的工程师**，我想在这次重构后继续使用原来的工具名、参数和失败文案，这样现有用例和提示词不用跟着改语义。

## Demoable Units of Work

### Unit 1: 统一 Tool 契约与集中注册

**Purpose:** 让内置工具、测试替身和 MCP 工具以同一种契约进入同一个 registry，调用方只通过 registry 查找和列出工具。

**Functional Requirements:**

- 系统应提供一份统一的 Tool 契约。每份工具至少能给出稳定的 `name`、给模型看的说明、参数 schema，并能在给定输入和运行上下文后返回 `ToolResult`。
- 系统应让当前全部内置工具实现该 Tool 契约。内置工具名单与现在 `create_default_tool_registry()` 装入的名单一致，包括 `list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`、`code_review`、`edit_file`、`patch_file`、`write_file`、`batch_copy`、`batch_move`、`batch_delete`、`git`、`run_command`、`test_runner`、`await_job`、`todo_write`、`ask_user`、`web_fetch`、`web_search`、`load_skill`、`explore`、`task`。
- 系统应让测试中的替身工具和 MCP 包装工具也实现同一 Tool 契约。
- 系统应只接受满足 Tool 契约的对象进入 registry。registry 应按工具名注册、查找和列出工具。
- 系统应继续提供 `create_default_tool_registry()`、`create_subagent_tool_registry()` 和 `create_explore_tool_registry()`，三者装入的工具集合与现在一致。
- CLI 启动后，系统应继续把已连接的 MCP 工具加入该次运行使用的 registry。
- 网页回合应继续只加载内置工具，并且继续不自动连接 MCP。
- 用户或模型应继续使用现有工具名调用工具。未注册的工具名应继续得到 `Unknown tool: <name>`。

**Proof Artifacts:**

- Test: `pytest` 中针对 Tool 契约和 registry 的用例通过，证明内置工具、测试替身都能按同一契约注册和查找。
- Test: 现有 `tests/test_mcp.py` 通过，证明 MCP 工具仍能包装并执行。
- CLI: 启动后列出的内置工具名与重构前一致，证明集中注册没有漏掉现有工具。

### Unit 2: 统一执行超时

**Purpose:** 让每次工具调用都有明确时限，同时保留现有内部超时、审批等待和子代理的单独时限。

**Functional Requirements:**

- 系统应在工具执行层为每次工具调用施加超时，而不是只依赖个别工具自己的超时。
- 对当前没有内部超时的普通工具，系统应使用 30 秒默认执行超时。这类工具包括：`list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`、`code_review`、`edit_file`、`patch_file`、`write_file`、`batch_copy`、`batch_move`、`batch_delete`、`todo_write`、`load_skill`。
- 对已有内部超时的工具，系统应保留其现有内部超时和对外 timeout 参数。这些工具包括：`run_command`（默认 30 秒，上限 120 秒）、`test_runner`（默认 60 秒，上限 180 秒）、`await_job`（默认 120 秒，上限 120 秒）、`git`（30 秒）、`web_fetch`（20 秒）、`web_search`（15 秒）、MCP 工具调用（60 秒）。
- 对已有内部超时的工具，系统应再施加一个更宽的执行层兜底超时。兜底时限必须严格大于该工具当前允许的最大内部超时。内部超时和兜底超时中更早到达的那个生效。
- `ask_user` 的等待时间不计入执行超时。
- 写文件、跑命令、联网、测试和 git 写操作中的审批等待不计入执行超时。计时只覆盖实际执行时间。
- `task` 和 `explore` 应使用 120 秒执行超时。该时限只计算实际执行时间；子代理内部的审批等待不计入。子代理内部工具仍受各自超时约束。父调用的执行时间满 120 秒时，该次 `task` 或 `explore` 失败，并把失败结果交回父代理。
- 若一次子代理内部的 `test_runner` 合法运行超过 120 秒，该次 `task` 仍可能先因 120 秒上限失败。这是已确认的行为。
- 工具因执行层超时失败时，系统应返回 `ok=false` 的工具结果，并在 `output` 中给出稳定、可读的超时说明，说明中应包含工具名和超时秒数。
- 用户应能在工具结果或回合记录中看到该次调用超时，而不是只能看到整轮无响应。

**Proof Artifacts:**

- Test: 一个故意超过 30 秒且无内部超时的替身工具，执行后得到失败结果，且 `output` 含超时说明，证明普通工具默认超时生效。
- Test: `run_command` 在其现有 timeout 参数下仍按原规则超时，证明内部超时没有被 30 秒默认值提前切断。
- Test: 审批或 `ask_user` 等待超过 30 秒后仍可完成，证明等人时间不计入执行超时。
- Test: `task` / `explore` 的执行时间超过 120 秒时返回失败结果，证明子代理使用单独超时。

### Unit 3: 统一错误处理并保持对外行为

**Purpose:** 让超时、校验失败和未捕获异常都变成该次工具的失败结果，同时保持现有工具语义和测试断言。

**Functional Requirements:**

- 系统应继续使用只含 `ok` 和 `output` 的 `ToolResult`。本次不新增错误类别字段。
- 工具参数校验失败时，系统应继续把失败交回为该次工具的错误结果，本轮继续。
- 工具返回 `ok=false` 时，系统应继续把该 `output` 作为错误结果交回模型和用户。
- 工具执行中出现未捕获异常时，系统应将该次调用收成失败结果，本轮继续，不得让默认图执行路径或 `registry.execute()` 因该异常直接中断整轮。
- 工具执行层超时时，系统应按 Unit 2 返回失败结果，本轮继续。
- 用户按下中断时，系统应继续按现有方式结束本轮，不把中断改写成普通工具错误。
- 系统应保持现有工具名称、参数、成功/失败文案、审批流程、工作区路径限制、只读工具并行和写操作串行。
- 系统应保持 `edit_file` 只做单段替换、`patch_file` 继续承担同一文件的多段替换。
- 现有针对工具成功/失败文案的测试应在不改断言语义的前提下继续通过。允许为新增超时和未捕获异常补充新测试。

**Proof Artifacts:**

- Test: 一个会抛出未捕获异常的替身工具，经 `registry.execute()` 和图执行路径调用后，都得到 `ok=false` 的工具结果，且回合可以继续，证明异常被收口。
- Test: 现有 `tests/test_tools.py`、`tests/test_permissions.py`、`tests/test_command_guard.py`、`tests/test_shortcuts.py` 通过，证明对外行为保持不变。
- CLI: 一次会触发工具失败的现有操作仍返回原来的失败文案，证明错误收口没有改写既有消息。

## Non-Goals (Out of Scope)

1. **不把 `edit_file` 改成多段编辑**：`patch_file` 已经覆盖同一文件的多段替换，本次保持两者现有分工。
2. **不让网页自动连接 MCP**：网页继续只加载内置工具，MCP 连接仍只发生在 CLI 启动路径。
3. **不给 `ToolResult` 增加错误类别字段**：超时和异常只通过稳定的 `output` 文案区分。
4. **不改模型适配、记忆检索、会话检查点和评测脚本的业务语义**：这些模块只在调用工具的入口上继续使用 registry。
5. **不新增自动重试**：超时或失败后不自动再跑同一工具。
6. **不把同步阻塞调用改造成可强制杀死的异步运行时**：若底层调用无法立刻停下，调用方仍必须按时收到超时结果。

## Design Considerations

本次没有新的界面布局要求。用户能观察到的变化只有：过去可能一直卡住的工具调用，现在会在超时后返回失败说明。审批、提问、工具开始/结束事件的现有展示方式保持不变。超时说明应能直接显示在现有工具结果文本中。

## Repository Standards

- 继续使用 Python 3.11+、现有 `microcode/` 包结构和 `tests/` 下的 pytest 约定。
- 继续通过 `ToolRegistry`、`ToolContext`、`ToolResult` 与现有 agent 图/loop 协作。
- 继续用 pytest 做不联网、不调用真实模型的回归；需要模型的路径继续可用 `--mock` 或现有 mock adapter。
- 文档与现有 `docs/specs/`、`README.md` 一样，以可核对的行为描述为准。
- 不在本次引入新的第三方依赖。

## Technical Considerations

- 仓库里模型适配层已经用 `Protocol` 描述 `ModelAdapter`。Tool 契约可以采用同样的接口描述方式，也可以采用能在注册时做运行检查的抽象基类。无论采用哪一种，注册进入 registry 的对象都必须满足同一契约。
- 当前执行路径有两条：默认图路径直接调用 `ToolNode`，loop 路径调用 `registry.execute()`。统一超时和错误处理必须覆盖这两条路径，以及测试里直接调用 `registry.execute()` 的路径。
- LangGraph `ToolNode` 本身不提供按次调用超时。超时需要加在单次工具调用上，这样一次回复里的多个只读调用仍可各自计时。
- 当前工具执行是同步的。同步阻塞调用不一定能被立刻取消。规格要求的是：到达时限后，调用方收到超时失败结果，本轮可以继续。
- 现有内部超时继续留在各工具内部，执行层兜底只负责“内部超时没有生效或工具没有内部超时”的情况。
- 审批和提问等待已经通过 `ToolContext` 回调完成。执行层计时必须能把这些等待排除在外。
- 为保持模型侧兼容，重构后交给模型的工具名和参数 schema 应与现在一致。
- 最新实践支持把工具超时和可恢复失败交回模型，而不是让整轮代理崩溃。本规格采用这一做法。自动重试不在本次范围。

## Security Considerations

- 继续拒绝写出工作区之外的路径，继续拒绝写入 `.env`。
- 继续在写文件和跑命令前走现有审批；超时机制不得跳过审批。
- 超时或异常说明不得包含 API 密钥、环境变量值或其他秘密。
- 证明材料使用本地 pytest 和临时目录，不提交真实密钥、会话数据库或评测运行产物。

## Success Metrics

1. **契约覆盖**：全部内置工具、测试替身和 MCP 包装工具都能通过同一 Tool 契约注册进 registry。
2. **超时生效**：无内部超时的普通工具在默认 30 秒后失败；`task` / `explore` 在 120 秒执行时间后失败；已有内部超时的工具仍能跑满其现有上限。
3. **错误收口**：未捕获异常和执行层超时都变成该次工具的失败结果，默认回合继续。
4. **回归稳定**：现有工具相关测试保持通过，工具名、参数和既有失败文案不变。

## Open Questions

1. 已有内部超时工具的执行层兜底，规格只要求“严格大于该工具当前允许的最大内部超时”。具体宽限秒数以实现时选定的固定值为准，但必须保证合法的最长内部调用不会被执行层提前切断。
2. 执行层超时文案的具体句子以实现时选定的稳定英文或中文句式为准，但必须包含工具名和超时秒数，并且同一工具多次超时得到同一句式。
