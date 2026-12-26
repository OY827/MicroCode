# 11 澄清问题第 1 轮 - 子 Agent 对齐

请直接在本文件中回答下面每一题（勾选一项或多项，或在题目下补充说明）。保存后告诉我即可继续写规格。

对照文档是 [理论学习：SubAgent 子任务分发](https://my.feishu.cn/wiki/DP8Bw7LS1iS4OlkDFFMcw6Dgn1b) 和 [Python源码解析：子 Agent 创建与任务管理](https://my.feishu.cn/wiki/PF1PwxboriEo06kKOG9ciqqmnfc)。你已在 `docs/subagent-alignment-checklist.md` 确认：以文档为准；新增独立 `microcode/agents/`；工具只保留 `Agent`，取消 `task` / `explore`；原先三类改成预定义 SubAgent；留空 `subagent_type` 走 Fork；Markdown 定义、热重载、多层过滤、后台任务和 Verification 开关都做。Worktree 和团队路径本次不做。Skill `fork` 继续保留规格 09 的三种 `context`，只改走同一套底座。下面几题是清单没有收口、但会改变规格写法的事项。

## 1. `Agent` 工具怎样延迟加载

文档写明：`Agent` 默认不出现在初始工具列表，等模型明确需要时再展开完整 schema。MicroCode 现在只有 MCP 工具走延迟加载，靠 `ToolSearch` 发现后才暴露。清单勾了 `3.8`，没有写 `Agent` 是藏起来，还是先给短 schema。

- [x] (A) 按 MCP 同一套延迟加载：初始列表不出现 `Agent`。模型先调用 `ToolSearch`，发现后再看到完整 schema
- [ ] (B) `Agent` 始终出现在工具列表，但初始 schema 不含完整 `subagent_type` enum。需要时再展开
- [ ] (C) 本次直接完整注册 `Agent`。延迟加载继续只留给 MCP
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 对得上文档，也复用已验收的 `ToolSearch`。
- `(B)` 模型不用先搜索，但和“默认不出现在初始列表”不一致。
- `(C)` 实现最省，但清单已勾选延迟加载。

## 2. 后台任务完成后，通知怎样进入主对话

文档规定：后台子 Agent 完成后，主循环向对话注入 `<task-notification>`，不打断当前对话。清单勾了 `10.4`，没有写注入时机，也没有写 CLI `--once` 遇到后台任务时何时退出。

- [x] (A) 不打断正在执行的工具。下一次模型请求前注入通知。交互会话里，若主循环已在等用户，就在下一轮开始前注入。`--once` 等到本轮已启动的后台任务结束、通知写入后再退出
- [ ] (B) 任务一完成就插入会话消息。`--once` 仍在主回合结束后立刻退出，未完成的后台任务随进程结束
- [ ] (C) 不自动注入。主模型只能用 `TaskGet` / `TaskList` 查询
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 符合“不打断当前对话”，也让 `--once` 和测试能看到 Fork 结果。
- `(B)` 实现简单，但会改正在进行的回合，`--once` 也容易丢结果。
- `(C)` 最省事，但和文档的自动通知不一致。

## 3. 用户取消当前回时，前台子 Agent 怎么办

文档的第三种进后台方式是用户按 ESC，把正在跑的前台子 Agent 切到后台。MicroCode 三端取消现在会结束本轮。规格 03 已确认取消后立刻停下当前等待。清单勾了 `10.3`，没有写取消和切后台是不是同一件事。

- [x] (A) 取消仍结束本轮，并停止当前前台子 Agent。另外提供切后台：TUI 用现有中断键之外的入口，CLI 和网页用对等操作。切后台后本轮结束等待，子 Agent 继续跑
- [ ] (B) 用户取消当前回时，若有正在跑的前台子 Agent，改为切到后台，不杀掉它
- [ ] (C) 取消仍停止子 Agent。本次不做切后台，`10.3` 暂缓
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 保住规格 03 的取消语义，也留下文档里的切后台。
- `(B)` 少做一个入口，但用户想停掉子 Agent 时会停不下来。
- `(C)` 改动最小，但清单已勾选 `10.3`。

## 4. plan-only 下允许启动哪些子 Agent

清单勾了 `9.7`：plan-only 下仍可开只读 Explore / Plan，`general` 继续拦截。没有写 Fork、后台任务和 Verification。Agent 工具的 Fork 会继承父对话，代码示例还给 Fork 设了 `bypassPermissions`。规格 09 的 Skill `fork` 在 plan-only 下改为只读。

- [x] (A) plan-only 下只允许只读的 Explore / Plan。拦截 Fork、`general`、Verification，以及任何会写文件或跑命令的后台子 Agent。Skill `fork` 继续按规格 09 改成只读
- [ ] (B) plan-only 下允许 Fork 和后台任务，但这些子 Agent 也改成只读工具
- [ ] (C) plan-only 下不限制能否启动子 Agent，只拦截子 Agent 内部的写文件和跑命令
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 计划阶段还能做只读探索和规划，又不会靠 Fork 或后台任务改仓库。
- `(B)` Fork 仍可用，但 plan-only 下的 Fork 已经不是文档里的完整助手。
- `(C)` 启动本身不再拦截，但后台任务会在计划阶段继续跑，更难收口。

## 5. Explore 能不能跑只读命令

文档里 Explore 用黑名单，并允许只读 Bash，例如 `ls`、`git log`、`git diff`、`find`、`cat`。MicroCode 的 `run_command` 和 `git` 现在不在只读集合里，plan-only 会拦住它们。清单勾了 `9.5` 和 `12.2`，没有写要不要给 Explore 打开命令工具。

- [x] (A) Explore 可以调用 `git`，以及现有命令分类里判定为只读的 `run_command`。这些调用仍走现有审批。plan-only 下继续拦住命令
- [ ] (B) Explore 继续只用现有只读文件和搜索工具，不给 `run_command` / `git`
- [ ] (C) 给 Explore 一份只读命令白名单，并且这些命令不弹审批
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 接近文档的只读探索，同时保住审批和 plan-only。
- `(B)` 最安全，也最接近现在的 Explore，但和 `12.2` 的文档写法不完全一致。
- `(C)` 更自动，但会绕过已经验收的命令审批。

## 6. `haiku` / `sonnet` / `opus` 怎样映射

文档内置 Explore 使用 `haiku`。代码示例把这三个名字映射到具体模型 ID，其他字符串直通；客户端建不出来就回退父循环。MicroCode 现在只有 `MICROCODE_MODEL`，默认 `gpt-4o-mini`，没有这三个别名。清单写了“有对应客户端就切换，没有就回退”，没有写要不要新增别名配置。

- [x] (A) 新增可选环境变量，分别映射 `haiku` / `sonnet` / `opus`。未配置时，这三个名字回退父循环当前模型。其他模型名按现有方式直通
- [ ] (B) 不新增别名。`haiku` / `sonnet` / `opus` 一律回退父循环当前模型
- [ ] (C) 把 `haiku` / `sonnet` / `opus` 直接当作模型 ID 去请求
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 需要时能换小模型，默认环境也不会因为文档里的别名而请求失败。
- `(B)` 最省，但内置 Explore 实际仍用父循环模型。
- `(C)` 只有当前接口刚好认这些名字时才能工作。

## 7. 定义里的 `permissionMode` 怎样落到现有审批

文档允许 `default`、`acceptEdits`、`bypassPermissions`，理论示例还出现过 `dontAsk`。代码示例的 Fork 使用 `bypassPermissions`。MicroCode 现有模式是 `ask` / `yes` / `read`，写文件和跑命令仍走 deny、只读模式和用户拒绝。清单勾了独立权限追踪，没有写子 Agent 能不能跳过审批。

- [x] (A) `default` 沿用当前会话模式。`acceptEdits` 只自动批准编辑类写文件。`bypassPermissions` 和 `dontAsk` 自动批准该子 Agent 的工具调用，但不能绕过 deny、`read` 模式、plan-only 和路径禁写。Fork 按文档使用 `bypassPermissions`，同样受这些上限约束
- [ ] (B) 忽略定义里的 `permissionMode`。子 Agent 一律沿用父会话模式和现有审批
- [ ] (C) 完整按文档跳过审批：`bypassPermissions` 和 Fork 不再询问用户，也不再受当前会话 `ask` 模式限制
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 能表达文档里的三种模式，又保住已经验收的 deny、只读和 plan-only。
- `(B)` 最稳，但 `permissionMode` 会变成只保存、不生效。
- `(C)` 最接近文档原文，但后台 Fork 可以不经询问改仓库。

## 8. mock `/task`、`/explore` 和三端引擎

你已确认取消 `task` / `explore` 工具名。现有 mock 仍识别 `/task` 和 `/explore`，测试也靠它们触发子 Agent。清单写的是“若保留，改为发出 `Agent` 调用”。另外，子 Agent 继续固定走图路径；主循环仍可切到 loop。

- [ ] (A) 保留 mock `/task` 和 `/explore`，改为发出 `Agent` 调用。图路径和 loop 路径都接入 `Agent`、定义加载和后台通知。子 Agent 内部继续固定走图路径
- [x] (B) 取消 mock `/task` 和 `/explore`。测试和文档改为直接调用 `Agent`。图路径和 loop 路径都接入
- [ ] (C) 保留 mock 快捷方式，但本次只改默认图路径。loop 引擎继续看不到新的 `Agent` 行为
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 测试入口还在，三端和双引擎结果一致，工具表里也不会重新出现 `task` / `explore`。
- `(B)` 入口更干净，但现有测试和说明都要改调用方式。
- `(C)` 改动更小，但切到 loop 后这次对齐会消失。

## 9. Verification Agent 用什么开关

文档用配置项 `enableVerificationAgent: true` 打开 Verification，默认关闭。清单勾了 `12.4`，没有写开关放在哪里。MicroCode 现在没有对应的总配置文件。

- [x] (A) 使用环境变量 `MICROCODE_ENABLE_VERIFICATION_AGENT`。值为真时加载内置 `verification`，默认关闭
- [ ] (B) 新增项目配置文件，例如 `.microcode/config.yaml`，用 `enableVerificationAgent` 打开
- [ ] (C) 不设开关。用户或项目放入 `verification.md` 后才出现这个类型
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 默认关闭，测试也好开关，不必先做一套总配置。
- `(B)` 更接近文档的配置文件，但会多出一份本次才需要的配置格式。
- `(C)` 和“内置但默认不加载”不是同一件事，也绕开了开关。
