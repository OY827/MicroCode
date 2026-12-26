# 子 Agent 对照清单

请直接在本文件中勾选。保存后告诉我即可。

对照文档是 [理论学习：SubAgent 子任务分发](https://my.feishu.cn/wiki/DP8Bw7LS1iS4OlkDFFMcw6Dgn1b) 和 [Python源码解析：子 Agent 创建与任务管理](https://my.feishu.cn/wiki/PF1PwxboriEo06kKOG9ciqqmnfc)。文档把 Agent 包装成工具，分定义式和 Fork 式，并要求独立对话、多层工具过滤、后台任务和可选 Worktree 隔离。下面按文档条目列出，并补上 MicroCode 已有、文档没写的行为。未勾选的项本次不做。

规格 09 已经确认：Skill `fork` 走独立对话，`context` 为 `none` / `recent` / `full`，步数上限 20，不能调用 `task` / `explore`。规格 10 已经确认：Hook 的 `agent` 动作复用嵌套子 Agent，上限 15 步。`/plan` 是主会话的 plan-only 模式，和 Plan 子 Agent 不是同一件事。这份清单只处理子 Agent 本身，不重开 Skill、Hook 或 plan-only 规格。

文档目录写的是 `.mewcode/`。本仓库此前约定继续用 `.microcode/`，用户级目录跟 `MICROCODE_HOME`。下面路径按本仓库约定写。

## 填写结果

已按你的勾选收口。原则选 **(B) 以文档为准**。你这次补充：总体按文档来，Worktree 和团队路径本次不做。

冲突项按文档改：独立 `microcode/agents/`、完整 `AgentDef` 字段、主工具名 `Agent`、`prompt` / `description` 必填、留空走 Fork、动态类型、延迟加载、Markdown 定义、三级目录、热重载、`@include`、按定义换模型、Fork 继承父对话并后台回传、独立权限追踪和分账、多层过滤、后台任务、内置类型改成文档写法、Verification 开关。

同时保留文档没写、但需要对上现有规格的行为：目录用 `.microcode/agents/`；原先三类 `explore` / `plan` / `general` 改成 `Agent` 工具下的预定义 SubAgent；Skill `fork` 继续使用规格 09 的 `none` / `recent` / `full`，只改走同一套底座；子 Agent 继续走 `invoke_tool` 和独立压缩状态；Hook `agent` 上限仍是 15 步；CLI、TUI、网页继续共用同一套执行。

下面几处按这次收口，不再沿用原推荐项：

- `3.2` 勾选。工具只注册 `Agent`。`task` 和 `explore` 直接取消，不再作为别名。
- `3.5` 仍接收 `isolation`，但本次不执行 Worktree。传入 `worktree` 时明确报错，不静默忽略。
- `4.4` 改为勾选，`4.5` 不保留。内置类型改成包内 Markdown。原先三类继续作为预定义 SubAgent，通过 `subagent_type` 调用。`4.6` 勾选：本次不做插件级。代码示例的加载是项目、用户、内置三级。
- `7.5` 只表示 Skill `fork` 复用 SubAgent 底座。规格 09 的三种 `context`、上限 20 步和 plan-only 只读继续有效。
- `9.5` 改为勾选。Explore 按文档改用黑名单。`9.7` 改为勾选：plan-only 下仍可开只读 Explore / Plan 子 Agent。
- 第 10 题原先未勾。结合原则 (B)、`3.5` 和 `7.4`，改为 `10.1` 到 `10.6`。前台超过 120 秒改为转后台，不再按规格 03 直接失败。
- 第 11 题原先未勾。改为 `11.2`、`11.3`、`11.5`：继续固定图路径，补父子追踪，模型按三级优先级选择。
- 第 12 题原先未勾。改为 `12.2`、`12.3`、`12.4`、`12.6`。原先三类的只读隔离、可写隔离和只回摘要继续保留，步数、模型和提示词按文档改。
- 第 13 题按你的补充改为 `13.1`、`13.3`。
- 第 14 题改为取消 `task` / `explore` 工具名，保留预定义三类功能、事件前缀、独立压缩、Skill `fork`、Hook `agent` 和三端共用。`14.4` 不再保留 120 秒直接失败。mock `/task` 和 `/explore` 若保留，改为发出 `Agent` 调用。

## 1. 对齐原则

当前子 Agent 入口是 `task`，兼容工具名是 `explore`。内置类型写死在 `microcode/tools/task.py`：`explore` / `plan` 只读、上限 8 步，`general` 可写、上限 15 步。子对话独立，父对话只收回摘要，子 Agent 不能再开 `task` / `explore`。`task` 固定走图路径。Skill `fork` 另有一套执行器。文档要求统一 `Agent` 工具、Markdown 定义、定义式与 Fork 两条路径、多层过滤和后台任务。

- [ ] (A) 保留现有 `task` / `explore`、内置三类、Skill `fork`、plan-only 和 120 秒超时；只补文档缺口
- [x] (B) 以文档为准。冲突项改成文档写法，包括统一 `Agent` 工具、留空走 Fork、后台任务和 Markdown 定义
- [ ] (C) 逐项决定：下面各题分别选择
- [ ] (D) 其他（请说明）

**推荐：** (A)。先补定义文件、过滤和隔离。`task` 名称、Skill `fork` 和 120 秒失败已经进测试和三端入口，不先改成文档的后台 Fork。

## 2. 模块与核心类型

文档把子 Agent 拆成 `agents/parser.py`、`loader.py`、`tool_filter.py`、`fork.py`、`task_manager.py`、`notification.py`、`trace.py`，外加 `tools/agent_tool.py`。`AgentDef` 含 `agent_type`、`when_to_use`、`system_prompt`、`tools`、`disallowed_tools`、`model`、`max_turns`、`permission_mode`、`background`、`isolation`、`file_path`、`source`。当前类型是 `microcode/tools/task.py` 里的 `AgentDef` 字典，只有 `label`、`system_prompt`、`allowed_tools`、`max_steps`。

- [x] 2.1 新增独立 `microcode/agents/`，拆出解析、加载、过滤、Fork、任务管理和执行入口
- [ ] 2.2 继续把定义和执行留在 `tools/task.py`、`tools/explore.py`、`skills/executor.py`，只补能力
- [x] 2.3 补上文档字段：`when_to_use`、`tools`、`disallowed_tools`、`model`、`max_turns`、`permission_mode`、`background`、`isolation`、`file_path`、`source`
- [ ] 2.4 本次只补加载和执行需要的字段，不单独建 `agents/` 包
- [ ] 2.5 其他（请说明）

**推荐：** 2.2、2.4。现有 `task` 已经能跑三类子 Agent；这次先补定义文件和过滤，不先搬目录。

## 3. 工具入口和参数

文档只注册一个 `Agent` 工具。`prompt` 和 `description` 必填。`subagent_type` 选预定义类型，留空走 Fork。还可选 `model`、`run_in_background`、`name`、`isolation`。代码示例还有 `team_name`，并且 `subagent_type` 的 enum 从已加载定义动态生成。当前工具名是 `task`，`description` 可空，`agent_type` 默认 `general`，另有兼容工具 `explore`。

- [ ] 3.1 保留工具名 `task` 和兼容名 `explore`；参数继续用 `agent_type`
- [x] 3.2 工具改名为文档里的 `Agent`，参数改名为 `subagent_type`
- [x] 3.3 `prompt` 和 `description` 都改为必填
- [ ] 3.4 `description` 继续可空，空时回退到 `prompt`
- [x] 3.5 增加可选参数 `model`、`run_in_background`、`name`、`isolation`
- [x] 3.6 `agent_type` / `subagent_type` 留空时走 Fork，不再默认 `general`
- [x] 3.7 类型 enum 随已加载定义动态生成
- [x] 3.8 Agent 工具默认延迟加载，需要时再展开完整 schema
- [ ] 3.9 其他（请说明）

**推荐：** 3.1、3.4。已有提示词、mock 快捷方式和测试都认 `task` / `explore`。Fork、后台和动态 schema 放到后面各题单独决定。

收口说明：主工具名改为 `Agent`，参数改为 `subagent_type`。`task` 和 `explore` 直接取消。原先三类通过 `Agent` 的 `subagent_type` 调用。`isolation` 可解析；本次传入 `worktree` 时报错。不接收 `team_name`。

## 4. 定义文件与多位置加载

文档用 Markdown + YAML frontmatter。`name`、`description` 必填。理论写四级来源：项目、用户、内置、插件，项目最高、插件最低。代码示例是三级：项目 → 用户 → 内置，先到先得。内置 Agent 做成包内 Markdown。当前没有 `agents/` 目录，内置类型写死在代码里。

- [x] 4.1 支持带 YAML frontmatter 的 Agent Markdown，正文作为子 Agent 系统提示
- [x] 4.2 扫描项目级 `.microcode/agents/` 和用户级目录；用户目录默认 `~/.microcode/agents/`，若设置了 `MICROCODE_HOME` 则用 `$MICROCODE_HOME/agents/`
- [x] 4.3 项目级覆盖用户级，用户级覆盖内置级
- [x] 4.4 内置 `explore` / `plan` / `general` 改成包内 Markdown，格式与自定义定义相同
- [ ] 4.5 继续把内置三类写在 `task.py`，自定义定义只追加新类型
- [x] 4.6 本次不做插件级 Agent
- [x] 4.7 缺 frontmatter 或缺少 `name` / `description` 时跳过并提示
- [x] 4.8 单个坏定义不影响其他定义
- [ ] 4.9 其他（请说明）

**推荐：** 4.1、4.2、4.3、4.5、4.6、4.7、4.8。目录跟现有 `.microcode/` 约定走。内置三类先留在代码里，避免一次改掉已验收的只读集合和步数上限。

## 5. 字段校验与热重载

代码示例：`permissionMode` 只允许 `default`、`acceptEdits`、`bypassPermissions`；`maxTurns` 必须是正整数；`isolation` 只允许空或 `worktree`；`model` 不做白名单，只把 `inherit` 做大小写归一。正文可展开 `@include`。`get` 时按文件热重载，失败回退缓存。当前没有这些校验，也没有热重载。

- [x] 5.1 按文档校验 `permissionMode`、`maxTurns`、`isolation`
- [x] 5.2 `model` 不限制第三方名称；`inherit` 表示沿用父循环模型
- [x] 5.3 解析并保存 `tools`、`disallowedTools`、`background` 和扩展字段
- [x] 5.4 正文支持 `@include`
- [x] 5.5 按类型获取定义时从磁盘重读；失败回退上一次成功版本
- [ ] 5.6 本次只在启动时加载定义，不做热重载，也不做 `@include`
- [ ] 5.7 其他（请说明）

**推荐：** 5.1、5.2、5.3、5.6。先让定义能加载和覆盖内置类型；热重载和 `@include` 可以后补。

收口说明：`isolation` 仍只接受空或 `worktree`。本次执行遇到 `worktree` 时报错。

## 6. 定义式创建

文档规定：定义式从空白对话开始，只注入系统提示和任务。工具按定义过滤。模型优先用调用参数，其次用定义，否则继承父循环。Hook 与父循环共享。当前三类都从空白对话开始，但始终用父循环当前模型，工具集写死在代码里。

- [x] 6.1 定义式继续从空白对话开始，不带父对话历史
- [x] 6.2 指定类型时按该定义的系统提示、工具集和步数上限执行
- [x] 6.3 调用参数 `model` 优先于定义里的 `model`，都未指定则用父循环当前模型
- [ ] 6.4 本次继续始终使用父循环当前模型，只解析并保存定义里的 `model`
- [x] 6.5 子 Agent 继续走共用 `invoke_tool`，项目 Hook 对子 Agent 写文件仍然生效
- [ ] 6.6 其他（请说明）

**推荐：** 6.1、6.2、6.4、6.5。规格 09 已确认 Skill 的 `model` 只保存、不覆盖主循环模型；子 Agent 先保持同一策略。

收口说明：`6.5` 按文档“Hook 引擎共享”和规格 10 补上。文档里的 `haiku` / `sonnet` / `opus` 别名，有对应客户端就切换，没有就回退父循环模型。

## 7. Fork 路径

文档规定：不指定类型时走 Fork。Fork 继承父对话全文，补齐未完成的 `tool_use`，注入 `<fork_boilerplate>`，禁止再 Fork，并且一律后台运行。Skill `fork` 复用同一套底座。当前没有 Agent 工具的 Fork。Skill `fork` 是前台同步，按 `none` / `recent` / `full` 带上下文，上限 20 步，使用独立系统提示。

- [x] 7.1 增加 Agent 工具的 Fork 路径：不指定类型时继承父对话全文
- [x] 7.2 Fork 时深拷贝父历史，给未完成工具调用补占位结果，并注入 Fork boilerplate
- [x] 7.3 Fork 子 Agent 不能再 Fork，也不能再开定义式子 Agent
- [x] 7.4 Fork 一律后台运行，结果用 `<task-notification>` 回传
- [x] 7.5 Skill `fork` 改走同一套 SubAgent 底座
- [ ] 7.6 本次不做 Agent 工具 Fork；Skill `fork` 继续走规格 09 的现有执行器
- [ ] 7.7 其他（请说明）

**推荐：** 7.6。规格 09 刚验收 Skill `fork` 的前台同步和三种 `context`。Agent 工具 Fork 会牵动后台任务和主对话注入，适合单独开。

收口说明：Agent 工具 Fork 按文档做。Skill `fork` 只复用底座，继续保留规格 09 的 `context`、上限 20 步和 plan-only 只读。

## 8. 上下文隔离与共享

文档要求隔离运行时状态：权限追踪、文件缓存、token 用量。定义式消息从空白开始，Fork 继承父历史。可共享 LLM 客户端、工具实现、Hook 引擎和文件系统。需要文件系统隔离时传 `isolation: worktree`。当前 `general` 和 Skill `fork` 共用父会话 `PermissionStore`。`task` 不传用量账本。仓库里没有按 Agent 划分的文件缓存。

- [x] 8.1 每个子 Agent 使用独立权限追踪；父会话已批准的记录不自动带到子 Agent
- [ ] 8.2 `general` 和 Skill `fork` 继续共用父会话审批回调和 `PermissionStore`
- [x] 8.3 子 Agent 的 token 用量单独记账，全局账单仍归同一会话
- [x] 8.4 若引入文件缓存，按子 Agent 隔离；本次不新做文件缓存
- [x] 8.5 继续共享当前模型客户端、Hook 引擎和同一工作区文件系统
- [x] 8.6 子 Agent 继续使用独立的压缩替换、恢复和熔断状态
- [ ] 8.7 其他（请说明）

**推荐：** 8.2、8.4、8.5、8.6。现有写文件审批依赖父会话回调；先保持可写子 Agent 仍弹同一套审批。独立权限追踪和分账可以后补。

收口说明：独立权限追踪只隔离“已批准记录”。子 Agent 需要审批时，仍走当前界面的审批回调。`8.6` 按现有压缩隔离补上。本次仍共享工作区文件系统。

## 9. 工具过滤

理论写四层：全局禁止、自定义 Agent 额外禁止、后台白名单、定义级黑白名单。代码示例多一层 MCP 直通，全局禁用 7 个工具，含 `Agent`、`AskUserQuestion`、`TaskStop`。Explore 用黑名单，Plan 禁用写工具和 Agent。当前 `explore` / `plan` 用只读白名单；`general` 只去掉 `task` / `explore`。`general` 工具表里仍有 `ask_user`，回调为空。`task` 子注册表不带 `mcp_catalog`。主会话 plan-only 时，`task` 不在只读集合里，整次调用会被拦住。

- [x] 9.1 所有子 Agent 都不能再调用子 Agent 工具，也不能调用 `ask_user`
- [x] 9.2 实现全局禁止、自定义额外禁止、定义级黑名单和白名单；每层只能缩小工具集
- [x] 9.3 MCP 工具对子 Agent 直通，最后合并回工具集
- [ ] 9.4 `explore` / `plan` 继续用现有只读白名单
- [x] 9.5 Explore 改为文档黑名单：默认排除写文件，新增只读工具自动可用
- [ ] 9.6 `create_explore_tool_registry()` 与 `READ_ONLY_TOOLS` 对齐，包含 `ToolSearch`
- [x] 9.7 plan-only 下仍允许调用只读的 Explore / Plan 子 Agent；`general` 继续拦截
- [ ] 9.8 plan-only 下继续拦截全部 `task` / `explore`
- [ ] 9.9 其他（请说明）

**推荐：** 9.1、9.4、9.6、9.7。先堵住再开子 Agent 和向用户提问。只读白名单已经能防止 Explore / Plan 改文件。plan-only 下应仍能开只读子 Agent，否则 Plan 模式和 Plan Agent 无法配合。

收口说明：全局禁止至少覆盖 `Agent`、`ask_user`。Explore 改用文档黑名单后，不再依赖旧白名单工厂。MCP 直通后，子 Agent 也可通过现有 `ToolSearch` 发现延迟工具。

## 10. 后台任务

文档有三种进入后台的方式：调用时 `run_in_background`、前台超过 120 秒自动转后台、用户中断后切后台。Fork 一律后台。后台任务有 `TaskManager`、状态机、完成通知，以及 `TaskList` / `TaskGet` / `TaskCreate` / `TaskUpdate`。后台工具使用固定白名单。当前 `task` / `explore` 前台同步执行，120 秒后失败。现有 `/jobs` 管的是后台 shell，不是子 Agent。

- [x] 10.1 支持 `run_in_background`：立即返回任务 id，主循环继续
- [x] 10.2 前台子 Agent 超过 120 秒后自动转后台，不再直接失败
- [x] 10.3 用户中断当前回时，可把正在跑的前台子 Agent 切到后台
- [x] 10.4 增加后台任务管理和完成通知；主对话注入 `<task-notification>`
- [x] 10.5 增加 `TaskList` / `TaskGet` / `TaskCreate` / `TaskUpdate`
- [x] 10.6 后台子 Agent 只能使用文档中的基础工具白名单，不能再开子 Agent
- [ ] 10.7 继续前台同步执行；120 秒超时仍失败；不把 `/jobs` 改成子 Agent 任务管理
- [ ] 10.8 其他（请说明）

**推荐：** 10.7。规格 03 已确认 `task` / `explore` 超时 120 秒。后台任务会改三端等待、取消和会话注入，适合单独开。

收口说明：`/jobs` 继续只管后台 shell。子 Agent 后台任务走文档中的 Task 工具和 `<task-notification>`。`10.3` 在 CLI、TUI、网页上分别接到现有取消入口。

## 11. 执行、追踪和模型选择

文档子 Agent 走 `runToCompletion`：注入任务，循环到不再调用工具，返回最后文本。代码示例用 trace 记录父子链和 token。`_select_llm` 的优先级是调用参数、定义、继承父客户端。Agent 工具可延迟加载。当前 `task` 固定 `run_graph_turn`，主循环即使切到 loop 也不跟随。tape 只给嵌套行加 `via=subagent`，界面显示 `explore/read_file` 这种前缀。

- [ ] 11.1 子 Agent 跟随当前主循环引擎：主循环走图就走图，走 loop 就走 loop
- [x] 11.2 `Agent` 继续固定走图路径
- [x] 11.3 增加父子调用链追踪，至少能区分主 Agent 和各层子 Agent
- [x] 11.4 继续用现有 tape 的 `via=subagent` 和工具名前缀
- [x] 11.5 模型选择按调用参数、定义、父循环三级优先级
- [ ] 11.6 本次继续只用父循环当前模型
- [ ] 11.7 其他（请说明）

**推荐：** 11.2、11.4、11.6。先保持现有图路径子循环和 tape 标记。引擎跟随和按定义换模型会碰到适配器和测试夹具。

收口说明：文档没有要求子 Agent 跟随 loop。继续固定图路径，同时保留现有 tape 标记，并补文档中的父子追踪。

## 12. 内置 Agent 类型

文档内置 Explore、Plan、general-purpose，以及可开关的 Verification。Explore 上限 30 步、模型 `haiku`、可用只读 Bash。Plan 上限 15 步，结尾列出 3 到 5 个关键路径。general-purpose 不限制工具。Verification 默认后台，禁止改项目文件，最后输出 `VERDICT`。当前 Explore / Plan 上限 8 步，general 上限 15 步，没有 Verification，也不能按项目定义覆盖内置类型。

- [ ] 12.1 保留现有 `explore` / `plan` / `general` 的只读边界、提示词和步数上限
- [x] 12.2 Explore / Plan / general 的步数、模型和提示词改成文档写法
- [x] 12.3 允许项目级或用户级同名定义覆盖内置类型
- [x] 12.4 增加可配置开关的 Verification Agent，默认关闭
- [ ] 12.5 本次不做 Verification
- [x] 12.6 Plan 子 Agent 与主会话 `/plan` plan-only 继续分开，互不替换
- [ ] 12.7 其他（请说明）

**推荐：** 12.1、12.3、12.5、12.6。现有 8 / 15 步和只读集合已有测试。覆盖能力可以做，默认数值先不动。Verification 依赖后台和可配置开关。

收口说明：原先三类继续作为预定义 SubAgent，类型名用小写 `explore` / `plan` / `general`，并增加 `verification`。调用方式改为 `Agent` + `subagent_type`。文档里的 `general-purpose` 作为 `general` 的类型别名。Verification 默认关闭。步数、模型和提示词按文档改；只读隔离、可写隔离和只回摘要继续保留。

## 13. Worktree、团队和分发顺序

代码示例的执行分发顺序是 team → worktree → Fork → 定义式同步/异步。`isolation: worktree` 时创建工作树，无新提交则清理，有变更则保留分支。理论把 Worktree 放到下一章。团队路径还会注入 `SendMessage` 等协调工具。当前没有这些路径。

- [x] 13.1 本次不做 `isolation: worktree`
- [ ] 13.2 实现 `isolation: worktree`：子 Agent 在独立工作树中执行，并按文档清理或保留
- [x] 13.3 本次不做 teammate / `team_name` / `SendMessage`
- [ ] 13.4 实现团队路径和协调工具
- [ ] 13.5 其他（请说明）

**推荐：** 13.1、13.3。理论已把 Worktree 放到下一章；团队协作超出当前单会话主从分发。

收口说明：本次分发顺序是 Fork → 定义式同步/异步。不走 team，也不走 worktree。

## 14. 现有行为保留

文档没有写这些行为：兼容工具名 `explore`；`/task explore ...` 的 mock 入口；子 Agent 工具事件加 `explore/`、`plan/`、`general/` 前缀；子 Agent 独立压缩状态；超时 120 秒后失败；Hook `agent` 动作上限 15 步；Skill `fork` 上限 20 步；CLI、TUI、网页共用同一套 `task`。

- [ ] 14.1 保留兼容工具名 `explore` 和现有 mock `/task` 入口
- [x] 14.2 子 Agent 工具事件继续加类型前缀，tape 继续标记 `via=subagent`
- [x] 14.3 子 Agent 继续使用独立压缩状态，父对话只收回摘要
- [ ] 14.4 `task` / `explore` 超时继续保持 120 秒
- [x] 14.5 Skill `fork` 继续遵守规格 09：独立对话、不能再开子 Agent、plan-only 下只读
- [x] 14.6 Hook `agent` 动作继续遵守规格 10：不能再开子 Agent，上限 15 步
- [x] 14.7 CLI、TUI、网页继续共用同一套 `Agent` 执行
- [x] 14.8 其他：取消工具名 `task` / `explore`。原先三类继续作为预定义 SubAgent，通过 `Agent` 的 `subagent_type` 调用。mock `/task` 和 `/explore` 若保留，改为发出 `Agent` 调用

**推荐：** 14.1 到 14.7。

收口说明：`14.1` 不保留。工具表里不再出现 `task` / `explore`。原先三类的只读隔离、可写隔离、独立对话和只回摘要继续保留。`14.4` 不保留；120 秒后按 `10.2` 转后台。`14.5` 和 `14.6` 里的禁止嵌套改为不能再调用 `Agent`。

## 15. 验收

按已勾选范围验收。未勾选项不作为本次通过条件。下列条目已按收口结果填写。

- [x] 15.1 主工具名是 `Agent`。工具表里没有 `task` / `explore`。指定 `subagent_type` 时按预定义或自定义定义执行。原先三类继续可用：`explore` / `plan` 只读，`general` 可写，父对话只收回摘要。子 Agent 不能再开 `Agent`
- [x] 15.2 项目级 `.microcode/agents/` 和用户级目录能加载 Markdown 定义。项目级覆盖用户级和内置级。坏定义跳过并提示。热重载失败时回退上次成功版本
- [x] 15.3 不指定 `subagent_type` 时走 Fork，继承父对话，并且不能再 Fork。Fork 后台运行，完成后主对话能看到 `<task-notification>`
- [x] 15.4 `run_in_background` 立即返回。前台超过 120 秒转后台。后台子 Agent 不能再开 `Agent`
- [x] 15.5 子 Agent 看不到被禁止的工具。MCP 工具直通。plan-only 下仍可开只读 Explore / Plan 子 Agent，不能开 `general`
- [x] 15.6 Skill `fork` 继续使用规格 09 的三种 `context` 和上限 20 步，但改走同一套底座。Hook `agent` 上限仍是 15 步。plan-only 和权限审批不因本次改动被放宽，除非对应条目已勾选
- [x] 15.7 CLI `--once`、TUI、网页对同一条定义式 `Agent` 调用给出同类摘要
- [x] 15.8 全量 `pytest` 通过
- [x] 15.9 传入 `isolation: worktree` 或 `team_name` 时明确拒绝，不创建工作树，也不走团队路径

## 本次范围摘要

要做：

- 新增独立 `microcode/agents/`，补上完整 `AgentDef` 字段
- 主工具名改为 `Agent`，参数改为 `subagent_type`；取消 `task` / `explore` 工具名
- 原先三类 `explore` / `plan` / `general` 继续作为预定义 SubAgent，通过 `subagent_type` 调用；保留只读隔离、可写隔离、独立对话和只回摘要
- `prompt` 和 `description` 必填；留空 `subagent_type` 走 Fork
- 增加 `model`、`run_in_background`、`name`、`isolation`；类型随已加载定义动态生成；工具默认延迟加载
- 扫描 `.microcode/agents/` 和用户级目录；内置类型改成包内 Markdown；项目级覆盖用户级和内置级
- 校验定义字段，支持 `@include` 和热重载
- 定义式按调用参数、定义、父循环选择模型
- Agent 工具 Fork 继承父对话，注入 boilerplate，禁止再 Fork，并且后台回传
- Skill `fork` 复用同一套底座，但保留规格 09 的三种 `context`
- 子 Agent 独立权限追踪和 token 分账；继续共享 Hook、模型客户端和工作区文件系统
- 多层工具过滤，MCP 直通；Explore 改用文档黑名单
- 后台任务、120 秒转后台、完成通知和 Task 工具
- 内置 Explore / Plan / general 改成文档写法；Verification 默认关闭
- 传入 `worktree` 或 `team_name` 时明确拒绝

不做：

- 保留 `task` / `explore` 工具名或别名
- `isolation: worktree` 的创建、清理和保留分支
- teammate / `team_name` / `SendMessage`
- 插件级 Agent
- 子 Agent 改跟随 loop 引擎
- 新建按 Agent 划分的文件缓存
- 把 `/jobs` 改成子 Agent 任务管理
