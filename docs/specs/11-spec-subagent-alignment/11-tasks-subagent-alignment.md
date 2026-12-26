# 11-tasks-subagent-alignment.md

对应规格：`docs/specs/11-spec-subagent-alignment/11-spec-subagent-alignment.md`

实现时采用以下已记录假设：

- 切后台入口固定为：TUI 使用 `Ctrl+B`，不复用取消键 `Ctrl+C`；CLI 交互会话使用 `/bg`；网页使用与 Cancel 分开的切后台按钮。`--once` 不提供切后台。`/bg` 只把当前前台子 Agent 切到后台，结束本轮等待。它不替代 `TaskList` / `TaskGet`，也不改 `/jobs`。规格里“不新增用户侧后台任务斜杠命令”指的是不把 Task 管理做成斜杠命令。
- 跳过坏定义、拒绝 `worktree` / `team_name`、发现 `Agent` 的措辞由实现选择，只要用户能看出原因和下一步。
- `<task-notification>` 必须使用该标签名，并包含结果、耗时和 token 统计。字段顺序由实现选择。超过 5000 字符截断。
- `<fork_boilerplate>` 必须使用该标签名，并包含规格写明的硬规则。
- 内置定义放在 `microcode/agents/builtins/`，并写入 `pyproject.toml` 的 package data，保证安装后仍能加载。`general-purpose` 视为 `general`。
- 自定义额外禁止层至少排除会改主会话计划状态或停止后台任务的工具；当前仓库没有对应工具时，这一层可以为空，但过滤顺序仍保留。
- `READ_ONLY_TOOLS` 从 `task.py` 挪到不依赖已取消工具名的位置。plan-only 对 `Agent` 的放行按规格：只允许只读 Explore / Plan。Explore 的 `git` 和只读 `run_command` 继续走审批；plan-only 下仍拦住这些命令。
- 用户级目录：设置了 `MICROCODE_HOME` 时用 `$MICROCODE_HOME/agents/`，否则用 `~/.microcode/agents/`。
- 测试不联网、不调用真实模型。定义式、Fork 和后台任务用 `--mock` 或脚本模型证明。CLI `--mock --once` 证明由 mock 对测试提示先发出 `ToolSearch`，再发出 `Agent`，不恢复 `/task` 或 `/explore`。
- 网页保持三栏布局。切后台按钮加在现有回合控件旁。
- 权限、取消、MCP 审批和规格 07 压缩保持现有语义。子 Agent 120 秒后改为转后台，命令、HTTP、MCP 的现有超时数字不变。
- 规格 06 中“没有 MCP 就不注册 `ToolSearch`”由本规格取代。现有 `test_no_mcp_means_no_tool_search` 改为断言没有 MCP 时仍注册 `ToolSearch`。MCP 工具自身的延迟加载、评分搜索和审批保持不变。

父任务按依赖排列：先做模块、加载和 `Agent` 入口，再做定义式执行与过滤，然后做 Fork 和嵌套限制，最后做后台任务、内置类型、plan-only 和三端接入。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；子 Agent 目前写成 `explore` / `plan` / `general` | 与规格 11 冲突。任务 4.8 更新 README，实现以规格 11 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；已依赖 PyYAML；当前没有 package data | 内置 Markdown 需要 package data。任务 1.1 补上，实现以规格 11 为准 |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏布局；子代理行带 `via` | 尚未写不能再开 `Agent`。任务 4.8 补上，实现以规格 11 为准 |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json` 和 `docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/agents/` | 新建：解析、加载、过滤、Fork、任务管理、通知、追踪和执行。 |
| `microcode/agents/builtins/` | 新建：内置 `explore` / `plan` / `general` / `verification` Markdown。 |
| `microcode/tools/agent_tool.py` | 新建：`Agent` 工具、参数校验和延迟 schema。 |
| `microcode/tools/task_tools.py` | 新建：`TaskList` / `TaskGet` / `TaskCreate` / `TaskUpdate`。 |
| `microcode/tools/__init__.py` | 注册 `Agent` 和 Task 工具，取消 `task` / `explore`，改子注册表。 |
| `microcode/tools/task.py` | 旧入口。`READ_ONLY_TOOLS` 迁出后不再作为主工具。 |
| `microcode/tools/explore.py` | 取消兼容工具。 |
| `microcode/tools/tool_search.py` | 同时搜索 MCP 工具和 `Agent`。 |
| `microcode/tools/registry.py` | `Agent` 超时改为转后台；共用执行入口。 |
| `microcode/workspace/mcp.py` | 始终注册 `ToolSearch`。MCP 自身延迟加载和审批保持。 |
| `microcode/workspace/mcp_catalog.py` | 未发现 MCP 工具继续隐藏；发现集合复用现有实现。 |
| `microcode/workspace/edit.py` | 禁止改写项目 `.microcode/agents/`。 |
| `microcode/agent/prompt.py` | 系统提示词改为发现并调用 `Agent`，未发现名单同时列出 `Agent` 和 MCP 工具。 |
| `microcode/agent/graph.py` | 图路径接入 `Agent`、通知注入和 plan-only 放行。 |
| `microcode/agent/loop.py` | loop 路径接入同一套 `Agent` 和后台通知。 |
| `microcode/hooks/invoke.py` | plan-only / read 判断改用不依赖 `task.py` 的只读集合，并放行允许的 `Agent`。 |
| `microcode/hooks/executors.py` | Hook `agent` 改接新底座，禁止再开 `Agent`。 |
| `microcode/skills/executor.py` | Skill `fork` 改走同一套底座，保留三种 `context`。 |
| `microcode/app/main.py` | 系统提示词、`--once` 等待后台通知。 |
| `microcode/app/repl.py` | `/bg` 切后台；取消仍停止前台子 Agent。 |
| `microcode/tui/keys.py` | TUI `Ctrl+B` 切后台，取消仍是 `Ctrl+C`。 |
| `microcode/tui/app.py` | TUI 回合接入切后台和定义式 `Agent`。 |
| `microcode/server/turns.py` | 网页回合接入 `Agent` 和通知。 |
| `microcode/server/app.py` | 网页切后台接口。 |
| `web/src/App.jsx` | 网页切后台按钮，保持三栏布局。 |
| `microcode/model/mock.py` | 取消 `/task` 和 `/explore`。CLI 证明由 mock 发出 `ToolSearch` 和 `Agent`。 |
| `microcode/model/config.py` | 读取 `MICROCODE_MODEL_HAIKU` 等别名。 |
| `pyproject.toml` | 声明 `microcode/agents/builtins/*.md` 为 package data。 |
| `.gitignore` | 放行 `.microcode/agents/`。 |
| `README.md` | 说明 `Agent`、定义目录、Fork、后台任务和 Verification。 |
| `docs/design.md` | 补上不能再开 `Agent`，以及 plan-only 只放行只读预定义类型。 |
| `tests/test_agents.py` | 新建：加载、`Agent` 入口、定义式、Fork、后台和内置类型。 |
| `tests/test_task.py` | 旧 `task` 用例改为 `Agent`。 |
| `tests/test_explore.py` | 旧 `explore` 用例改为 `Agent` + `explore`。 |
| `tests/test_plan_only.py` | plan-only 只放行只读 Explore / Plan，并继续拦住命令。 |
| `tests/test_command_skills.py` | Skill `fork` 不能再开 `Agent`，其余规格 09 行为保持。 |
| `tests/test_hooks.py` | Hook `agent` 不能再开 `Agent`。 |
| `tests/test_mcp_alignment.py` | 没有 MCP 时仍注册 `ToolSearch`；MCP 搜索和审批回归。 |
| `tests/test_tool_timeout.py` | 子 Agent 120 秒改为转后台。命令、HTTP、MCP 超时保持。 |
| `tests/test_web_commands.py` | 网页定义式 `Agent` 与 CLI 同类。 |
| `tests/test_tui.py` | TUI 定义式 `Agent` 与 CLI 同类摘要。 |
| `tests/test_permission_alignment.py` | 项目 Agent 目录禁写。 |
| `tests/test_tool_contract.py` | 内置工具名改为 `Agent` 和 Task 工具。 |
| `tests/test_turn_tape.py` | 子 Agent tape 标记继续使用 `via=subagent`。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 证明材料只用临时目录、`--mock`、脚本模型和本地 pytest。
- 现有权限、取消、MCP 审批和规格 07 压缩测试应继续通过。规格 03 里子 Agent 120 秒失败的用例改为转后台。
- 现有测试若仍调用 `task` / `explore` 或 mock `/task` `/explore`，实现时一并改成 `Agent`。

## Tasks

### [x] 1.0 建立子 Agent 模块、定义加载和 `Agent` 入口

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_agents.py tests/test_mcp_alignment.py tests/test_permission_alignment.py -q` 通过。项目级同名定义覆盖用户级和内置级。设置 `MICROCODE_HOME` 时用户目录走 `$MICROCODE_HOME/agents/`。目录不存在视为该层没有定义。
- Test: 缺少 frontmatter 或缺少 `name` / `description` 的文件被跳过。一个坏定义不影响其他定义。非法 `permissionMode`、非正 `maxTurns` 或非法 `isolation` 被跳过。`dontAsk` 按 `bypassPermissions` 加载。未写 `maxTurns` 时默认 200。`@include` 能展开，且不能读出定义根目录以外的文件。修改定义后再次获取得到新内容；随后把文件改坏，仍返回上一次成功版本。
- Test: 工具表含 `Agent`，不含 `task` / `explore`。`general-purpose` 可按 `general` 调用。缺少 `prompt` 或 `description` 时校验失败。传入 `worktree` 或 `team_name` 时失败。
- Test: 初始工具列表不含 `Agent`，但含 `ToolSearch`。没有 MCP 时，`ToolSearch select:Agent` 仍能发现 `Agent`。发现后的下一轮出现完整 schema。未发现时直接调用 `Agent` 失败。系统提示词列出尚未发现的 `Agent`。
- Test: 内置写文件工具不能改写项目 `.microcode/agents/`。

#### 1.0 Tasks

- [x] 1.1 新建 `microcode/agents/`，拆出解析、加载、过滤、Fork、任务管理和执行。`AgentDef` 含规格列出的全部字段。frontmatter 的 `name`、`description` 映射为 `agent_type`、`when_to_use`。把内置 Markdown 写入 package data。
- [x] 1.2 扫描项目级、用户级和包内置定义。同名时项目级优先，其次用户级，最后内置级。目录不存在视为该层没有定义。本次不做插件级。加载只读取约定根目录。
- [x] 1.3 校验 frontmatter、`permissionMode`、`maxTurns`、`isolation` 和 `model`。`dontAsk` 按 `bypassPermissions` 处理。未写 `maxTurns` 时默认 200。`inherit` 做大小写归一。坏定义跳过并提示。正文展开 `@include`，且 include 路径不得逃出对应根目录。
- [x] 1.4 按类型获取时从磁盘重读。失败回退上一次成功版本。内置定义继续使用包内文件。
- [x] 1.5 `.gitignore` 放行 `.microcode/agents/`。内置写文件工具不能改写该目录。
- [x] 1.6 注册延迟加载的 `Agent`，取消 `task` / `explore`。参数、动态 `subagent_type`、`general-purpose` 映射、拒绝 `worktree` / `team_name` 按规格实现。未发现时直接调用失败。
- [x] 1.7 始终注册 `ToolSearch`，同时搜索 MCP 工具和 `Agent`。更新系统提示词中的未发现名单，同时列出尚未发现的 `Agent` 和 MCP 工具。MCP 工具自身的延迟加载、评分搜索和审批保持不变。改写 `tests/test_mcp_alignment.py` 中“没有 MCP 就不注册 `ToolSearch`”的断言。
- [x] 1.8 取消 mock `/task` 和 `/explore`。编写并运行任务 1.0 的证明。

### [x] 2.0 实现定义式执行、过滤、模型和权限

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_agents.py tests/test_hooks.py tests/test_turn_tape.py -q` 通过。`subagent_type=explore` 从空白对话开始，看不到父对话旧消息。父对话只增加最终摘要。
- Test: Explore 看不到写文件工具，但能看到只读搜索工具。Explore 调用非只读 `run_command` 失败。Explore 的 `git status` 仍走现有审批。
- Test: 子 Agent 工具表不含 `Agent`、`ask_user` 和 `Task*`。MCP 工具仍可出现在子 Agent 工具表中。
- Test: 调用参数 `model` 优先于定义。未配置 `MICROCODE_MODEL_HAIKU` 时，内置 Explore 使用父循环当前模型。配置了 `MICROCODE_MODEL_HAIKU` 且客户端建得出来时，内置 Explore 使用该别名模型。
- Test: 父会话已批准的写文件，不会让子 Agent 自动跳过审批。`bypassPermissions` 不能绕过 deny、`read`、plan-only 和路径禁写。
- Test: 子 Agent 写文件仍会触发项目 Hook。子 Agent 内部工具继续走共用 `invoke_tool`。tape 继续标记 `via=subagent`。

#### 2.0 Tasks

- [x] 2.1 指定 `subagent_type` 时走定义式：空白对话、定义系统提示和任务。父对话只收回摘要。中间工具过程不写入主对话。子 Agent 内部固定走图路径，并使用独立的压缩替换、恢复和熔断状态。定义式默认前台同步执行。
- [x] 2.2 实现模型三级选择，以及 `haiku` / `sonnet` / `opus` 环境变量映射和回退。其他模型名按现有方式切换。Hook 引擎、模型客户端和工作区文件系统继续共享。
- [x] 2.3 每个子 Agent 使用独立权限追踪。父会话已批准记录不自动带入。审批回调继续传到当前界面。token 单独记账，全局账单仍归同一会话。本次不新建按 Agent 划分的文件缓存。
- [x] 2.4 实现五层过滤：MCP 直通、全局禁止、自定义额外禁止、后台白名单、定义级黑白名单。子 Agent 不能调用 `Agent`、`ask_user` 和 `Task*`。
- [x] 2.5 内置 Explore 使用黑名单，并只允许只读 `git` 和 `is_safe_command()` 的 `run_command`。Explore 不能 `git add` / `git commit`。Plan 排除写文件工具和 `Agent`。`general` 只受全局禁止约束。
- [x] 2.6 实现 `permission_mode`：`default`、`acceptEdits`、`bypassPermissions`。`acceptEdits` 只自动批准 `write_file`、`edit_file`、`patch_file`。不能绕过 deny、`read`、plan-only 和路径禁写。
- [x] 2.7 子 Agent 工具事件继续加类型前缀，tape 标记 `via=subagent`，并能区分主 Agent 和各层子 Agent。
- [x] 2.8 把 `READ_ONLY_TOOLS` 迁出 `task.py`。编写并运行任务 2.0 的证明。

### [x] 3.0 实现 Fork、Skill `fork` 和嵌套限制

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_agents.py tests/test_command_skills.py tests/test_hooks.py -q` 通过。不传 `subagent_type` 时走 Fork，子对话能看到父对话内容，并且不能再次调用 `Agent`。
- Test: Fork 立即返回后台任务标识，不在前台同步等到结束。未完成的工具调用有占位结果。子对话含 `<fork_boilerplate>`。压缩后仍能靠该标签拦住再次 Fork。
- Test: Skill `fork` 在 `context: none` 时仍看不到主对话旧消息；上限仍是 20 步；主对话最终出现用户原文和子 Agent 的助手回复。
- Test: Hook `agent` 启动的子 Agent 不能调用 `Agent`，上限仍是 15 步。结果进入通知队列，不自动插入主对话。

#### 3.0 Tasks

- [x] 3.1 `subagent_type` 留空时走 Fork，不再默认 `general`。
- [x] 3.2 深拷贝父对话，补未完成工具调用的占位结果，并注入 `<fork_boilerplate>`。boilerplate 至少要求：不能再 Fork、不提问、直接使用工具、限定任务范围、最终报告以 `Scope:` 开头。
- [x] 3.3 Fork 子 Agent 不能再 Fork，也不能再开定义式 `Agent`。压缩后仍扫描 `<fork_boilerplate>`。
- [x] 3.4 Fork 一律后台运行，使用 `bypassPermissions`，但仍受 deny、`read`、plan-only 和路径禁写约束。完成后用 `<task-notification>` 回传。
- [x] 3.5 Skill `fork` 改走同一套底座，保留规格 09 的参数替换、三种 `context`、上限 20 步、前台同步和结果回写。Skill `fork` 不改成一律后台。
- [x] 3.6 Hook `agent` 改接新底座，上限 15 步，使用当前主循环模型，审批向下传，plan-only 下只读，结果仍进通知队列。
- [x] 3.7 系统提示词改为先发现并调用 `Agent`，不再提示 `task` / `explore`。
- [x] 3.8 编写并运行任务 3.0 的证明。

### [x] 4.0 接上后台任务、内置类型、plan-only 和三端

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_agents.py tests/test_plan_only.py tests/test_tool_timeout.py tests/test_web_commands.py tests/test_tui.py tests/test_command_skills.py tests/test_hooks.py tests/test_tool_contract.py -q` 通过。
- Test: `run_in_background` 立即返回。定义级 `background: true` 也立即返回。前台超过 120 秒后任务仍在跑，状态变为后台，而不是失败。移交的是已经在跑的子 Agent。
- Test: 取消当前回会停止前台子 Agent。切后台后子 Agent 继续跑，主循环不再等待它结束。TUI `Ctrl+B`、CLI `/bg` 和网页切后台按钮都能操作。
- Test: 后台任务完成后，下一轮模型请求前能看到 `<task-notification>`。交互会话若已在等用户，下一轮开始前注入。通知含结果、耗时和 token，超过 5000 字符截断。`--once` 会等到该通知写入后再退出。
- Test: 后台子 Agent 不能调用 `Agent`。`TaskList` / `TaskGet` 能看到该任务。`TaskCreate` / `TaskUpdate` 已注册。`/jobs` 仍只显示后台 shell。
- Test: 默认不加载 `verification`。打开 `MICROCODE_ENABLE_VERIFICATION_AGENT` 后可以按 `subagent_type=verification` 调用。Verification 默认后台，最后输出 `VERDICT: PASS`、`VERDICT: FAIL` 或 `VERDICT: PARTIAL`。
- Test: 内置 Explore 上限 30 步、模型 `haiku`。内置 Plan 上限 15 步，结尾列出 3 到 5 个关键路径。`general` 使用 `inherit`。
- Test: plan-only 下可以启动 `explore` / `plan`，不能启动 Fork、`general` 或 `verification`。plan-only 下 Explore / Plan 仍不能跑命令。Skill `fork` 继续只读。主会话 `/plan` 与 Plan 子 Agent 继续分开。
- Test: 图路径和 loop 路径对同一条定义式 `Agent` 调用都只把摘要交回父对话。子 Agent 内部仍走图路径。
- Test: TUI 和网页执行同一条定义式 `Agent` 调用时，会话摘要与 CLI 同类。
- Test: `.\.venv\Scripts\python.exe -m pytest -q` 全部通过。
- CLI: 在临时工作区运行 `.\.venv\Scripts\python.exe -m microcode --cwd <tmp> --mock --once "<提示>"`。提示会让 mock 先 `ToolSearch select:Agent`，再调用 `Agent` 且 `subagent_type=explore`。输出含摘要。工具列表和 mock 入口都不再出现 `task` / `explore`。证明中不出现真实密钥。

#### 4.0 Tasks

- [x] 4.1 实现 `run_in_background`、定义级 `background: true`、120 秒自动转后台，以及前台运行中的移交。移交已经在跑的子 Agent，不杀掉后重开。
- [x] 4.2 取消仍停止前台子 Agent。接上 TUI `Ctrl+B`、CLI `/bg` 和网页切后台按钮。网页保持三栏布局。
- [x] 4.3 注册 `TaskList`、`TaskGet`、`TaskCreate`、`TaskUpdate`。后台子 Agent 只使用规格中的基础工具白名单。`/jobs` 继续只管子 Agent 以外的后台 shell。
- [x] 4.4 后台完成后，不打断正在执行的工具。下一次模型请求前注入 `<task-notification>`。交互会话在下一轮开始前注入。`--once` 等到本轮后台任务结束并写入通知后再退出。
- [x] 4.5 内置三类改成包内 Markdown：Explore 上限 30 步、模型 `haiku`；Plan 上限 15 步，结尾列出 3 到 5 个关键路径；`general` 使用 `inherit`。按开关加载 `verification`，默认关闭。Verification 默认后台，禁止改项目文件。
- [x] 4.6 plan-only 下只允许只读 Explore / Plan。拦截 Fork、`general`、Verification 和可写后台任务。plan-only 下 Explore / Plan 仍不能跑命令。Skill `fork` 继续只读。Plan 子 Agent 不替换主会话 `/plan`。
- [x] 4.7 图路径、loop 路径、CLI、TUI、网页都接入 `Agent`、定义加载和后台通知。子 Agent 内部继续固定走图路径。
- [x] 4.8 更新 `README.md` 和 `docs/design.md`。改写仍引用 `task` / `explore` 的测试，包括 `tests/test_tool_contract.py`、`tests/test_turn_tape.py` 和 `tests/test_hooks.py`。
- [x] 4.9 运行任务 4.0 的证明、CLI 证明和全量 pytest。确认权限、取消、MCP 审批和压缩回归仍通过。

## 需求到测试对照

| 规格要求 | 任务 | 计划证明 |
| --- | --- | --- |
| 新建 `microcode/agents/` 和完整 `AgentDef` | 1.1 | `tests/test_agents.py` |
| 三级目录、项目级覆盖、`MICROCODE_HOME`、缺目录视为空 | 1.2 | `tests/test_agents.py` |
| frontmatter 校验、坏定义跳过、`dontAsk`、`maxTurns` 默认 200、`@include` | 1.3 | `tests/test_agents.py` |
| 热重载和失败回退 | 1.4 | `tests/test_agents.py` |
| gitignore 放行和禁写 Agent 目录 | 1.5 | `tests/test_agents.py`、`tests/test_permission_alignment.py` |
| 只注册 `Agent`，取消 `task` / `explore` | 1.6、1.8 | `tests/test_agents.py`、`tests/test_tool_contract.py` |
| 必填参数、动态类型、`general-purpose`、拒绝 worktree / team_name | 1.6 | `tests/test_agents.py` |
| `Agent` 延迟加载，始终注册 `ToolSearch`，未发现直接调用失败 | 1.7 | `tests/test_agents.py`、`tests/test_mcp_alignment.py` |
| MCP 延迟加载、评分搜索和审批保持 | 1.7 | `tests/test_mcp_alignment.py` |
| 定义式空白对话，父对话只收回摘要 | 2.1 | `tests/test_agents.py` |
| 子 Agent 固定图路径和独立压缩状态 | 2.1、4.7 | `tests/test_agents.py` |
| 模型三级选择和 haiku 回退 / 别名 | 2.2 | `tests/test_agents.py` |
| 独立权限追踪和 token 分账 | 2.3 | `tests/test_agents.py` |
| 五层过滤、MCP 直通、禁止套娃 | 2.4 | `tests/test_agents.py` |
| Explore 黑名单和只读命令，审批仍在 | 2.5 | `tests/test_agents.py` |
| `permission_mode` 不绕过 deny / read / plan-only | 2.6 | `tests/test_agents.py` |
| 事件前缀、tape `via=subagent`、父子追踪 | 2.7 | `tests/test_agents.py`、`tests/test_turn_tape.py` |
| 子 Agent 写文件仍触发 Hook，并走 `invoke_tool` | 2.3、2.7 | `tests/test_hooks.py` |
| 留空走 Fork，继承父对话，禁止再 Fork | 3.1、3.2、3.3 | `tests/test_agents.py` |
| Fork 一律后台，`bypassPermissions` 受上限约束 | 3.4 | `tests/test_agents.py` |
| Skill `fork` 复用底座并保留规格 09 | 3.5 | `tests/test_command_skills.py` |
| Hook `agent` 上限 15 且不能开 `Agent` | 3.6 | `tests/test_hooks.py` |
| 系统提示词改引导 `Agent` | 3.7 | `tests/test_agents.py` |
| `run_in_background`、定义级后台、120 秒移交转后台 | 4.1 | `tests/test_agents.py`、`tests/test_tool_timeout.py` |
| 取消与切后台分开，三端入口 | 4.2 | `tests/test_agents.py` |
| Task 工具和后台白名单，`/jobs` 不改用途 | 4.3 | `tests/test_agents.py` |
| `<task-notification>`、交互注入和 `--once` 等待 | 4.4 | `tests/test_agents.py` |
| 内置 Markdown、Explore 30 / haiku、Plan 15 与 3–5 路径、Verification 开关和 VERDICT | 4.5 | `tests/test_agents.py` |
| plan-only 只放行 Explore / Plan，并继续拦住命令 | 4.6 | `tests/test_plan_only.py` |
| 三端和双引擎同类摘要 | 4.7 | `tests/test_agents.py`、`tests/test_tui.py`、`tests/test_web_commands.py`、CLI `--mock --once` |
| README 和 design 说明 | 4.8 | 文档检查 |
| 旧能力回归 | 4.9 | 全量 pytest |
