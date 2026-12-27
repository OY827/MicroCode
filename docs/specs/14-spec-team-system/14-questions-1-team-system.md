# 14 澄清问题第 1 轮 - 多 Agent Team

请直接在本文件中回答下面每一题（勾选一项或多项，或在题目下补充说明）。保存后告诉我即可继续写规格。

对照文档是 [理论学习：多 Agent 团队协作](https://my.feishu.cn/wiki/RgqpwBxBKiRvTQk5KVRcNPlWnnb) 和 [Python源码解析：多 Agent 团队协作](https://my.feishu.cn/wiki/RGAIw0b3iid7Nnk12Rhc7zhvn8g)。你已在 `docs/team-alignment-checklist.md` 确认原则 **(C)**：只实现 In-process；新增团队工具和 `SendMessage`；团队目录用 `.microcode/teams/`；有活动团队时 `Task`* 改走共享任务；队员默认 Worktree；队员继续不能调用 `Agent`；实现空闲续写；第一期做默认关闭的 Coordinator Mode。下面几题是清单没有收口、但会改变规格写法的事项。

## 1. Lead 已建团队后，省略 `team_name` 怎么处理

清单 `3.2` 写了：已建团队且 `name` 非空时 spawn 队员。文档还允许省略 `team_name`，改用当前团队上下文。本仓库 `Agent` 现在已有可选 `name`，普通 Fork 也会用到它。

- [x] (A) 当前会话已有活动团队时，只要 `name` 非空，就视为 spawn 队员，不必再传 `team_name`。不带 `name` 的 `Agent` 调用仍走普通 SubAgent / Fork
- [ ] (B) spawn 队员必须同时传 `team_name` 和 `name`。省略 `team_name` 时，即使已建团队，也继续走普通 SubAgent / Fork
- [ ] (C) 当前会话已有活动团队时，所有 `Agent` 调用都进入团队路径。普通 SubAgent 要先 `TeamDelete`
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 对得上文档的当前团队上下文，也保住“不带团队的 `Agent` 继续走现有路径”：没有 `name` 就不会误进团队。
- `(B)` 更不容易误判，但模型每次都要重复团队名，和文档的省略写法不一致。
- `(C)` 会让建团队后无法再开普通 Explore / Fork，超出这次只补团队路径的范围。

## 2. 活动团队期间，后台子 Agent 任务还怎么查

清单 `5.2` 规定：有活动团队时，Lead 和队员的 `Task*` 改走共享任务。主会话现在用同一组 `Task*` 查看后台子 Agent。两边同时存在时，Lead 会暂时查不到后台任务表。

- [x] (A) 有活动团队时，`Task*` 只表示共享任务。后台子 Agent 结果继续只靠现有 `<task-notification>` 回到主对话
- [ ] (B) 有活动团队时，`Task*` 同时返回共享任务和后台子 Agent 任务，并在结果里标明种类
- [ ] (C) 另加参数区分两张表。不传参数时仍查后台子 Agent 任务
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 和清单勾选一致，工具语义一次只做一件事，证明也好写。
- `(B)` 一张列表混两种对象，状态字段和依赖字段会对不齐。
- `(C)` 能两头兼顾，但要改现有 `Task*` schema，普通主会话也会看到新参数。

## 3. `TeamDelete` 怎样明确要求丢弃未合并改动

清单 `9.3` 规定：队员已空闲但 Worktree 仍有未合并改动时，默认拒绝删除并返回保留路径。清单没有写怎样才算“明确要求丢弃”。

- [x] (A) `TeamDelete` 增加可选参数 `discard`。默认 `false`，有未合并改动就拒绝。只有 `discard=true` 才删除这些 Worktree 和团队目录
- [ ] (B) 不增加参数。有未合并改动就一律拒绝。要丢弃时由 Lead 先用 `Bash` 自行删树，再调用 `TeamDelete`
- [ ] (C) 有未合并改动时也直接删除团队目录和 Worktree，只在返回文本里列出被丢掉的分支
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 默认保住未 review 的分支，又给模型一个明确的丢弃入口，证明可以分别覆盖拒绝和丢弃。
- `(B)` 更不容易误删，但队员树的清理会散落到自由 `Bash`，和 `TeamDelete` 负责收尾不一致。
- `(C)` 收尾最省事，但和清单“默认拒绝删除”冲突。

## 4. 当前目录不是 Git 仓库时，能不能 spawn 队员

清单 `6.1` 规定队员默认创建 Worktree。规格 12 里，非 Git 仓库不能创建 Worktree。普通不带 isolation 的 `Agent` 在非 Git 目录仍可运行。

- [x] (A) 非 Git 仓库不能 spawn 队员，明确失败。`TeamCreate` 仍可成功，方便先建团队再发现环境不对
- [ ] (B) 非 Git 仓库不能 `TeamCreate`，团队从一开始就要求 Git 仓库
- [ ] (C) 非 Git 仓库仍可 spawn 队员，只是不建 Worktree，改文件落在主工作区
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 保住队员默认隔离，又让建团队本身不依赖 Git。失败点和规格 12 的 Worktree 失败一致。
- `(B)` 更早失败，但会让“先建团队、再发现不能隔离”和“团队工具是否可用”绑在一起。
- `(C)` 能在非 Git 目录演示通信，但并行改文件会重新互相覆盖，和清单的默认 Worktree 冲突。

## 5. Coordinator Mode 怎样打开

清单 `10.1` 规定第一期实现 Coordinator Mode，默认关闭。理论和源码用功能开关加环境变量双锁。本仓库已有 `MICROCODE_ENABLE_VERIFICATION_AGENT` 这种环境变量开关。

- [x] (A) 默认关闭。只有环境变量 `MICROCODE_COORDINATOR_MODE` 为真时，`TeamCreate` 才让 Lead 进入 Coordinator Mode。进程内不另做配置文件开关
- [ ] (B) 默认关闭。增加 `/coordinator on|off`，由用户在会话里切换；环境变量只作为启动默认值
- [ ] (C) `TeamCreate` 成功后一律进入 Coordinator Mode，不再提供关闭开关
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 默认不改变 Lead 现有工具表，打开方式也和本仓库其他功能开关一致。证明里设环境变量即可。
- `(B)` 更方便交互切换，但要给 CLI、TUI、网页各加一套命令，超出这次先把 Team 跑通的范围。
- `(C)` 实现简单，但会让每次建团队都收窄 Lead 工具，和“默认关闭”冲突。

## 6. `plan_mode_required` 第一期做不做

文档允许 Lead 给特定队员设置 `planModeRequired`：该队员改文件前必须先把计划交给 Lead，Lead 再用 `plan_approval_response` 批准或驳回。清单勾了团队本体按文档做，但没有单列这一项。本仓库已有主会话 plan-only，两者不是同一件事。

- [x] (A) 第一期做。spawn 队员时可传 `plan_mode_required`。为真时，该队员在获批前不能改文件、不能跑非只读命令。主会话 plan-only 规则不变
- [ ] (B) 第一期不做。队员审批继续只走现有用户审批。`plan_mode_required` 留到后续
- [ ] (C) 第一期只解析该字段，但不拦截工具。真正的审批仍只走用户
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 这是文档里团队审批的核心路径，和现有用户审批可以叠在一起：Lead 先批计划，用户再批具体改动。
- `(B)` 第一期更小，但 Coordinator 和队员分工会少一道文档写明的门槛。
- `(C)` 字段看起来有了，行为却没变，验收时容易误判已经做完。

## 7. `TeamCreate`、`TeamDelete`、`SendMessage` 怎样出现在工具表

`Agent` 现在是延迟加载，要先 `ToolSearch`。`Task*` 则始终在主会话工具表里。清单没有写三个新工具是始终可见，还是也走延迟加载。

- [x] (A) `TeamCreate`、`TeamDelete` 始终出现在主会话工具表。`SendMessage` 只在已有活动团队时对 Lead 可见，队员工具表里始终注入
- [ ] (B) 三个工具都和 `Agent` 一样延迟加载，先用 `ToolSearch` 发现
- [ ] (C) 三个工具都始终出现在主会话工具表。没有活动团队时调用 `SendMessage` 或 `TeamDelete` 明确失败
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 建团队入口稳定可见，未建团队时也不会让模型看到还不能用的 `SendMessage`。
- `(B)` 和 `Agent` 一致，但团队入口被藏起来后，模型可能根本不会想到先建团队。
- `(C)` 实现最直接，但工具表会长期带着当前不可用的团队工具。
