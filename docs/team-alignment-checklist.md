# 多 Agent Team 对照清单

请直接在本文件中勾选。保存后告诉我即可。

对照文档是 [理论学习：多 Agent 团队协作](https://my.feishu.cn/wiki/RgqpwBxBKiRvTQk5KVRcNPlWnnb) 和 [Python源码解析：多 Agent 团队协作](https://my.feishu.cn/wiki/RGAIw0b3iid7Nnk12Rhc7zhvn8g)。设计说明见 `docs/team-system-design.md`。

你已确认：执行后端只实现 In-process；tmux 和 iTerm2 先不做。下面按文档条目列出，并补上 MicroCode 已有、文档没写的行为。未勾选的项本次不做。

规格 11 / 12 当时明确不做 `team_name` / `SendMessage`。这次若勾选团队路径，由后续规格取代那两处约定。普通 SubAgent、Worktree、审批、plan-only 和三端入口不重开，只在团队路径上补边界。

## 填写结果

已按你的勾选收口。原则选 **(C)**。第 2 到第 11 题都选了推荐项。

冲突项按 (C) 改：只实现 In-process；新增 `TeamCreate` / `TeamDelete` / `SendMessage`；`Agent` 接受 `team_name`；团队目录放在工作区 `.microcode/teams/`；有活动团队时 `Task*` 改走共享任务；队员默认进入自己的 Worktree；队员继续不能调用 `Agent`；实现邮箱、空闲续写和 transcript；第一期实现默认关闭的 Coordinator Mode，Lead 保留只读检索和 `Bash`。

同时保留清单已勾选的现有行为：不带团队的 `Agent` 仍走定义式 / Fork / Worktree；没有活动团队时 `Task*` 仍表示后台子 Agent 任务；普通 SubAgent 继续不能调用 `Task*` 和 `SendMessage`；普通 `Agent` 仍要显式 isolation；plan-only / `read`、审批、Skill `fork`、Hook `agent`、三端和网页主仓库三栏继续有效。合并不做内置工具，Lead 用现有 `Bash`。

清单没有收口、但会改变规格写法的事项，放到 `docs/specs/14-spec-team-system/14-questions-1-team-system.md`。

## 1. 对齐原则

当前 `Agent` 只要带 `team_name` 就失败。主会话的 `Task*` 只管理后台子 Agent 任务。没有 `TeamCreate`、`TeamDelete`、`SendMessage`，也没有队员邮箱和共享任务依赖。

- [ ] (A) 只补最小缺口：放开 `team_name`，队员仍按一次性后台子 Agent 跑，不做邮箱和共享任务
- [ ] (B) 以文档为准。冲突项改成文档写法，包括独立团队工具、共享任务、`SendMessage`、空闲续写和 Coordinator Mode
- [x] (C) 按本仓库收口：In-process Team 本体按文档做；tmux / iTerm2 不做；目录用 `.microcode/`；普通 SubAgent 路径保持现状
- [ ] (D) 其他（请说明）

**推荐：** (C)

## 2. 执行后端

理论和源码都支持 tmux、iTerm2、in-process。源码默认 `detect_backend` 直接返回 in-process。你已要求本次只做 In-process。

- [x] 2.1 只实现 In-process。不检测、不回退、不启动 tmux 或 iTerm2
- [ ] 2.2 仍按文档自动检测 Pane 后端，检测失败再落到 In-process
- [ ] 2.3 其他（请说明）

**推荐：** 2.1

## 3. 团队工具和 `Agent` 参数

文档用独立的 `TeamCreate` / `TeamDelete` 管理生命周期，用 `Agent` 的 `team_name` 和 `name` spawn 队员。当前没有前两个工具，`team_name` 直接失败。

- [x] 3.1 新增 `TeamCreate`、`TeamDelete`、`SendMessage`
- [x] 3.2 `Agent` 接受 `team_name`。已建团队且 `name` 非空时 spawn 队员
- [x] 3.3 未建团队就传 `team_name` 时明确失败，并提示先 `TeamCreate`
- [x] 3.4 不带团队的 `Agent` 继续走现有定义式 / Fork / Worktree 路径
- [ ] 3.5 其他（请说明）

**推荐：** 3.1、3.2、3.3、3.4

## 4. 目录和持久化

文档把团队写到 `~/.mewcode/teams/{name}/`。本仓库约定继续用 `.microcode/`。

- [x] 4.1 团队目录放在当前工作区 `.microcode/teams/<team>/`
- [ ] 4.2 团队目录放在 `MICROCODE_HOME/teams/<team>/`
- [x] 4.3 配置、共享任务、邮箱、transcript 分文件保存
- [ ] 4.4 其他（请说明）

**推荐：** 4.1、4.3

## 5. 共享任务和现有 `Task*`

文档里队员用 `TaskCreate` / `TaskGet` / `TaskList` / `TaskUpdate` 管理共享任务，并支持 `addBlocks` / `addBlockedBy`。本仓库这四个工具已经存在，但表示后台子 Agent 任务，且子 Agent 不能调用。

- [x] 5.1 没有活动团队时，`Task*` 保持规格 11 的后台任务语义
- [x] 5.2 有活动团队时，Lead 和队员的 `Task*` 改走团队共享任务，并支持依赖字段
- [ ] 5.3 另做一套团队任务工具，现有 `Task*` 完全不动
- [x] 5.4 普通 SubAgent 继续不能调用 `Task*` 和 `SendMessage`
- [ ] 5.5 其他（请说明）

**推荐：** 5.1、5.2、5.4

## 6. 队员 Worktree

文档规定每个队员自动进入 `team-{teamName}/{name}` 这棵 Worktree。规格 12 里普通子 Agent 只有显式 `isolation: worktree` 才隔离。slug 已允许 `/`。

- [x] 6.1 队员默认创建并进入自己的 Worktree
- [ ] 6.2 队员也要显式 `isolation: worktree` 才隔离
- [x] 6.3 普通不带团队的 `Agent` 继续保持现在的显式 isolation
- [x] 6.4 团队 Worktree 不走 `agent-` 加 8 位 hex 的过期清理
- [ ] 6.5 其他（请说明）

**推荐：** 6.1、6.3、6.4

## 7. In-process 队员边界

文档允许 In-process 队员调用 `Agent` 开同步子 Agent，但禁止后台子 Agent，也禁止再 spawn 队员。本仓库现在禁止子 Agent 再开 `Agent`。

- [x] 7.1 队员不能 spawn 其他队员
- [x] 7.2 队员继续不能调用 `Agent`
- [ ] 7.3 队员可以调用 `Agent`，但只能同步执行，且不能带 `team_name`
- [x] 7.4 队员不能开后台子 Agent
- [x] 7.5 Lead 进程退出后，In-process 队员一起停止
- [ ] 7.6 其他（请说明）

**推荐：** 7.1、7.2、7.4、7.5

## 8. 邮箱、空闲和续写

文档用文件邮箱加锁。In-process 队员每轮先读邮件，结束后发 idle 通知，再轮询等待续写。Lead 把邮箱内容收成通知。

- [x] 8.1 实现文件邮箱、文件锁、单播和广播
- [x] 8.2 队员主循环：读邮件、跑一轮、空闲通知、等待续写或关闭
- [x] 8.3 队员对话写入 transcript，停止后可由 `SendMessage` 恢复
- [x] 8.4 Lead 在下一轮模型请求前注入 `<team-notification>`
- [ ] 8.5 其他（请说明）

**推荐：** 8.1、8.2、8.3、8.4

## 9. 删除、合并和 `--once`

文档由 Lead 用 git 合并各队员分支，没有内置 merge 工具。规格 12 也是合并不做内置工具。CLI `--once` 现在会等待已启动的后台子 Agent。

- [x] 9.1 收敛阶段由 Lead 用现有 `Bash` 合并，不新增 merge 工具
- [x] 9.2 仍有活跃队员时，`TeamDelete` 失败
- [x] 9.3 队员已空闲但 Worktree 仍有未合并改动时，默认拒绝删除并返回保留路径
- [x] 9.4 `--once` 在本轮创建了团队或 spawn 了队员时，等到这些队员空闲或失败并注入通知后再退出
- [ ] 9.5 其他（请说明）

**推荐：** 9.1、9.2、9.3、9.4

## 10. Coordinator Mode

理论白名单保留读文件和 `Bash`。源码白名单更窄。该模式默认关闭，且依赖功能开关和环境变量。

- [x] 10.1 第一期实现 Coordinator Mode，默认关闭
- [ ] 10.2 第一期不做 Coordinator Mode，只把开关位置留到后续
- [x] 10.3 若实现，Lead 保留只读检索和 `Bash`，去掉写文件工具
- [ ] 10.4 若实现，按源码把 Lead 收窄到几乎只剩调度工具
- [ ] 10.5 其他（请说明）

**推荐：** 10.1、10.3

## 11. 现有边界

文档没有写这些本仓库已有行为：plan-only、`read`、审批、Hook、Skill `fork`、普通 Worktree 子 Agent、三端共用、规格 13 的 `Bash`。

- [x] 11.1 plan-only 和 `read` 下不能建团队，也不能 spawn 可写队员
- [x] 11.2 队员改文件和跑命令继续走现有审批、黑名单和 deny
- [x] 11.3 Skill `fork` 和 Hook `agent` 不自动建团队，也不变成队员
- [x] 11.4 CLI、TUI、网页，以及图路径和 loop 路径，对同一条团队调用给出同类结果
- [x] 11.5 网页继续显示主仓库三栏
- [ ] 11.6 其他（请说明）

**推荐：** 11.1、11.2、11.3、11.4、11.5
