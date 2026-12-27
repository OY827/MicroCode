# 14-spec-team-system.md

## Introduction/Overview

规格 11 让主 Agent 把一次性任务交给子 Agent，规格 12 让需要隔离的子 Agent 进入独立 Worktree。这两层仍是星型结构：子 Agent 之间看不见彼此，协作信息只能经主 Agent 中转。对照文档在 SubAgent 和 Worktree 之上引入 Agent Team：多个队员并行工作，用共享任务列表和点对点消息自己协调。本功能按已确认的 `docs/team-alignment-checklist.md`、`docs/team-system-design.md` 和第 1 轮澄清问题，给 MicroCode 补上 In-process 团队。规格 11 / 12 里“传入 `team_name` 失败、不做 `SendMessage`”由本规格取代。tmux、iTerm2、内置 merge 和普通 SubAgent 路径不重开。目录继续用 `.microcode/`，不引入 `.mewcode/`。

## Goals

- 新增独立 `microcode/teams/`，提供团队配置、共享任务、文件邮箱、名字注册、In-process 启动、空闲续写和 transcript。
- 主会话始终能调用 `TeamCreate` 和 `TeamDelete`。有活动团队后，Lead 才能看到 `SendMessage`。`Agent` 在已建团队且 `name` 非空时 spawn 队员。
- 队员在当前进程后台运行，默认进入自己的 Worktree，通过共享 `Task*` 和 `SendMessage` 协作。普通不带团队的 `Agent` 仍走现有定义式、Fork 和显式 isolation。
- 有活动团队时，Lead 和队员的 `Task*` 只表示共享任务。没有活动团队时，这四个工具仍表示规格 11 的后台子 Agent 任务。
- Coordinator Mode 第一期实现，默认关闭。只有 `MICROCODE_COORDINATOR_MODE` 为真时，`TeamCreate` 才收窄 Lead 工具表。
- CLI、TUI、网页，以及图路径和 loop 路径，对同一条团队调用给出同类结果。

## User Stories

- **作为使用 MicroCode 改代码的人**，我想让多个队员同时改互不依赖的模块，这样不必等一个子 Agent 结束后再派下一个。
- **作为需要队员互相通气的人**，我想让一个队员直接把接口变更发给另一个队员，这样不必把所有中间发现都绕回主对话。
- **作为 review 队员成果的人**，我想在未合并改动还在时默认留住各队员的 Worktree，这样我可以先看分支再决定是否合并或丢弃。
- **作为使用 Plan 模式的人**，我想让 plan-only 继续拦住建团队和可写队员，这样规划阶段不会因为团队路径改仓库。
- **作为维护 MicroCode 的工程师**，我想保留普通 SubAgent、审批、Skill `fork`、Hook `agent` 和三端入口，这样这次只加团队协作，不重做已验收子系统。

## Demoable Units of Work

### Unit 1: 团队模块、目录和生命周期工具

**Purpose:** 把团队收进独立模块。能创建和删除团队，并把配置、任务、邮箱和对话记录落到工作区目录。

**Functional Requirements:**

- 系统应新增 `microcode/teams/`，至少拆出模型、管理器、共享任务、邮箱、名字注册、In-process 启动、transcript 和 Coordinator 过滤。`Agent` 执行器只在团队路径上调用该模块。
- 团队目录应位于当前工作区 `.microcode/teams/<team>/`。其中至少包含 `config.json`、`tasks.json`、`mailbox/` 和 `transcripts/`。不写 `~/.mewcode/teams/`，也不改用 `MICROCODE_HOME/teams/`。
- `.gitignore` 应继续忽略 `.microcode/*`。团队目录默认不入库。
- 主会话工具表应始终注册 `TeamCreate` 和 `TeamDelete`。这两个工具不走 `Agent` 那套延迟加载。
- `TeamCreate` 的必填参数是 `team_name`。可选参数是 `description` 和 `agent_type`。创建成功后写入配置、空任务表和邮箱目录，并把当前主 Agent 登记为 Lead。同一会话同一时刻只保留一个活动团队。当前会话已有活动团队时，再次 `TeamCreate` 应失败，并说明已有活动团队。
- 磁盘上已有同名团队目录、且当前会话没有活动团队时，系统应自动在名称后追加数字后缀，再创建新团队。不把上一次进程留下的团队目录恢复成当前活动团队。
- 进程退出后，In-process 队员停止。下次启动不自动恢复活动团队。上次留下的队员 Worktree 按规格 12 的保留规则留在磁盘上，启动时不把团队树当成 `agent-` 临时树清掉。
- 非 Git 仓库仍允许 `TeamCreate` 成功。
- 没有活动团队时调用 `TeamDelete` 应明确失败。有活动团队时，`TeamDelete` 的 `team_name` 可省略，省略则删除当前活动团队。传入的 `team_name` 与当前活动团队不一致时失败。
- `TeamDelete` 增加可选参数 `discard`，默认 `false`。仍有活跃队员时拒绝删除。队员都已空闲，但任一队员 Worktree 仍有未合并改动或未提交修改时，默认拒绝删除，并返回保留路径。只有 `discard=true` 才删除这些 Worktree 和团队目录。
- `TeamDelete` 成功后，注销队员名字，停止 In-process 队员，删除邮箱和团队目录。若当时处于 Coordinator Mode，恢复 Lead 原来的工具表。没有活动团队后，`Task*` 回到规格 11 的后台子 Agent 任务语义，Lead 工具表也不再出现 `SendMessage`。
- 团队名和队员名应做与 Worktree slug 同类的安全校验，不能借路径分隔或 `..` 逃出团队目录或 Worktree 根。同一活动团队内，队员名不能重复。

**Proof Artifacts:**

- Test: `TeamCreate` 后，临时工作区出现 `.microcode/teams/<team>/config.json` 和 `tasks.json`。同一会话再次 `TeamCreate` 失败，并说明已有活动团队。
- Test: 先结束会话留下同名团队目录，再启动后 `TeamCreate` 同名，得到带数字后缀的新团队名，且旧目录不会自动变成活动团队。
- Test: 没有活动团队时 `TeamDelete` 失败。有活跃队员时 `TeamDelete` 失败。
- Test: 队员空闲且 Worktree 有未合并改动时，默认 `TeamDelete` 失败并返回保留路径；`discard=true` 后团队目录和对应 Worktree 被删除。
- Test: 非 Git 临时目录里 `TeamCreate` 成功。

### Unit 2: 共享任务、邮箱和 `SendMessage`

**Purpose:** 有活动团队时，Lead 和队员用同一张共享任务表和文件邮箱协作。没有团队时，旧的后台任务工具语义不变。

**Functional Requirements:**

- 没有活动团队时，`TaskList`、`TaskGet`、`TaskCreate`、`TaskUpdate` 继续表示规格 11 的后台子 Agent 任务。
- 有活动团队时，Lead 和队员调用的这四个工具只读写该团队的共享任务，不再返回后台子 Agent 任务。后台子 Agent 结果继续只靠现有 `<task-notification>` 回到主对话。
- 共享任务至少包含 id、标题、状态、负责人和依赖。状态至少包括 `pending`、`in_progress`、`completed`、`blocked`。`TaskUpdate` 应接受 `addBlocks` 和 `addBlockedBy`，按追加和去重更新，不整表替换。
- 队员通过 `TaskList` 自己认领任务。系统不把任务强制分配给某个队员。
- `SendMessage` 只在已有活动团队时对 Lead 可见。队员工具表始终注入 `SendMessage`。没有活动团队时，主会话工具表不出现 `SendMessage`。
- `SendMessage` 的必填参数是 `to` 和 `message`。纯文本消息必须带 `summary`。`to` 可以是队员名、agent id、Lead，或 `*` 表示广播。名字通过注册表解析；解析不到则失败。
- 结构化消息至少支持 `shutdown_request`、`shutdown_response` 和 `plan_approval_response`。`plan_approval_response` 只有 Lead 可以发。`shutdown_response` 只能发给 Lead。Lead 可以向队员发送 `shutdown_request`。
- 每个收件人一个 JSON 邮箱文件。Lead 邮箱使用固定收件人标识；实现可选用 `lead` 或 Lead 的 agent id，只要 `SendMessage` 能把消息送到 Lead。写入前用独占锁文件；抢锁失败则按 5 到 100 毫秒随机退避，最多 10 次。超过 10 秒的锁视为过期并清除。拿到锁后整文件读写，消费时把未读标成已读。
- `*` 广播写给除发送者以外的全体队员，不自动写入 Lead 邮箱。要通知 Lead，必须显式把 `to` 设为 Lead。队员之间的消息不自动灌进 Lead 对话，除非收件人就是 Lead。
- Lead 不打断正在执行的工具。下一次模型请求前，消费 Lead 邮箱并注入 `<team-notification>`。该通知和现有 `<task-notification>` 分开。
- 普通 SubAgent 继续不能调用 `Task*` 和 `SendMessage`。

**Proof Artifacts:**

- Test: 没有活动团队时，`TaskCreate` 仍生成后台子 Agent 任务记录。`TeamCreate` 之后，`TaskCreate` 写入共享任务，`TaskUpdate` 加上 `addBlockedBy` 后，`TaskList` 能看到该依赖。
- Test: 没有活动团队时，主会话工具表不含 `SendMessage`。`TeamCreate` 之后含 `SendMessage`。
- Test: 纯文本 `SendMessage` 缺少 `summary` 时失败。`to` 指向不存在的名字时失败。
- Test: Lead 邮箱有未读消息时，下一轮模型请求前对话中出现 `<team-notification>`。队员 A 广播给全体队员后，Lead 对话不因这次广播自动出现该内容，队员 B 的下一轮能看到它。

### Unit 3: In-process 队员、Worktree、空闲续写和计划审批

**Purpose:** 已建团队后能拉起队员。队员在独立 Worktree 里跑，做完可以空闲，之后还能被续写。需要时，队员改文件前先把计划交给 Lead。

**Functional Requirements:**

- 执行后端只实现 In-process。不检测、不回退、不启动 tmux 或 iTerm2。`backendType` 恒为 `in-process`。
- `Agent` 继续接受可选 `team_name`。未建团队就传 `team_name` 时明确失败，并提示先 `TeamCreate`。
- 当前会话已有活动团队时，只要 `Agent` 的 `name` 非空，就视为 spawn 队员，不必再传 `team_name`。若同时传入 `team_name`，必须与当前活动团队一致，否则失败。
- 不带 `name` 的 `Agent` 调用仍走普通 SubAgent / Fork。不带团队、也不带上述队员条件的调用，继续保持规格 11 / 12 的行为。
- spawn 队员时，有 `subagent_type` 走定义式，从空白对话开始；留空走 Fork，继承 Lead 对话。队员立即在后台启动，Lead 拿回队员 id 和名字，不等待队员跑完。
- 非 Git 仓库不能 spawn 队员，明确失败。失败点和规格 12 的 Worktree 创建失败同类。
- 队员默认创建并进入自己的 Worktree，slug 为 `team-<team>/<name>`。展平后的目录名把 `/` 换成 `+`。普通不带团队的 `Agent` 仍只有显式 `isolation: worktree` 才隔离。
- 团队 Worktree 不走 `agent-` 加 8 位 hex 的过期清理。
- 队员工具 cwd 是该 Worktree 路径。权限、Hook、Agent 定义、团队配置和共享任务仍读主仓库。队员不能读写自己的 Worktree 根以外的路径。主仓库同名文件保持原样。主会话 `/undo` 不恢复队员 Worktree 内文件。
- 队员在当前进程后台运行，不新开 CLI 进程，不 `chdir`。Lead 进程退出后，In-process 队员一起停止。
- 队员不能 spawn 其他队员，继续不能调用 `Agent`，也不能开后台子 Agent。
- 队员工具表注入 `TaskCreate`、`TaskGet`、`TaskList`、`TaskUpdate`、`SendMessage`。继续禁止 `TeamCreate`、`TeamDelete` 和 `ask_user`。Explore / Plan 这类只读定义被 spawn 成队员后，仍保持只读。
- 队员系统提示追加短附录，至少说明：纯文本回复队友看不见，必须用 `SendMessage`；用户主要和 Lead 交互；工作在自己的 Worktree 里。
- 队员主循环每轮开始先消费未读邮件并注入提醒，然后跑一轮。模型不再调用工具后，把该队员标为空闲，并向 Lead 邮箱写入 idle 通知，再等待续写或关闭。等待间隔为 500 毫秒。
- 队员对话写入 `transcripts/<agent_id>.json`。队员空闲时，`SendMessage` 把新消息当作下一轮输入，并带着原对话继续跑。队员已停止后，`SendMessage` 指向该队员时应从 transcript 恢复，再把新消息当作下一轮输入。恢复失败则明确报错。队员因关闭而终止后，从花名册移除，不留墓碑。
- spawn 队员时可传 `plan_mode_required`。为真时，该队员在 Lead 发出批准的 `plan_approval_response` 之前，不能改文件，也不能跑非只读命令。获批后，仍继续走现有用户审批、黑名单和 deny。主会话 plan-only 规则不变。
- 队员改文件和跑非白名单命令，继续走现有审批。审批请求回到 Lead 这一侧的用户。
- `read` 模式下不能 spawn 可写队员。

**Proof Artifacts:**

- Test: 未建团队时传入 `team_name` 失败。`TeamCreate` 之后，只传非空 `name` 的 `Agent` 调用会 spawn 队员；不带 `name` 的 `Agent` 调用仍走普通 SubAgent。
- Test: 非 Git 目录 spawn 队员失败，且不创建 Worktree。
- Test: Git 仓库中两个队员并行改不同文件，主仓库同名文件保持原样。队员工具读到的是该队员 Worktree 内文件。
- Test: 队员不能调用 `Agent`，也不能调用 `TeamCreate`。同一团队内重复队员名失败。
- Test: 队员 A `SendMessage` 给队员 B 后，B 的下一轮能看到该消息。
- Test: 队员空闲后，Lead 再 `SendMessage` 给它，该队员带着原对话继续跑。队员停止后再次 `SendMessage`，系统从 transcript 恢复该队员。
- Test: `plan_mode_required=true` 的队员在获批前写文件失败；Lead 批准后，写文件重新进入现有用户审批。

### Unit 4: Coordinator Mode、plan-only、收尾和三端接入

**Purpose:** 可选地让 Lead 只做调度。plan-only、`--once`、合并和三端入口按已确认边界收口。

**Functional Requirements:**

- Coordinator Mode 默认关闭。只有环境变量 `MICROCODE_COORDINATOR_MODE` 为真时，`TeamCreate` 才让 Lead 进入该模式。进程内不另做配置文件开关，也不新增 `/coordinator` 命令。
- 进入 Coordinator Mode 后，Lead 工具表去掉写文件类工具，至少去掉 `write_file`、`edit_file`、`patch_file`、`batch_copy`、`batch_move`、`batch_delete`。保留 `Agent`、`TeamCreate`、`TeamDelete`、`SendMessage`、团队 `Task*`、只读检索工具和 `Bash`。只读检索至少包括 `list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`、`ToolSearch`。
- 进入 Coordinator Mode 后，系统应注入四阶段提示：Research、Synthesis、Implementation、Verification。Synthesis 要求 Lead 自己写出带路径和改法的指令，不能把理解再转包给队员。
- `TeamDelete` 成功后，若先前进入了 Coordinator Mode，Lead 工具表恢复为进入前的完整集合。
- plan-only 和 `read` 下都不能 `TeamCreate`。plan-only 下不能 spawn 可写队员。
- 收敛阶段由 Lead 用现有 `Bash` 合并各队员分支。不新增 merge 工具。冲突无法可靠解决时，应中止合并并报告用户。
- CLI `--once` 在本轮创建了团队或 spawn 了队员时，应等到这些队员空闲或失败，并把 Lead 邮箱通知注入后再退出。等待方式与现有 `--once` 等待后台子 Agent 相同：等到目标停稳，不另做一套用户可见超时开关。队员空闲即可视为本轮停稳，不要求先 `TeamDelete`。
- CLI、TUI、网页对同一条 `TeamCreate`、队员 spawn 和 `SendMessage` 应给出同类结果。图路径和 loop 路径都接入团队工具、共享任务、邮箱通知和 In-process 队员。队员内部继续固定走图路径。
- Skill `fork` 和 Hook `agent` 不自动建团队，也不变成队员。
- 网页继续显示主仓库三栏，不把文件树切到队员 Worktree。
- `README.md` 应说明团队目录、`TeamCreate` / `TeamDelete` / `SendMessage`、队员默认 Worktree、`discard`、`--once` 等待，以及 `MICROCODE_COORDINATOR_MODE`。`docs/design.md` 应补一句：团队队员改的是各自 Worktree；普通 `Agent` 路径不变。
- 现有审批、取消、MCP、plan-only、Skill `fork`、Hook、规格 07 压缩、规格 11 子 Agent、规格 12 Worktree 和规格 13 `Bash`，不因团队路径而放宽写文件或其他工具的边界。

**Proof Artifacts:**

- Test: 未设置 `MICROCODE_COORDINATOR_MODE` 时，`TeamCreate` 后 Lead 仍能看到写文件工具。设置该变量为真后，`TeamCreate` 使 Lead 看不到 `write_file`，但仍能看到 `read_file` 和 `Bash`。
- Test: plan-only 下 `TeamCreate` 失败。`read` 下 `TeamCreate` 失败。
- Test: Skill `fork` 和 Hook `agent` 启动后，工作区不出现新的团队目录。
- Test: 图路径和 loop 路径对同一条队员 spawn，主仓库文件都不被改，返回结果都含队员名。
- CLI: 临时 Git 仓库中，`--mock --once --yes` 能完成 `TeamCreate`、spawn 一名队员，并在队员空闲后退出。过程里出现 `TeamCreate` 和队员名，主仓库目标文件保持原样。

## Non-Goals (Out of Scope)

1. **不做 tmux 后端。**
2. **不做 iTerm2 后端。**
3. **不做 Pane 唤醒、`tmux send-keys` 或独立 CLI 队员进程。**
4. **不引入 `.mewcode/`。**
5. **不把网页文件树切到队员 Worktree，也不改三栏布局。**
6. **不做内置 merge / cherry-pick 工具。**
7. **不让 Skill `fork` 和 Hook `agent` 自动建团队或变成队员。**
8. **不改普通 SubAgent 的星型通信，也不让普通 SubAgent 调用 `Task*` 或 `SendMessage`。**
9. **不让队员再调用 `Agent`。**
10. **不新增 `/coordinator` 命令，也不在进程内做 Coordinator 配置文件开关。**
11. **不在下次启动时自动恢复上次的活动团队。**
12. **不重开权限模式、MCP 审批或 Hook `command` 执行器。**
13. **不回写历史规格 01 到 13 的验收记录。**

## Design Considerations

- 建团队失败、非 Git 仓库、名字非法、邮箱解析失败和 `TeamDelete` 拒绝的具体措辞可以由实现选择，只要用户能看出原因和下一步。
- `<team-notification>` 的内部句子可以由实现选择，但必须能区分来信、idle 和发送者。
- 队员附录保持短文本，不把成员名单和工具用法写进去。
- 用户可见的工具说明可以继续使用现有英文风格，只要信息完整。
- 网页可以先只在工具结果和通知文本里显示队员进度，不做单独的团队面板。
- `TeamCreate` 本身不改工作区文件，不走写文件审批。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。loop 路径也要接到同一套团队工具和队员执行。
- 测试继续不联网、不调用真实模型。团队证明使用临时目录；涉及队员 Worktree 的证明使用临时 Git 仓库，并配置本地 `user.name` / `user.email`。
- 用户级目录继续用 `MICROCODE_HOME` 指到临时目录。
- 用户可见的 SDD 说明和本规格使用中文。代码标识符、命令和路径保持现有形式。
- 不新增第三方依赖。Git 操作和文件锁使用现有子进程与文件系统方式。
- 规格 11 / 12 中与“拒绝 `team_name`”相关的测试和说明，实现时一并改到本规格。历史规格正文不回写。

## Technical Considerations

- 团队状态按工作区分开。管理器、邮箱锁和 In-process 句柄使用现有线程模型，不把主循环改成 asyncio 服务。
- 工具 cwd 与控制面根目录继续分开传递。队员改文件进 Worktree，读团队配置和权限仍走主仓库。
- 有活动团队时切换 `Task*` 语义，必须在 Lead 和队员两侧同时生效，避免一边写共享任务、一边仍列出后台子 Agent。
- `SendMessage` 的可见性随活动团队变化。`TeamCreate` 成功后，后续工具列表要对 Lead 露出 `SendMessage`；`TeamDelete` 成功后收回。
- 队员空闲不等于进程退出。In-process 句柄要能在收到续写消息后继续跑，也要能在 Lead 退出或 `shutdown_request` 后停止。
- `--once` 等待队员空闲，是因为队员完成后还会留在团队里等续写。只等“线程结束”会让 `--once` 提前退出，或反过来永远等不到线程退出。
- Coordinator Mode 只在 `TeamCreate` 时根据环境变量决定。中途改环境变量不要求热切换当前已创建团队。
- 收敛合并不走新的 git 工具动作，继续用规格 13 的 `Bash`。
- 邮箱锁和 Worktree 路径大小写继续按现有 Windows 测试做法处理。

## Security Considerations

- 团队名和队员名校验防止路径遍历。团队文件只能落在该团队目录内。队员 Worktree 必须落在 `.microcode/worktrees/` 内。
- 队员工具不能读写当前 Worktree 根以外的路径，包括主仓库绝对路径。
- 不默认复制 `.env`。队员 Worktree 的创建后设置继续遵守规格 12。
- `discard` 默认为假。未合并改动不得被默认删除。
- 邮箱锁失败或配置损坏时失败关闭，不把半写入的消息当成已投递。
- plan-only、`read`、deny、黑名单和用户审批继续约束队员。`plan_mode_required` 只增加 Lead 计划审批，不替代用户审批。
- Coordinator Mode 去掉 Lead 的写文件工具，但不放宽队员自己的审批和路径限制。
- 证明使用临时目录、临时 Git 仓库、`--mock` 和本地 pytest，不读取或写入真实密钥。

## Success Metrics

1. **生命周期可演示：** 能创建团队，能 spawn 队员，活跃时不能删除，空闲且无未合并改动或显式 `discard=true` 后能删除。
2. **协作可演示：** 有活动团队时共享任务能记录依赖；队员能互相 `SendMessage`；Lead 能在下一轮看到 `<team-notification>`。
3. **隔离仍在：** 两个队员并行改文件时主仓库不动；非 Git 仓库不能 spawn 队员。
4. **旧路径仍在：** 不带 `name` 的 `Agent`、无团队时的 `Task*`、plan-only、Skill `fork`、Hook `agent` 和三端入口继续按原边界工作。
5. **Coordinator 默认关闭：** 未设环境变量时 Lead 工具表不变；打开后写文件工具从 Lead 工具表消失，只读检索和 `Bash` 仍在。
6. **三端和双引擎一致：** CLI、TUI、网页，以及图路径和 loop 路径，对同一条团队调用给出同类结果。

## Open Questions

1. 建团队失败、非 Git 仓库、名字非法、邮箱解析失败和 `TeamDelete` 拒绝的具体措辞可以由实现选择，只要信息完整。
2. `<team-notification>` 和队员附录的内部句子可以由实现选择，但必须包含本规格列出的信息。Lead 邮箱文件名用 `lead` 还是 Lead 的 agent id，可以由实现选择。
3. `--once` 等待队员空闲时，沿用现有后台等待的轮询方式；若实现需要内部上限，必须在失败信息里说明仍有队员未空闲。
4. 上次进程留下、且当前没有活动团队的旧团队目录，第一期不自动清理。用户可用现有文件工具或 `Bash` 自行处理。
