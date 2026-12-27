# 多 Agent Team 系统设计

对照文档：

- [理论学习：多 Agent 团队协作](https://my.feishu.cn/wiki/RgqpwBxBKiRvTQk5KVRcNPlWnnb)
- [Python源码解析：多 Agent 团队协作](https://my.feishu.cn/wiki/RGAIw0b3iid7Nnk12Rhc7zhvn8g)

本文只做设计，不改代码。目标是在规格 11 的 SubAgent 和规格 12 的 Worktree 之上，给 MicroCode 补上团队协作。执行后端只做 In-process。tmux 和 iTerm2 先不做。第 16 节记录已确认的选择。正式需求以 `docs/specs/14-spec-team-system/14-spec-team-system.md` 为准。

## 1. 要解决什么

规格 11 让主 Agent 把任务交给子 Agent，子 Agent 做完把摘要交回。规格 12 让并行改文件的子 Agent 各自进独立 Worktree。这两层已经能处理“派出去、等结果、拿回来”。

还缺的是协作本身。四个模块里 A、B 可以同时改，C 要等 A，D 要等 B。查日志的 Agent 发现可疑记录后，需要直接告诉读代码的 Agent 去看某一行。SubAgent 是星型结构：子 Agent 之间看不见彼此，信息只能经主 Agent 中转。Team 改成网状结构：队员有自己的上下文，用共享任务列表和点对点消息自己协调。

MicroCode 现在调用 `Agent` 时只要带上 `team_name` 就失败。主会话已经有 `TaskList` / `TaskGet` / `TaskCreate` / `TaskUpdate`，但它们管的是后台子 Agent 任务记录，没有依赖字段，也没有 `SendMessage`、`TeamCreate`、`TeamDelete`。

## 2. 现状与接入约束

| 能力 | 现状 | 对 Team 的含义 |
| --- | --- | --- |
| 子 Agent | `Agent` 支持定义式、Fork、后台、延迟加载 | 不带 `team_name` 时继续走现有路径。带 `team_name` 且已建团队时才 spawn 队员 |
| `team_name` | 执行器直接拒绝 | 本设计打开团队路径，并取代规格 11 / 12 里“传入 `team_name` 失败” |
| 任务工具 | 主会话可调用 `Task*`，子 Agent 被全局禁止。任务表在内存里，按控制面 cwd 存放 | 团队共享任务要另做持久化列表，并带 `blocks` / `blocked_by`。不能把现有后台任务记录直接改成看板 |
| 嵌套 | 子 Agent、Skill `fork`、Hook `agent` 都不能再开 `Agent` | In-process 队员继续不能扩团队。是否允许队员再开同步子 Agent，见第 16 节 |
| Worktree | slug 允许 `/`，目录展平为 `+`。临时名只匹配 `agent-` 加 8 位 hex | 队员可用 `team-<team>/<name>`。过期清理不能把团队树当成临时子 Agent 树删掉 |
| 控制面 | 权限、Hook、Agent 定义、任务表读主仓库 | 团队配置、邮箱、共享任务也读主仓库。队员改文件才进自己的 Worktree |
| 命令与合并 | `Bash` 已走系统 shell。规格 12 不做内置 merge | 收敛阶段由 Lead 用现有 `Bash` 执行 git merge，不新增 merge 工具 |
| 配置目录 | 项目用 `.microcode/`，用户级用 `MICROCODE_HOME` | 不引入 `.mewcode/`。团队目录建议放在当前工作区 `.microcode/teams/` |
| 进程模型 | Python 线程跑后台子 Agent，主循环是图路径或 loop 路径 | In-process 队员用同一进程内的后台执行，不新开 CLI 进程 |
| 通知 | 后台任务完成后注入 `<task-notification>` | Lead 还要消费队员邮箱，注入空闲和来信。注入时机沿用“不打断当前工具，下一轮模型请求前写入” |
| 三端 | CLI、TUI、网页共用同一套工具 | Team 工具和队员执行也走同一套。网页不切到队员 Worktree 文件树 |
| plan-only | 只放行只读 Explore / Plan | 建团队、spawn 可写队员、队员改文件都要拦住 |

## 3. 设计原则

1. **协调做成工具，不另做调度器。** 谁认领任务、何时发消息，由模型自己看列表和邮箱决定。系统只提供团队、任务、邮箱和工具。
2. **只实现 In-process。** `backendType` 固定为 `in-process`。不检测 tmux / iTerm2，也不因为本机装了 tmux 就改走窗格。
3. **不带团队的 `Agent` 保持现状。** 普通 SubAgent、Fork、Worktree、后台通知和三端入口都不改语义。
4. **队员默认隔离文件。** 每个队员进入自己的 Worktree。主仓库文件、网页三栏和主会话 `/undo` 保持不动。
5. **控制面留在主仓库。** 团队配置、共享任务、邮箱、权限、Hook 和 Agent 定义都从主仓库读取。
6. **目录继续用 `.microcode/`。** 不写 `~/.mewcode/teams/`。
7. **Lead 退出则 In-process 队员一起停。** 这是同进程后端的边界，设计上接受，不假装队员能脱离主进程存活。

## 4. 模块划分

建议新增 `microcode/teams/`，不要把团队生命周期塞进 `Agent` 执行器的一个参数分支。

| 文件 | 职责 |
| --- | --- |
| `models.py` | `AgentTeam`、`TeammateInfo`、路径解析、`config.json` 读写 |
| `manager.py` | 建团队、重名加后缀、注册队员、空闲标记、删除前检查、Lead 邮箱消费 |
| `mailbox.py` | 单文件 JSON 收件箱、文件锁、写入、消费、广播 |
| `registry.py` | 队员名和 agent id 互查 |
| `shared_task.py` | 团队共享任务、状态和依赖 |
| `spawn.py` | In-process 启动、主循环、空闲等待、续写 |
| `transcript.py` | 队员对话落盘，供停止后续写 |
| `coordinator.py` | Coordinator Mode 开关、工具过滤、四阶段提示词 |

`microcode/agents/executor.py` 只负责分发：没有团队上下文时走现有 SubAgent；有 `team_name` 且团队存在时交给 `spawn.py`。`TeamCreate`、`TeamDelete`、`SendMessage` 做成独立工具。

## 5. 核心结构

`AgentTeam` 至少包含团队名、Lead id、队员列表、描述和配置路径。

`TeammateInfo` 至少包含：

- `name`：Lead 分配的名字，供 `SendMessage` 寻址
- `agent_id`：实例 id
- `agent_type`：定义名；Fork 队员可记为 `fork`
- `model`
- `worktree_path`
- `backend_type`：本次恒为 `in-process`
- `is_active`：`None` 表示刚注册，`True` 表示在跑，`False` 表示空闲。终止后从列表移除，不留墓碑
- `plan_mode_required`：为真时，该队员改文件前要先把计划交给 Lead 审批

Lead 就是当前主 Agent。`TeamCreate` 成功后，主 Agent 进入该团队的 Lead 角色。同一会话同一时刻只保留一个活动团队。

配置建议写到：

```text
<workspace>/.microcode/teams/<team>/config.json
<workspace>/.microcode/teams/<team>/tasks.json
<workspace>/.microcode/teams/<team>/mailbox/<agent_id>.json
<workspace>/.microcode/teams/<team>/transcripts/<agent_id>.json
```

`.gitignore` 已忽略 `.microcode/*`，团队目录默认不入库。

## 6. 工具

### 6.1 新建

- `TeamCreate`：`team_name` 必填，`description` 和 `agent_type` 可选。同名团队已存在时自动追加数字后缀。创建配置、空任务表、邮箱目录，并把 Lead 登记进去。建团队本身不改文件，建议不走写文件审批。
- `TeamDelete`：队员仍活跃时拒绝。空闲后取消 In-process 任务、按规格 12 的变更规则处理 Worktree、删除团队目录。若当时开了 Coordinator Mode，删除后恢复 Lead 原来的工具表。
- `SendMessage`：`to`、`message` 必填。纯文本必须带 `summary`。`to` 可以是队员名、agent id，或 `*` 表示广播。结构化类型至少包括 `shutdown_request`、`shutdown_response`、`plan_approval_response`。

主会话在未建团队时不暴露 `SendMessage`。建团队后 Lead 可以使用。队员工具表注入 `SendMessage`。`TeamCreate` / `TeamDelete` 只给 Lead。

### 6.2 `Agent` 扩展

`Agent` 增加可选 `team_name`。省略时若当前会话已有活动团队，是否继承该团队名，见第 16 节。

spawn 队员的条件：存在活动团队，并且 `name` 非空。流程：

1. 有 `subagent_type` 走定义式，从空白对话开始；留空走 Fork，继承 Lead 对话。
2. 创建 Worktree，slug 为 `team-<team>/<name>`。展平后目录名是 `team-<team>+<name>`。
3. 按 In-process 规则组装工具表，并注入协调工具。
4. 后台启动队员主循环，立即把队员 id 和名字交回 Lead。队员不是前台一次性子 Agent。
5. 把名字登记到注册表，把 `TeammateInfo` 写入花名册。

没有先 `TeamCreate` 就传 `team_name` 时明确失败，提示先建团队。队员自己再传 `team_name` 也失败。

### 6.3 现有 `Task*`

主会话现在的 `Task*` 继续表示后台子 Agent 任务。团队共享任务是另一张表，字段为标题、状态、负责人、`blocks`、`blocked_by`。状态至少包括 `pending`、`in_progress`、`completed`、`blocked`。

推荐做法：活动团队存在时，Lead 和队员调用的 `TaskCreate` / `TaskGet` / `TaskList` / `TaskUpdate` 读写团队共享任务，并接受 `addBlocks` / `addBlockedBy`。没有活动团队时，这四个工具保持规格 11 的后台任务语义。这样工具名和文档一致，也不另造一套看板工具。

`TaskUpdate` 的依赖字段是追加和去重，不整表替换。队员用 `TaskList` 自己认领，不由 Lead 强制分配。

## 7. In-process 执行

本次 `detect_backend` 直接返回 `in-process`。不读取 `TMUX`、`TERM_PROGRAM`，也不查找 `tmux` 或 `it2`。

启动方式对齐现有后台子 Agent：在当前进程里用后台线程跑队员循环，不 `chdir`，工具 cwd 设为该队员的 Worktree 路径。MicroCode 主路径不是 asyncio 服务，这里不照搬源码的 `asyncio.create_task`。

队员主循环：

1. 每轮开始先消费自己的未读邮件，注入为系统提醒。
2. 跑完一轮 Agent 循环。
3. 若模型不再调用工具，把该队员标为空闲，并向 Lead 邮箱写入 idle 通知。
4. 之后每 500ms 看一次邮箱。收到普通消息就作为下一轮用户输入继续跑；收到关闭请求或关闭指令就退出。

没有邮箱时退化为只跑一轮，避免误伤普通调用。

In-process 限制：

- 队员生命周期绑在 Lead 进程上。CLI `--once` 若启动了团队，要等到本轮需要的队员停稳或明确收尾后再退出，具体等待策略见第 16 节。
- 队员不能 spawn 其他队员。
- 队员能不能再开同步子 Agent，按第 16 节收口。无论选哪边，后台子 Agent 都禁止。
- 进度字段可以先只记是否活跃、最近工具和 token，不做 pane 后端那套终端 UI。

## 8. 邮箱

即使只有 In-process，通信仍走文件邮箱，这样以后加 tmux 时协议不用改。

- 每个收件人一个 JSON 数组文件。
- 写入前用 `O_CREAT | O_EXCL` 抢锁。抢不到就按 5 到 100 毫秒随机退避，最多 10 次。超过 10 秒的锁视为过期并清掉。
- 拿到锁后整文件读出、改完、再写回。消费时把未读标成已读。
- 广播写给除发送者以外的全体队员。Lead 是否接收广播，见第 16 节。

Lead 在下一轮模型请求前消费自己的邮箱，格式化为 `<team-notification>`，与现有 `<task-notification>` 分开。队员之间的消息不自动灌进 Lead 对话，除非收件人就是 Lead。

`SendMessage` 发现目标已停止时，用来源 transcript 恢复该队员，再把新消息当作下一轮输入。恢复失败则明确报错。

## 9. 队员提示和工具边界

队员系统提示追加一段短附录，只说明三件事：纯文本回复队友看不见，必须用 `SendMessage`；用户主要和 Lead 交互；工作在自己的 Worktree 里，路径用相对路径。成员名单和工具用法不写进附录。

In-process 队员工具建议：

- 保留现有后台白名单里的读写和检索工具，并改走该队员的 Worktree cwd。
- 额外注入 `TaskCreate`、`TaskGet`、`TaskList`、`TaskUpdate`、`SendMessage`。
- 继续禁止 `TeamCreate`、`TeamDelete`、`ask_user`。
- `Agent` 是否保留，见第 16 节。
- Explore / Plan 这类只读定义若被 spawn 成队员，仍保持只读，不因为进了团队就获得写文件能力。

普通 SubAgent 继续看不到 `SendMessage`，也继续不能调用 `Task*`。

## 10. 生命周期

1. **创建。** `TeamCreate` 建目录和配置，Lead 入册。
2. **分解。** Lead 用共享 `Task*` 写下任务和依赖。核心依赖用 `addBlockedBy`，补充说明写在描述里。
3. **执行。** Lead 用 `Agent` spawn 队员。队员自己看任务列表、改自己的 Worktree、必要时给队友发消息。
4. **收敛。** 任务完成后，Lead 用 `Bash` 按分支合并各队员 Worktree。冲突能解就解，没把握就 `git merge --abort` 并报告用户。不做内置 merge 工具。
5. **清理。** 队员都空闲后才能 `TeamDelete`。有未合并改动时默认保留 Worktree 并拒绝直接拆掉，避免把未 review 的分支清掉。用户明确要求丢弃时再删。

队员空闲不等于任务结束。Lead 可用 `SendMessage` 续写。普通 SubAgent 结束后仍丢弃上下文，这条不改。

## 11. Coordinator Mode

这是可选能力，默认关闭。理论和源码的工具白名单并不相同：理论保留读文件和 `Bash`，源码白名单更窄，几乎只剩调度工具。对本项目，若开启 Coordinator Mode，Lead 仍要能读代码、查仓库，并用 `Bash` 做 git merge，否则收敛阶段走不通。

建议激活条件沿用双锁：配置或功能开关，加上环境变量 `MICROCODE_COORDINATOR_MODE`。进入后去掉写文件类工具，保留 `Agent`、`TeamCreate`、`TeamDelete`、`SendMessage`、团队 `Task*`、只读检索和 `Bash`。同时注入四阶段提示：Research、Synthesis、Implementation、Verification。Synthesis 必须由 Lead 自己写出带路径和改法的指令，不能把理解再转包出去。

本次可以先做 Team 本体，把 Coordinator Mode 留到开关和白名单确认之后。见第 16 节。

## 12. 审批、plan-only 和权限

- 队员改文件、跑非白名单命令，继续走现有审批、黑名单、`read` 和 deny。审批请求回到 Lead 这一侧的用户，不另做一套队员终端确认。
- `plan_mode_required` 的队员在获批前不能改文件。Lead 用 `plan_approval_response` 批准或驳回。
- 主会话 plan-only 下禁止 `TeamCreate`、spawn 队员，以及任何会改仓库的团队动作。
- `read` 模式下同样禁止建团队和 spawn 可写队员。
- Worktree 子 Agent 的 Hook 仍跑主仓库 Hook。队员调用工具也走主仓库 Hook 和权限文件。

## 13. 三端和双引擎

CLI、TUI、网页，以及图路径和 loop 路径，对同一条 `TeamCreate`、队员 spawn 和 `SendMessage` 给出同类结果。队员内部继续固定走图路径，与现有子 Agent 一致。

网页仍显示主仓库三栏。队员进度可以先只出现在工具结果和通知文本里，不做单独的团队面板。

## 14. 安全

- 团队名和队员名走与 Worktree slug 同类的安全校验，禁止路径逃逸。
- 邮箱和配置只能落在该团队目录内。
- 队员工具不能读写自己的 Worktree 根以外的路径。
- 不默认复制 `.env`。
- `TeamDelete` 不在队员仍活跃时强拆。
- 证明使用临时目录和临时 Git 仓库，不读取真实密钥。
- Windows 上文件锁和路径大小写按现有 Worktree / 权限测试的做法处理。

## 15. 非目标

第一期不做这些事：

- 不做 tmux 后端
- 不做 iTerm2 后端
- 不做 Pane 唤醒、`tmux send-keys`、独立 CLI 队员进程
- 不引入 `.mewcode/`
- 不把网页文件树切到队员 Worktree
- 不做内置 merge 工具
- 不让 Skill `fork` 和 Hook `agent` 自动建团队或变成队员
- 不改普通 SubAgent 的星型通信
- 不在本次重做权限模式、MCP 审批或 Hook `command` 执行器

## 16. 已确认的选择

清单已按推荐勾选：

1. **对齐原则。** 按本仓库收口。In-process Team 本体按文档做；tmux / iTerm2 不做；目录用 `.microcode/`；普通 SubAgent 路径保持现状。
2. **执行后端。** 只实现 In-process。不检测、不回退、不启动 tmux 或 iTerm2。
3. **团队工具。** 新增 `TeamCreate`、`TeamDelete`、`SendMessage`。`Agent` 接受 `team_name`。未建团队就传 `team_name` 时失败。不带团队的 `Agent` 继续走现有路径。
4. **目录。** 团队目录放在当前工作区 `.microcode/teams/<team>/`。配置、共享任务、邮箱、transcript 分文件保存。
5. **`Task*`。** 没有活动团队时保持规格 11 语义。有活动团队时，Lead 和队员的 `Task*` 改走共享任务。普通 SubAgent 继续不能调用 `Task*` 和 `SendMessage`。
6. **队员 Worktree。** 队员默认建树。普通 `Agent` 仍要显式 isolation。团队树不走 `agent-` 加 8 位 hex 的过期清理。
7. **队员边界。** 不能 spawn 其他队员，继续不能调用 `Agent`，不能开后台子 Agent。Lead 进程退出后队员一起停止。
8. **邮箱。** 实现文件邮箱、主循环、transcript 续写，以及 Lead 的 `<team-notification>`。
9. **删除和 `--once`。** 合并不做内置工具。活跃队员存在时不能删团队。未合并改动默认拒绝删除。`--once` 等到本轮队员空闲或失败并注入通知后再退出。
10. **Coordinator Mode。** 第一期实现，默认关闭。Lead 保留只读检索和 `Bash`，去掉写文件工具。
11. **现有边界。** plan-only / `read`、审批、Skill `fork`、Hook `agent`、三端同类结果、网页主仓库三栏都保持。

清单没有收口的事项已由规格 14 第 1 轮澄清问题确认：

1. 已有活动团队时，`name` 非空即 spawn 队员，不必再传 `team_name`。不带 `name` 的 `Agent` 仍走普通路径。
2. 有活动团队时，`Task*` 只表示共享任务。后台子 Agent 结果继续只靠 `<task-notification>`。
3. `TeamDelete` 增加可选 `discard`，默认拒绝删除未合并改动。
4. 非 Git 仓库可以 `TeamCreate`，但不能 spawn 队员。
5. Coordinator Mode 仅由 `MICROCODE_COORDINATOR_MODE` 打开。
6. 第一期实现 `plan_mode_required`。
7. `TeamCreate` / `TeamDelete` 始终可见；`SendMessage` 只在有活动团队时对 Lead 可见。

## 17. 建议落地顺序

1. 团队模型、目录、邮箱和共享任务
2. `TeamCreate` / `TeamDelete` / `SendMessage`
3. In-process spawn、主循环、空闲和 transcript 续写
4. `Agent` 的 `team_name` 分发，以及队员默认 Worktree
5. plan-only、`read`、审批、三端和双引擎
6. 如确认要做，再加 Coordinator Mode

验收时至少覆盖：未建团队时 `team_name` 失败；建团队后两个队员能并行改不同文件且主仓库不动；队员能 `SendMessage` 给另一队员；共享任务的 `blocked_by` 能在列表里看到；队员空闲后 Lead 能续写；活跃队员存在时不能删除团队；普通不带团队的 `Agent` 调用仍走原来的 SubAgent 路径。
