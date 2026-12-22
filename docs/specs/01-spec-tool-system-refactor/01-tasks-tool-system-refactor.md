# 01-tasks-tool-system-refactor.md

对应规格：`docs/specs/01-spec-tool-system-refactor/01-spec-tool-system-refactor.md`

实现时采用以下已记录假设：

- 已有内部超时工具的执行层兜底宽限固定为 5 秒，即兜底时限 = 该工具当前允许的最大内部超时 + 5 秒。
- 执行层超时文案固定为：`{tool_name} timed out after {seconds} seconds.`

超时测试可以把生产时限临时改短，但必须另有断言锁住生产默认值：普通工具 30 秒，`task` / `explore` 120 秒，兜底宽限 5 秒。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/tools/registry.py` | 定义 Tool 契约、`ToolResult`、`ToolContext`、registry 注册/查找/执行，以及统一超时和错误收口。 |
| `microcode/tools/__init__.py` | 集中创建默认、子代理和 explore 工具 registry。 |
| `microcode/tools/bridge.py` | 把 registry 中的工具交给模型和 LangChain 绑定。 |
| `microcode/tools/list_files.py` | 内置工具，需实现 Tool 契约。 |
| `microcode/tools/file_tree.py` | 内置工具，需实现 Tool 契约。 |
| `microcode/tools/read_file.py` | 内置工具，需实现 Tool 契约。 |
| `microcode/tools/grep_files.py` | 内置工具，需实现 Tool 契约。 |
| `microcode/tools/code_nav.py` | `find_symbols` / `find_references`，需实现 Tool 契约。 |
| `microcode/tools/code_review.py` | 内置工具，需实现 Tool 契约。 |
| `microcode/tools/edit_file.py` | 内置工具；保持单段替换。 |
| `microcode/tools/patch_file.py` | 内置工具；保持多段替换。 |
| `microcode/tools/write_file.py` | 内置工具；审批等待不计时。 |
| `microcode/tools/batch_ops.py` | 内置复制/移动/删除工具。 |
| `microcode/tools/git.py` | 内置工具；保留 30 秒内部超时。 |
| `microcode/tools/run_command.py` | 内置工具；保留现有 timeout 参数和内部超时。 |
| `microcode/tools/test_runner.py` | 内置工具；保留现有 timeout 参数和内部超时。 |
| `microcode/tools/await_job.py` | 内置工具；保留现有等待超时。 |
| `microcode/tools/todo_write.py` | 内置工具，需实现 Tool 契约。 |
| `microcode/tools/ask_user.py` | 内置工具；提问等待不计时。 |
| `microcode/tools/web_fetch.py` | 内置工具；保留 20 秒内部超时，审批等待不计时。 |
| `microcode/tools/web_search.py` | 内置工具；保留 15 秒内部超时，审批等待不计时。 |
| `microcode/tools/load_skill.py` | 内置工具，需实现 Tool 契约。 |
| `microcode/tools/explore.py` | 子代理工具；执行超时 120 秒。 |
| `microcode/tools/task.py` | 子代理工具；执行超时 120 秒。 |
| `microcode/workspace/mcp.py` | MCP 包装工具改为实现同一 Tool 契约。 |
| `microcode/app/main.py` | CLI 启动时继续把 MCP 工具加入 registry。 |
| `microcode/server/turns.py` | 网页回合继续只加载内置工具。 |
| `microcode/server/app.py` | 网页继续不自动连接 MCP。 |
| `microcode/agent/graph.py` | 默认图执行路径必须走统一超时和错误收口。 |
| `microcode/agent/loop.py` | loop 执行路径必须走统一超时和错误收口。 |
| `microcode/agent/fixture.py` | 回放夹具中的替身工具改为 Tool 契约。 |
| `scripts/demo_turn_tape.py` | 演示脚本中的替身工具改为 Tool 契约。 |
| `tests/test_tool_contract.py` | 新建：覆盖 Tool 契约、registry 拒绝非法对象、内置工具名单。 |
| `tests/test_tool_timeout.py` | 新建：覆盖默认超时、兜底超时、等人不计时、子代理超时。 |
| `tests/test_tool_errors.py` | 新建：覆盖未捕获异常在 `registry.execute()` 和图路径上的收口。 |
| `tests/test_tools.py` | 现有工具成功/失败文案、`edit_file` / `patch_file`、`run_command` 超时回归。 |
| `tests/test_mcp.py` | MCP 包装与执行回归。 |
| `tests/test_task.py` | 子代理工具集合回归。 |
| `tests/test_explore.py` | explore 工具集合回归。 |
| `tests/test_web_commands.py` | 网页 `/mcp` 仍只列出配置、不自动连接。 |
| `tests/test_web_turns.py` | 网页回合回归。 |
| `tests/test_web_server.py` | 网页服务回归。 |
| `tests/test_permissions.py` | 审批行为回归。 |
| `tests/test_command_guard.py` | 命令防护回归。 |
| `tests/test_shortcuts.py` | 快捷命令回归。 |
| `tests/test_agent_loop.py` | 未知工具名和 loop 路径回归。 |
| `tests/test_lc_graph.py` | 图路径、只读并行、未知工具名回归。 |
| `tests/test_ask_user.py` | 提问工具回归。 |
| `tests/test_lc_tools.py` | LangChain 工具桥接回归。 |
| `tests/test_session.py` | 使用替身工具的会话测试，需改到 Tool 契约。 |
| `tests/test_turn_tape.py` | 使用替身工具的磁带测试，需改到 Tool 契约。 |
| `tests/test_sqlite_checkpoint.py` | 使用替身工具的检查点测试，需改到 Tool 契约。 |
| `tests/test_lc_model.py` | 使用替身工具的模型测试，需改到 Tool 契约。 |
| `tests/test_usage.py` | 使用替身工具的用量测试，需改到 Tool 契约。 |
| `tests/test_repl.py` | 使用替身工具的 REPL 测试，需改到 Tool 契约。 |
| `tests/test_memory.py` | 使用替身工具的记忆测试，需改到 Tool 契约。 |
| `tests/test_compact.py` | 使用替身工具的压缩测试，需改到 Tool 契约。 |
| `pyproject.toml` | 确认不新增第三方依赖。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `pytest`。
- 新增测试放在 `tests/`，与现有 `test_*.py` 命名一致。
- 不引入新的第三方依赖。
- 证明材料只用临时目录和本地 pytest，不写入真实密钥。

## Tasks

### [x] 1.0 建立统一 Tool 契约，并让 registry 只接受该契约

#### 1.0 Proof Artifact(s)

- Test: `pytest tests/test_tool_contract.py` 通过，证明 Tool 契约能提供 `name`、说明、参数 schema，并能在给定输入和 `ToolContext` 后返回 `ToolResult`
- Test: `pytest tests/test_tool_contract.py -k registry` 通过，证明 registry 能按名称注册、查找、列出工具，并拒绝不满足契约的对象
- Test: `pytest tests/test_agent_loop.py tests/test_lc_graph.py tests/test_tool_contract.py -k unknown` 通过，证明未注册工具名仍返回包含 `Unknown tool:` 的结果

#### 1.0 Tasks

- [x] 1.1 在 `microcode/tools/registry.py` 定义统一 Tool 契约。每份工具必须提供稳定的 `name`、给模型看的说明、参数 schema，以及接收输入和 `ToolContext` 后返回 `ToolResult` 的执行入口。
- [x] 1.2 保持 `ToolResult` 只有 `ok` 和 `output` 两个字段，不新增错误类别字段。
- [x] 1.3 修改 `ToolRegistry.add()`：只接受满足 Tool 契约的对象；不满足契约的对象必须被拒绝，且不能进入查找结果。
- [x] 1.4 保持 `ToolRegistry.find()`、`ToolRegistry.list()` 按工具名工作。`registry.execute()` 遇到未注册名称时，继续返回 `ok=false` 且 `output` 为 `Unknown tool: <name>`。
- [x] 1.5 新建 `tests/test_tool_contract.py`，覆盖契约字段、合法注册、拒绝非法对象、未知工具名。
- [x] 1.6 运行 `pytest tests/test_tool_contract.py tests/test_agent_loop.py tests/test_lc_graph.py`，确认本父任务的证明测试通过。

### [ ] 2.0 让内置工具、测试替身和 MCP 工具都实现 Tool 契约并集中注册

#### 2.0 Proof Artifact(s)

- Test: `pytest tests/test_tool_contract.py -k builtin` 通过，证明 `create_default_tool_registry()` 装入的内置工具名与规格名单一致
- Test: `pytest tests/test_mcp.py` 通过，证明 MCP 包装工具仍能连接、注册并执行
- Test: `pytest tests/test_task.py tests/test_explore.py` 通过，证明 `create_subagent_tool_registry()` 与 `create_explore_tool_registry()` 的工具集合保持不变
- CLI: `python -c "from microcode.tools import create_default_tool_registry; print('\n'.join(tool.name for tool in create_default_tool_registry().list()))"` 的输出包含规格列出的全部内置工具名
- Test: `pytest tests/test_web_commands.py -k mcp tests/test_web_turns.py tests/test_web_server.py` 通过，证明网页仍只列出 MCP 配置、不自动连接，且网页回合继续只加载内置工具
- Test: `pytest tests/test_tool_contract.py -k mcp_cli` 通过，证明 CLI 启动路径仍会把已连接的 MCP 工具加入 registry

#### 2.0 Tasks

- [ ] 2.1 把规格列出的全部内置工具改成实现 Tool 契约，并保持现有工具名、参数 schema、成功/失败文案不变。涉及文件见 Relevant Files 中的 `microcode/tools/*.py`。
- [ ] 2.2 更新 `microcode/tools/__init__.py`，让 `create_default_tool_registry()`、`create_subagent_tool_registry()`、`create_explore_tool_registry()` 继续装入与现在相同的工具集合。
- [ ] 2.3 更新 `microcode/tools/bridge.py` 和模型绑定路径，使交给模型的工具名和参数 schema 与现在一致。
- [ ] 2.4 把测试和回放中的替身工具从 `ToolDefinition` 改为 Tool 契约实现。至少更新：`tests/test_session.py`、`tests/test_turn_tape.py`、`tests/test_sqlite_checkpoint.py`、`tests/test_lc_model.py`、`tests/test_usage.py`、`tests/test_repl.py`、`tests/test_memory.py`、`tests/test_compact.py`、`tests/test_agent_loop.py`、`tests/test_lc_graph.py`、`microcode/agent/fixture.py`、`scripts/demo_turn_tape.py`。
- [ ] 2.5 修改 `microcode/workspace/mcp.py`，让 MCP 包装工具实现同一 Tool 契约，名称仍为 `mcp__<server>__<tool>`。
- [ ] 2.6 保持 `microcode/app/main.py` 在 CLI 启动后把 `mcp.tools` 加入该次运行的 registry。
- [ ] 2.7 保持网页路径不自动连接 MCP：`microcode/server/turns.py` 继续只调用 `create_default_tool_registry()`，`microcode/server/app.py` 继续只列出 MCP 配置。
- [ ] 2.8 在 `tests/test_tool_contract.py` 增加 builtin 名单断言，以及 CLI 会把 MCP 工具加入 registry 的断言。
- [ ] 2.9 运行 `pytest tests/test_tool_contract.py tests/test_mcp.py tests/test_task.py tests/test_explore.py tests/test_web_commands.py tests/test_web_turns.py tests/test_web_server.py tests/test_lc_tools.py`，并运行本父任务中的 CLI 列名命令。

### [ ] 3.0 在执行层加上统一超时，并排除等人时间

#### 3.0 Proof Artifact(s)

- Test: `pytest tests/test_tool_timeout.py -k default_timeout` 通过，证明无内部超时的替身工具超过默认执行时限后返回 `ok=false`，且 `output` 等于 `slow_tool timed out after 30 seconds.` 或在测试缩短时限后等于对应的稳定句式，同时另有断言确认生产默认值是 30 秒
- Test: `pytest tests/test_tools.py -k test_run_command_times_out tests/test_command_guard.py` 通过，证明 `run_command` 仍按现有 timeout 参数超时，没有被 30 秒默认值提前切断
- Test: `pytest tests/test_tool_timeout.py -k ask_or_approval` 通过，证明 `ask_user` 或审批等待超过普通工具默认时限后仍可完成
- Test: `pytest tests/test_tool_timeout.py -k subagent` 通过，证明 `task` / `explore` 的执行时间超过其默认时限时返回失败结果，并另有断言确认生产默认值是 120 秒
- Test: `pytest tests/test_tool_timeout.py -k fallback` 通过，证明已有内部超时的工具其执行层兜底时限等于该工具当前允许的最大内部超时 + 5 秒
- Test: `pytest tests/test_tool_timeout.py -k nested_cap` 通过，证明子代理内部工具即使仍在自己的时限内，父级 `task` 执行时间到达 120 秒默认上限时仍失败

#### 3.0 Tasks

- [ ] 3.1 在工具执行层为每次调用施加超时，覆盖 `registry.execute()`、默认图路径和 loop 路径。一次回复中的多个只读调用各自计时。
- [ ] 3.2 对当前没有内部超时的普通工具使用 30 秒默认执行超时。名单与规格一致：`list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`、`code_review`、`edit_file`、`patch_file`、`write_file`、`batch_copy`、`batch_move`、`batch_delete`、`todo_write`、`load_skill`。
- [ ] 3.3 保留已有内部超时和对外 timeout 参数：`run_command` 默认 30 秒上限 120 秒，`test_runner` 默认 60 秒上限 180 秒，`await_job` 默认 120 秒上限 120 秒，`git` 30 秒，`web_fetch` 20 秒，`web_search` 15 秒，MCP 调用 60 秒。
- [ ] 3.4 为上述已有内部超时的工具增加执行层兜底超时，固定为该工具当前允许的最大内部超时 + 5 秒。内部超时和兜底超时中更早到达的那个生效。
- [ ] 3.5 `ask_user` 的等待时间不计入执行超时。
- [ ] 3.6 写文件、跑命令、联网、测试和 git 写操作中的审批等待不计入执行超时。计时只覆盖实际执行时间。超时机制不得跳过审批。
- [ ] 3.7 `task` 和 `explore` 使用 120 秒执行超时，只计算实际执行时间；子代理内部审批等待不计入。内部工具仍受各自超时约束。父调用执行时间满 120 秒时，该次 `task` 或 `explore` 失败并交回父代理。
- [ ] 3.8 执行层超时失败时返回 `ok=false`，`output` 使用稳定句式 `{tool_name} timed out after {seconds} seconds.`。超时说明不得包含密钥或环境变量值。
- [ ] 3.9 新建 `tests/test_tool_timeout.py`。测试可以把时限临时改短以避免真的等待 30/120 秒，但必须断言生产默认值和 5 秒宽限。
- [ ] 3.10 运行 `pytest tests/test_tool_timeout.py tests/test_tools.py tests/test_command_guard.py tests/test_ask_user.py tests/test_jobs.py tests/test_git.py tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py`。

### [ ] 4.0 统一错误收口，并保持现有对外行为

#### 4.0 Proof Artifact(s)

- Test: `pytest tests/test_tool_errors.py` 通过，证明未捕获异常经 `registry.execute()` 和图执行路径后都得到 `ok=false`，且回合可以继续
- Test: `pytest tests/test_tool_errors.py -k interrupt` 通过，证明用户中断仍按现有方式结束本轮，不会被改写成普通工具错误
- Test: `pytest tests/test_tools.py tests/test_permissions.py tests/test_command_guard.py tests/test_shortcuts.py tests/test_lc_graph.py` 通过，证明现有工具名、参数、成功/失败文案、审批、快捷命令和只读并行保持不变
- Test: `pytest tests/test_tools.py -k "edit_file or patch_file"` 通过，证明 `edit_file` 仍是单段替换，`patch_file` 仍承担多段替换
- CLI: `python -c "from microcode.tools import create_default_tool_registry; from microcode.tools.registry import ToolContext; r = create_default_tool_registry().execute('read_file', {'path': 'missing-no-such.txt'}, ToolContext(cwd='.')); print(r.ok); print(r.output)"` 输出第一行为 `False`，第二行仍包含原来的文件不存在失败文案
- Test: `pytest` 全量通过，且 `pyproject.toml` 的 dependencies / optional-dependencies 与重构前一致

#### 4.0 Tasks

- [ ] 4.1 工具参数校验失败时，继续把失败交回为该次工具的错误结果，本轮继续。
- [ ] 4.2 工具返回 `ok=false` 时，继续把该 `output` 作为错误结果交回模型和用户，不改写既有失败文案。
- [ ] 4.3 工具执行中出现未捕获异常时，`registry.execute()` 和默认图执行路径都将该次调用收成 `ok=false` 的失败结果，本轮继续。
- [ ] 4.4 工具执行层超时时，按 3.0 返回失败结果，本轮继续。
- [ ] 4.5 用户按下中断时，继续按现有方式结束本轮，不把 `KeyboardInterrupt` 改写成普通工具错误。
- [ ] 4.6 保持现有审批流程、工作区路径限制、拒绝写入 `.env`、只读工具并行和写操作串行。
- [ ] 4.7 保持 `edit_file` 只做单段替换，`patch_file` 继续承担同一文件的多段替换。
- [ ] 4.8 现有针对工具成功/失败文案的测试不改断言语义。只为新增超时、契约和未捕获异常补充新测试。
- [ ] 4.9 新建 `tests/test_tool_errors.py`，覆盖 `registry.execute()` 与图执行路径上的未捕获异常，以及中断不被改写。
- [ ] 4.10 运行 `pytest tests/test_tool_errors.py tests/test_tools.py tests/test_permissions.py tests/test_command_guard.py tests/test_shortcuts.py tests/test_lc_graph.py`，运行本父任务中的 CLI 失败文案命令，最后运行全量 `pytest`。

## Requirement Traceability

| Spec requirement | Task | Planned test artifact |
| --- | --- | --- |
| Tool 契约提供 name、说明、schema，并返回 ToolResult | 1.1, 1.5 | `pytest tests/test_tool_contract.py` |
| 全部内置工具实现 Tool 契约 | 2.1, 2.8 | `pytest tests/test_tool_contract.py -k builtin` |
| 测试替身和 MCP 工具实现同一契约 | 2.4, 2.5 | `pytest tests/test_mcp.py tests/test_tool_contract.py` |
| registry 只接受契约对象，并按名注册/查找/列出 | 1.3, 1.4 | `pytest tests/test_tool_contract.py -k registry` |
| 三个 registry 工厂的工具集合不变 | 2.2 | `pytest tests/test_task.py tests/test_explore.py tests/test_tool_contract.py -k builtin` |
| CLI 启动后把 MCP 工具加入 registry | 2.6, 2.8 | `pytest tests/test_tool_contract.py -k mcp_cli` |
| 网页只加载内置工具且不自动连接 MCP | 2.7 | `pytest tests/test_web_commands.py -k mcp tests/test_web_turns.py tests/test_web_server.py` |
| 未注册工具名返回 `Unknown tool: <name>` | 1.4, 1.5 | `pytest tests/test_agent_loop.py tests/test_lc_graph.py tests/test_tool_contract.py -k unknown` |
| 执行层为每次工具调用施加超时 | 3.1 | `pytest tests/test_tool_timeout.py` |
| 无内部超时的普通工具默认 30 秒 | 3.2, 3.9 | `pytest tests/test_tool_timeout.py -k default_timeout` |
| 已有内部超时的工具保留原时限和参数 | 3.3 | `pytest tests/test_tools.py -k test_run_command_times_out tests/test_jobs.py tests/test_git.py tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py` |
| 内部超时工具增加更宽兜底，较早者生效 | 3.4 | `pytest tests/test_tool_timeout.py -k fallback` |
| `ask_user` 等待不计入超时 | 3.5 | `pytest tests/test_tool_timeout.py -k ask_or_approval` |
| 审批等待不计入超时 | 3.6 | `pytest tests/test_tool_timeout.py -k ask_or_approval` |
| `task` / `explore` 使用 120 秒执行超时 | 3.7 | `pytest tests/test_tool_timeout.py -k subagent` |
| 子代理内部长测试仍可能先撞上 120 秒上限 | 3.7 | `pytest tests/test_tool_timeout.py -k nested_cap` |
| 超时结果含工具名和秒数的稳定文案 | 3.8 | `pytest tests/test_tool_timeout.py -k default_timeout` |
| 用户能在工具结果中看到超时 | 3.8 | `pytest tests/test_tool_timeout.py -k default_timeout` |
| `ToolResult` 仍只有 ok 和 output | 1.2 | `pytest tests/test_tool_contract.py` |
| 校验失败交回工具错误，本轮继续 | 4.1 | `pytest tests/test_tools.py tests/test_tool_errors.py` |
| `ok=false` 的 output 交回模型和用户 | 4.2 | `pytest tests/test_tools.py` |
| 未捕获异常在 execute 和图路径收口 | 4.3, 4.9 | `pytest tests/test_tool_errors.py` |
| 执行层超时交回失败结果，本轮继续 | 4.4 | `pytest tests/test_tool_timeout.py tests/test_tool_errors.py` |
| 用户中断仍结束本轮 | 4.5 | `pytest tests/test_tool_errors.py -k interrupt tests/test_agent_loop.py tests/test_lc_graph.py` |
| 名称、参数、文案、审批、路径限制、只读并行保持不变 | 4.6, 4.8 | `pytest tests/test_tools.py tests/test_permissions.py tests/test_command_guard.py tests/test_shortcuts.py tests/test_lc_graph.py` |
| `edit_file` 单段、`patch_file` 多段 | 4.7 | `pytest tests/test_tools.py -k "edit_file or patch_file"` |
| 现有文案测试不改断言语义 | 4.8, 4.10 | `pytest tests/test_tools.py tests/test_permissions.py tests/test_command_guard.py tests/test_shortcuts.py` |
