# 11-spec-subagent-alignment.md

## Introduction/Overview

MicroCode 现在用 `task` 启动内置 `explore` / `plan` / `general` 子 Agent，并保留兼容工具名 `explore`。类型写死在 `microcode/tools/task.py`，没有 Markdown 定义、Fork、后台任务和多层过滤。对照文档要求统一 `Agent` 工具、预定义与 Fork 两条路径、独立对话、多层工具过滤和后台任务。本功能按已确认的对照清单和两轮澄清问题，把子 Agent 对齐到文档。原先三类继续作为预定义 SubAgent，通过 `subagent_type` 调用。工具表不再出现 `task` / `explore`。Worktree 和团队路径本次不做。规格 03 里子 Agent 120 秒后失败、规格 06 里没有 MCP 就不注册 `ToolSearch`、规格 09 / 10 里禁止再开 `task` / `explore`，都由本规格取代对应条款。

## Goals

- 新增独立 `microcode/agents/`，提供解析、加载、过滤、Fork、任务管理和执行。`AgentDef` 包含文档字段。
- 只注册 `Agent`。`prompt` 和 `description` 必填。指定 `subagent_type` 走定义式，留空走 Fork。`Agent` 默认延迟加载，始终注册的 `ToolSearch` 可发现它。
- 扫描项目级、用户级和内置 Markdown 定义。项目级覆盖用户级，用户级覆盖内置级。支持校验、`@include` 和热重载。
- 定义式从空白对话开始；Fork 继承父对话并一律后台运行。子 Agent 不能再开 `Agent`。后台完成后向主对话注入 `<task-notification>`。
- Skill `fork` 改走同一套底座，但继续保留规格 09 的三种 `context`、上限 20 步和 plan-only 只读。Hook `agent` 上限仍是 15 步。
- CLI、TUI、网页，以及图路径和 loop 路径，对同一套 `Agent` 给出同类结果。子 Agent 内部继续固定走图路径。

## User Stories

- **作为使用 MicroCode 改代码的人**，我想让主 Agent 把搜索、规划和隔离修改交给预定义子 Agent，这样主对话只收回摘要，不被中间过程填满。
- **作为需要临时帮手的人**，我想在不指定类型时 Fork 出继承当前对话的后台工人，这样不必把背景再说一遍，主循环也能继续。
- **作为维护项目约定的人**，我想用 `.microcode/agents/` 覆盖或新增子 Agent 定义，这样同一套专家可以按项目收紧工具和提示词。
- **作为使用 Plan 模式的人**，我想在 plan-only 下仍能开只读 Explore / Plan，这样规划阶段可以隔离探索，又不会改仓库。
- **作为维护 MicroCode 的工程师**，我想保留审批、plan-only、Skill `fork`、Hook `agent`、压缩隔离和三端入口，这样这次只改子 Agent，不重做已验收子系统。

## Demoable Units of Work

### Unit 1: 模块、定义加载和 `Agent` 入口

**Purpose:** 把子 Agent 收进独立模块。按约定目录加载 Markdown 定义。主工具只保留延迟加载的 `Agent`。

**Functional Requirements:**

- 系统应新增 `microcode/agents/`，至少拆出解析、加载、过滤、Fork、任务管理和执行。工具注册、Skill `fork`、Hook `agent` 和三端回合都改接到该模块。
- `AgentDef` 应包含 `agent_type`、`when_to_use`、`system_prompt`、`tools`、`disallowed_tools`、`model`、`max_turns`、`permission_mode`、`background`、`isolation`、`file_path`、`source`。frontmatter 的 `name`、`description` 分别映射为 `agent_type`、`when_to_use`。
- 系统应扫描项目级 `<cwd>/.microcode/agents/`、用户级目录和包内内置定义。用户级目录默认是家目录下的 `.microcode/agents/`；若设置了 `MICROCODE_HOME`，则使用 `$MICROCODE_HOME/agents/`。同名时项目级优先，其次用户级，最后内置级。本次不做插件级。
- 定义文件必须带 YAML frontmatter。`name` 和 `description` 必填。缺少 frontmatter 或缺少这两个字段时跳过并提示。单个坏定义不影响其他定义。目录不存在视为该层没有定义。
- `permissionMode` 只允许 `default`、`acceptEdits`、`bypassPermissions`。理论示例中的 `dontAsk` 按 `bypassPermissions` 处理。`maxTurns` 必须是正整数；未指定时默认 200。`isolation` 只允许空或 `worktree`。`model` 不做白名单，只把 `inherit` 做大小写归一。
- 正文应展开 `@include`。按类型获取定义时从磁盘重读。重新解析失败时回退上一次成功版本。内置定义没有可热重载的项目路径时，继续使用包内文件。
- `.gitignore` 应继续忽略 `.microcode/*`，并放行 `.microcode/agents/`。内置写文件工具不能改写项目 `.microcode/agents/`。
- 主会话工具表只注册 `Agent`，不再注册 `task` 或 `explore`。`Agent` 的 `prompt` 和 `description` 都必填。可选参数为 `subagent_type`、`model`、`run_in_background`、`name`、`isolation`。`subagent_type` 的可选值随已加载定义动态生成。`general-purpose` 视为 `general`。
- 传入 `isolation: worktree` 或 `team_name` 时应明确失败，不创建工作树，也不走团队路径。
- `Agent` 默认延迟加载，不进入初始工具列表。系统应始终注册 `ToolSearch`，即使没有 MCP 工具。`ToolSearch` 同时搜索未发现的 MCP 工具和 `Agent`。系统提示词列出尚未发现的延迟工具名，包括 `Agent`。搜索命中后，下一轮给出 `Agent` 的完整 schema。未发现的 `Agent` 被直接调用时，按现有未发现工具的方式失败。
- mock 模型不再识别 `/task` 和 `/explore`。测试和说明改为调用 `Agent`。
- 规格 06 中“没有 MCP 工具时不注册 `ToolSearch`”和“`ToolSearch` 只搜索 MCP 工具”由本条取代。MCP 工具自身的延迟加载、评分搜索和审批保持不变。

**Proof Artifacts:**

- Test: 项目级同名定义覆盖用户级和内置级。设置 `MICROCODE_HOME` 时用户目录走 `$MICROCODE_HOME/agents/`。
- Test: 缺少 frontmatter 或缺少 `name` / `description` 的文件被跳过。一个坏定义不影响其他定义。`@include` 能展开。修改定义后再次获取得到新内容；随后改坏文件时回退上一次成功版本。
- Test: 工具表含 `Agent`，不含 `task` / `explore`。缺少 `prompt` 或 `description` 时校验失败。传入 `worktree` 或 `team_name` 时失败。
- Test: 初始工具列表不含 `Agent`，但含 `ToolSearch`。没有 MCP 时，`ToolSearch select:Agent` 仍能发现 `Agent`。发现后的下一轮出现完整 schema。
- Test: 内置写文件工具不能改写项目 `.microcode/agents/`。

### Unit 2: 定义式执行、过滤、模型和权限

**Purpose:** 指定类型后，子 Agent 从空白对话执行，并按多层过滤拿到工具。模型和审批按定义与调用参数决定。

**Functional Requirements:**

- 指定 `subagent_type` 时走定义式：新建空白对话，只注入该定义的系统提示和任务。父对话只收回最终摘要。中间工具过程不写入主对话。
- 子 Agent 内部继续固定走图路径。子 Agent 继续使用独立的压缩替换、恢复和熔断状态。
- 模型选择顺序为：调用参数 `model`，其次定义里的 `model`，否则继承父循环当前模型。`inherit` 表示继承。`haiku` / `sonnet` / `opus` 分别读取可选环境变量 `MICROCODE_MODEL_HAIKU`、`MICROCODE_MODEL_SONNET`、`MICROCODE_MODEL_OPUS`。未配置或客户端建不出来时，回退父循环当前模型。其他模型名按现有方式切换。
- 每个子 Agent 使用独立权限追踪。父会话已批准的记录不自动带到子 Agent。需要审批时，仍走当前界面的审批回调。
- 子 Agent 的 token 用量单独记账，全局账单仍归同一会话。本次不新建按 Agent 划分的文件缓存。Hook 引擎、模型客户端和工作区文件系统继续共享。子 Agent 内部工具继续走共用 `invoke_tool`。
- 工具过滤按以下顺序，每层只能缩小工具集：
  1. MCP 工具先分离，最后原样合并回去；
  2. 全局禁止至少包括 `Agent`、`ask_user`，以及会停止或管理后台任务的 `TaskList`、`TaskGet`、`TaskCreate`、`TaskUpdate`；
  3. 项目级或用户级自定义定义再去掉自定义额外禁止工具；
  4. 后台运行时再与后台白名单取交集；
  5. 先应用定义的 `disallowed_tools`，再在存在 `tools` 白名单时取交集。
- 所有子 Agent 都不能调用 `Agent` 或 `ask_user`。
- 内置 `explore` 使用黑名单，至少排除 `write_file`、`edit_file`、`patch_file`、`batch_copy`、`batch_move`、`batch_delete`。Explore 可以调用 `git` 的 `status` / `diff` / `log`，以及 `is_safe_command()` 判定为只读的 `run_command`。这些调用仍走现有审批。Explore 不能 `git add` / `git commit`，也不能跑未通过只读判定的命令。
- 内置 `plan` 排除写文件工具和 `Agent`，只做只读规划。
- 内置 `general` 不额外限制工具，但仍受全局禁止约束。
- `permission_mode` 为 `default` 时沿用当前会话模式。`acceptEdits` 只自动批准 `write_file`、`edit_file`、`patch_file`。`bypassPermissions` 自动批准该子 Agent 的工具调用，但不能绕过 deny、`read` 模式、plan-only 和路径禁写。
- 定义式默认前台同步执行，除非调用时 `run_in_background: true`，或定义里 `background: true`。
- 子 Agent 工具事件继续加类型前缀，tape 继续标记 `via=subagent`。系统应能区分主 Agent 和各层子 Agent。

**Proof Artifacts:**

- Test: `subagent_type=explore` 从空白对话开始，看不到父对话旧消息。父对话只增加最终摘要。
- Test: Explore 看不到写文件工具，但能看到只读搜索工具。Explore 调用非只读 `run_command` 失败。Explore 的 `git status` 仍走现有审批。
- Test: 子 Agent 工具表不含 `Agent` 和 `ask_user`。MCP 工具仍可出现在子 Agent 工具表中。
- Test: 调用参数 `model` 优先于定义。未配置 `MICROCODE_MODEL_HAIKU` 时，内置 Explore 使用父循环当前模型。
- Test: 父会话已批准的写文件，不会让子 Agent 自动跳过审批。
- Test: 子 Agent 写文件仍会触发项目 Hook。

### Unit 3: Fork、Skill `fork` 和嵌套限制

**Purpose:** 不指定类型时走 Fork。Skill `fork` 复用同一套底座，但保留规格 09 的上下文规则。

**Functional Requirements:**

- `subagent_type` 留空或未提供时走 Fork，不再默认 `general`。
- Fork 应深拷贝父对话，给未完成的工具调用补占位结果，并注入 `<fork_boilerplate>`。boilerplate 至少要求：不能再 Fork、不提问、直接使用工具、限定任务范围、最终报告以 `Scope:` 开头。
- Fork 子 Agent 不能再 Fork，也不能再开定义式子 Agent。即使压缩后丢掉调用方标记，扫描历史中的 `<fork_boilerplate>` 仍应拦住再次 Fork。
- Fork 一律后台运行，主循环立即拿回控制权。完成后用 `<task-notification>` 回传。Fork 使用 `bypassPermissions`，但仍受 Unit 2 的上限约束。
- Skill `fork` 改走同一套子 Agent 底座，不能再调用 `Agent`。它继续遵守规格 09：先替换 `$ARGUMENTS`，按 `none` / `recent` / `full` 带入上下文，上限 20 步，前台同步执行，最终文本作为这一轮助手回复写入主对话。Skill `fork` 不改成 Agent 工具那种一律后台的 Fork。
- Hook `agent` 动作继续遵守规格 10：不能再开 `Agent`，审批向下传，plan-only 下只读，使用当前主循环模型，上限 15 步。最终文本写入通知队列，不自动插入主对话。
- 系统提示词应改为引导模型在需要子 Agent 时先发现并调用 `Agent`，不再提示 `task` / `explore`。

**Proof Artifacts:**

- Test: 不传 `subagent_type` 时走 Fork，子对话能看到父对话内容，并且不能再次调用 `Agent`。
- Test: Fork 立即返回后台任务标识，不在前台同步等到结束。
- Test: Skill `fork` 在 `context: none` 时仍看不到主对话旧消息；上限仍是 20 步；主对话最终出现用户原文和子 Agent 的助手回复。
- Test: Hook `agent` 启动的子 Agent 不能调用 `Agent`，上限仍是 15 步。

### Unit 4: 后台任务、内置类型、plan-only 和三端接入

**Purpose:** 后台任务可启动、转交、查询和通知。内置类型改成文档写法。plan-only 和三端行为按已确认范围收口。

**Functional Requirements:**

- `run_in_background: true` 时应立即返回任务 id，主循环继续。
- 前台子 Agent 超过 120 秒后自动转后台，不再按规格 03 直接失败。
- 用户取消当前回时，仍结束本轮并停止当前前台子 Agent。三端另外提供与取消分开的切后台操作：TUI 不复用现有中断键，CLI 和网页提供对等入口。切后台后本轮结束等待，子 Agent 继续跑。
- 系统应提供 `TaskList`、`TaskGet`、`TaskCreate`、`TaskUpdate`。本次不把 `/jobs` 改成子 Agent 任务管理，也不新增用户侧后台任务斜杠命令。
- 后台子 Agent 只能使用后台白名单中的基础工具：文件读写与搜索、`run_command`、`git`、`web_search`、`web_fetch`、`load_skill`、`ToolSearch`、`todo_write`。不能使用 `Agent` 或 `Task*`。
- 后台任务完成后，不打断正在执行的工具。下一次模型请求前，向主对话注入 `<task-notification>`，内容包含结果、耗时和 token 统计，超过 5000 字符截断。交互会话里若主循环已在等用户，就在下一轮开始前注入。
- CLI `--once` 应等到本轮已启动的后台任务结束、通知写入后再退出。
- 内置 `explore` / `plan` / `general` 改成包内 Markdown，步数、模型和提示词按文档：Explore 上限 30 步、模型 `haiku`；Plan 上限 15 步，结尾列出 3 到 5 个关键路径；`general` 使用 `inherit`。原先三类的只读隔离、可写隔离、独立对话和只回摘要继续保留。
- `MICROCODE_ENABLE_VERIFICATION_AGENT` 为真时加载内置 `verification`，默认关闭。Verification 默认后台，禁止改项目文件，最后输出 `VERDICT: PASS`、`VERDICT: FAIL` 或 `VERDICT: PARTIAL`。
- Plan 子 Agent 与主会话 `/plan` plan-only 继续分开，互不替换。
- plan-only 下只允许启动只读的 Explore / Plan。拦截 Fork、`general`、Verification，以及任何会写文件或跑命令的后台子 Agent。Skill `fork` 继续按规格 09 改成只读。plan-only 下 Explore / Plan 仍不能跑命令。
- CLI `--once`、TUI、网页对同一条定义式 `Agent` 调用应给出同类摘要。图路径和 loop 路径都接入 `Agent`、定义加载和后台通知。
- `README.md` 应说明 `Agent`、定义目录、延迟加载、Fork、后台任务和 Verification 开关。`docs/design.md` 应补上子 Agent 不能再开 `Agent`，以及 plan-only 下只放行只读预定义类型。

**Proof Artifacts:**

- Test: `run_in_background` 立即返回。前台超过 120 秒后任务仍在跑，状态变为后台，而不是失败。
- Test: 取消当前回会停止前台子 Agent。切后台后子 Agent 继续跑，主循环不再等待它结束。
- Test: 后台任务完成后，下一轮模型请求前能看到 `<task-notification>`。`--once` 会等到该通知写入后再退出。
- Test: 后台子 Agent 不能调用 `Agent`。`TaskList` / `TaskGet` 能看到该任务。
- Test: 默认不加载 `verification`。打开 `MICROCODE_ENABLE_VERIFICATION_AGENT` 后可以按 `subagent_type=verification` 调用。
- Test: plan-only 下可以启动 `explore` / `plan`，不能启动 Fork、`general` 或 `verification`。
- Test: 图路径和 loop 路径对同一条定义式 `Agent` 调用都只把摘要交回父对话。
- CLI: `--mock --once` 在先发现 `Agent` 后，指定 `subagent_type=explore` 能得到摘要。工具列表和 mock 入口都不再出现 `task` / `explore`。

## Non-Goals (Out of Scope)

1. **不保留 `task` / `explore` 工具名、别名或 mock `/task` `/explore`。**
2. **不做 `isolation: worktree` 的创建、清理和保留分支。**
3. **不做 teammate / `team_name` / `SendMessage`。**
4. **不做插件级 Agent。**
5. **不让子 Agent 内部改跟随 loop 引擎。**
6. **不新建按 Agent 划分的文件缓存。**
7. **不把 `/jobs` 改成子 Agent 任务管理。**
8. **不引入 `.mewcode/`，也不做一份包办模型、权限、MCP 的总 `config.yaml`。**
9. **不改网页三栏布局。**

## Design Considerations

- 切后台的具体按键、命令或网页控件可以由实现选择，但必须和取消分开，并且三端都能操作。
- 跳过坏定义、发现 `Agent`、拒绝 `worktree` / `team_name` 的具体措辞可以由实现选择，只要用户能看出原因和下一步。
- `<task-notification>` 和 `<fork_boilerplate>` 的标签名保持文档写法。内部字段顺序可以由实现选择，但通知必须带结果，boilerplate 必须带上已确认的硬规则。
- 用户可见的工具说明可以继续使用现有英文风格，只要信息完整。
- `READ_ONLY_TOOLS` 若仍被 plan-only 使用，应从 `task.py` 挪到不依赖已取消工具名的位置。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。loop 路径也要接到同一套 `Agent` 加载、调用和后台通知。
- 测试继续不联网、不调用真实模型。定义式、Fork 和后台任务用 `--mock` 或脚本模型证明。
- 用户级目录继续用 `MICROCODE_HOME` 指到临时目录。
- 用户可见的 SDD 说明和本规格使用中文。代码标识符、命令和路径保持现有形式。
- 项目已依赖 PyYAML，Agent frontmatter 使用现有 YAML 解析，不新增依赖。
- 现有测试若仍调用 `task` / `explore` 或 mock `/task` `/explore`，实现时一并改成 `Agent`。

## Technical Considerations

- 解析、加载和过滤不绑定某一种执行引擎。主循环、CLI、TUI、网页负责把定义式、Fork 和后台通知接到现有回合。
- `Agent` 的延迟加载复用现有发现集合和 `ToolSearch`，但注册条件改为始终注册。
- 前台转后台应移交已经在跑的子 Agent，而不是杀掉后重开。
- Skill `fork` 只复用底座，不改规格 09 已验收的 `inline`、三种 `context` 和结果回写方式。
- 子 Agent 120 秒转后台后，规格 03 里命令、HTTP、MCP 的现有超时数字保持不变。
- 独立权限追踪只隔离已批准记录，不新做一套审批界面。

## Security Considerations

- Agent 加载只读取约定的项目级、用户级和包内置目录，不得借名称读出这些根目录以外的文件。`@include` 的目标也必须仍位于对应定义根目录内。
- `bypassPermissions` 和 Fork 不能绕过 deny、`read` 模式、plan-only 和路径禁写。
- plan-only 下不得靠 Fork、后台任务或 Verification 改仓库。
- 传入 `worktree` 或 `team_name` 时直接拒绝，避免在未实现隔离的情况下切换工作目录。
- 内置写文件工具不能改写项目 `.microcode/agents/`。
- 证明使用临时目录、`--mock` 和本地 pytest，不读取或写入真实密钥。

## Success Metrics

1. **入口收干净：** 工具表只有 `Agent`，没有 `task` / `explore`。没有 MCP 时也能通过 `ToolSearch` 发现 `Agent`。
2. **定义可加载：** 三级目录和 Markdown 定义可用；坏文件跳过；热重载失败时回退上次成功版本。
3. **定义式可演示：** 指定类型后独立执行，父对话只收回摘要。Explore / Plan 只读，`general` 可写。
4. **Fork 可演示：** 留空类型时继承父对话并后台运行，完成后主对话能看到 `<task-notification>`。
5. **后台可演示：** `run_in_background` 立即返回；前台超过 120 秒转后台；切后台和取消是分开的。
6. **旧边界仍在：** plan-only、审批、Skill `fork`、Hook `agent`、压缩隔离和三端入口继续工作。
7. **三端和双引擎一致：** CLI、TUI、网页，以及图路径和 loop 路径，对同一条定义式 `Agent` 调用给出同类摘要。

## Open Questions

1. 切后台的具体按键、命令或网页控件可以由实现选择，但必须和取消分开。
2. 跳过坏定义、拒绝 `worktree` / `team_name` 和发现 `Agent` 的具体措辞可以由实现选择，只要信息完整。
3. `<task-notification>` 的内部字段顺序可以由实现选择，但必须包含结果，并使用该标签名。
