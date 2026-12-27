# 14-tasks-team-system.md

对应规格：`docs/specs/14-spec-team-system/14-spec-team-system.md`

实现时采用以下已记录假设：

- 建团队失败、非 Git 仓库、名字非法、邮箱解析失败和 `TeamDelete` 拒绝的具体措辞由实现选择，只要用户能看出原因和下一步。未建团队就传 `team_name` 时，提示先 `TeamCreate`。
- `<team-notification>` 和队员附录的内部句子由实现选择，但必须能区分来信、idle 和发送者，并且队员附录至少说明：纯文本回复队友看不见、必须用 `SendMessage`；用户主要和 Lead 交互；工作在自己的 Worktree 里。
- Lead 邮箱文件名使用 `lead`。`SendMessage` 的 `to` 写成 `lead` 或 `Lead` 都能送到 Lead。
- `--once` 等待队员空闲时，沿用现有 `wait_for_background` 的轮询方式。若实现需要内部上限，失败信息必须说明仍有队员未空闲。
- 上次进程留下、且当前没有活动团队的旧团队目录，第一期不自动清理。
- 同一会话已有活动团队时，再次 `TeamCreate` 失败。磁盘上已有同名目录、且当前会话没有活动团队时，追加数字后缀后创建新团队。
- `*` 广播只写给除发送者以外的全体队员，不自动写入 Lead 邮箱。
- 测试不联网、不调用真实模型。团队证明使用临时目录；涉及队员 Worktree 的证明使用临时 Git 仓库，并配置本地 `user.name` / `user.email`。
- 规格 11 / 12 中断言传入 `team_name` 失败的测试和说明，实现时改到本规格。历史规格正文不回写。
- 不实现 tmux、iTerm2、内置 merge、`/coordinator`，也不在下次启动时自动恢复上次活动团队。合并不新增工具，继续用现有 `Bash`。
- mock CLI 证明增加提示前缀 `discover-team `。该前缀先 `TeamCreate`，再发现 `Agent` 并带非空 `name` spawn 一名队员。

父任务按依赖排列：先做团队模块、目录和生命周期工具，再做共享任务、邮箱和 `SendMessage`，然后做 In-process 队员、Worktree、空闲续写和计划审批，最后做 Coordinator Mode、plan-only、收尾和三端接入。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；子 Agent 通过延迟加载的 `Agent` 启动；Worktree 隔离副本；写文件和跑命令要审批；工作区状态在 `.microcode/` | 尚未写 Team。任务 4.8 补上，实现以规格 14 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；已依赖 PyYAML；不新增依赖 | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏；`/undo` 只恢复文件；Worktree 子 Agent 改隔离副本；子 Agent 不能再开 `Agent`；plan-only 只放行只读 Explore / Plan | 尚未写团队队员的 Worktree 边界。任务 4.8 补上，实现以规格 14 为准 |
| `.gitignore` | yes | `.microcode/*` 已忽略，只放行 permissions、hooks、agents | `.microcode/teams/` 已被忽略，无需额外放行 |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json`、`docs/design.md` 和 `.gitignore` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/teams/` | 新建：模型、管理器、共享任务、邮箱、名字注册、In-process 启动、transcript 和 Coordinator 过滤。 |
| `microcode/tools/team_tools.py` | 新建：`TeamCreate`、`TeamDelete`、`SendMessage`。 |
| `microcode/tools/__init__.py` | 主会话始终注册 `TeamCreate` / `TeamDelete`。`SendMessage` 随活动团队露出或收回。 |
| `microcode/tools/task_tools.py` | 有活动团队时改读写共享任务；没有团队时保持后台子 Agent 任务。 |
| `microcode/tools/agent_tool.py` | schema 增加 `plan_mode_required`；继续接收 `team_name` 和 `name`。 |
| `microcode/agents/executor.py` | 未建团队时拒绝 `team_name`；已建团队且 `name` 非空时交给团队 spawn。 |
| `microcode/agents/models.py` | 队员工具边界：注入 `Task*` 和 `SendMessage`，继续禁止 `Agent`。 |
| `microcode/agents/filter.py` | 队员工具表与普通 SubAgent 分开。普通 SubAgent 继续不能调用 `Task*` 和 `SendMessage`。 |
| `microcode/agent/graph.py` | 主循环在下一轮模型请求前注入 `<team-notification>`，并按活动团队刷新工具表。 |
| `microcode/agent/loop.py` | loop 路径同样注入团队通知并刷新工具表。 |
| `microcode/app/main.py` | `--once` 等待本轮队员空闲或失败，再注入 Lead 邮箱通知。 |
| `microcode/hooks/invoke.py` | plan-only / `read` 拦住 `TeamCreate` 和可写队员 spawn。 |
| `microcode/model/mock.py` | CLI 证明用 `discover-team` 建团队并 spawn 队员。 |
| `microcode/worktree/cleanup.py` | 过期清理继续只处理 `agent-` 加 8 位 hex，不删团队树。 |
| `.gitignore` | 继续忽略 `.microcode/*`。 |
| `README.md` | 说明团队目录、三个新工具、队员默认 Worktree、`discard`、`--once` 和 Coordinator 环境变量。 |
| `docs/design.md` | 补上团队队员改各自 Worktree，普通 `Agent` 路径不变。 |
| `tests/test_teams.py` | 新建：生命周期、共享任务、邮箱、spawn、空闲续写、Coordinator。 |
| `tests/test_agents.py` | 改写拒绝 `team_name` 的断言；普通 SubAgent 路径保持。 |
| `tests/test_worktree.py` | 团队树不走临时树清理；普通 isolation 路径保持。 |
| `tests/test_plan_only.py` | plan-only 不能建团队，也不能 spawn 可写队员。 |
| `tests/test_command_skills.py` | Skill `fork` 不建团队。 |
| `tests/test_hooks.py` | Hook `agent` 不建团队。 |
| `tests/test_tui.py` | TUI 团队调用与 CLI 同类。 |
| `tests/test_web_commands.py` | 网页团队调用与 CLI 同类；文件树仍是主仓库三栏。 |
| `tests/test_tool_contract.py` | 主会话工具表含 `TeamCreate` / `TeamDelete`。 |
| `tests/test_checkpoint.py` | 主会话 `/undo` 不恢复队员 Worktree 内文件。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 证明材料只用临时目录、临时 Git 仓库、`--mock`、脚本模型和本地 pytest。
- 现有权限、取消、超时、plan-only、MCP 审批、规格 07 压缩、规格 11 子 Agent、规格 12 Worktree 和规格 13 `Bash` 测试应继续通过。
- 历史规格 01 到 13 的验收记录不回写。

## Tasks

### [x] 1.0 建立团队模块、目录和生命周期工具

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_teams.py -q` 通过。`TeamCreate` 后，临时工作区出现 `.microcode/teams/<team>/config.json` 和 `tasks.json`，并有 `mailbox/`、`transcripts/`。同一会话再次 `TeamCreate` 失败，输出说明已有活动团队。
- Test: 先留下同名团队目录，再在没有活动团队的新管理器里 `TeamCreate` 同名，得到带数字后缀的新团队名。新管理器不会把旧目录当成活动团队。
- Test: 没有活动团队时 `TeamDelete` 失败。花名册里仍有活跃队员时 `TeamDelete` 失败。传入的 `team_name` 与当前活动团队不一致时失败。
- Test: 队员空闲且其 Worktree 有未合并改动时，默认 `TeamDelete` 失败并返回保留路径；`discard=true` 后团队目录和对应 Worktree 被删除。
- Test: 非 Git 临时目录里 `TeamCreate` 成功。团队名含 `..` 或非法字符时失败，工作区外不出现新目录。
- Test: 主会话工具表含 `TeamCreate` 和 `TeamDelete`，不含延迟加载。没有活动团队时工具表不含 `SendMessage`。

#### 1.0 Tasks

- [x] 1.1 新建 `microcode/teams/`，至少拆出 `models.py`、`manager.py`、`shared_task.py`、`mailbox.py`、`registry.py`、`spawn.py`、`transcript.py`、`coordinator.py`。`Agent` 执行器只在团队路径上调用该模块。
- [x] 1.2 团队目录固定为当前工作区 `.microcode/teams/<team>/`，至少包含 `config.json`、`tasks.json`、`mailbox/`、`transcripts/`。不写 `~/.mewcode/teams/`，也不改用 `MICROCODE_HOME/teams/`。确认 `.gitignore` 继续忽略 `.microcode/*`。
- [x] 1.3 团队名和队员名走与 Worktree slug 同类的安全校验，拒绝空名、`..`、空段和非法字符。路径必须落在该团队目录或 `.microcode/worktrees/` 内。
- [x] 1.4 新增 `TeamCreate`：`team_name` 必填，`description` 和 `agent_type` 可选。成功后写配置、空任务表和邮箱目录，并把当前主 Agent 登记为 Lead。同一会话已有活动团队时失败。磁盘同名且当前无活动团队时追加数字后缀。非 Git 仓库仍可成功。不把旧目录恢复成活动团队。
- [x] 1.5 新增 `TeamDelete`：没有活动团队时失败；`team_name` 可省略，省略则删当前团队；与当前团队不一致时失败。仍有活跃队员时拒绝。空闲但 Worktree 有未合并改动或未提交修改时，默认拒绝并返回保留路径。只有 `discard=true` 才删除这些 Worktree 和团队目录。
- [x] 1.6 `TeamDelete` 成功后注销队员名字、停止 In-process 句柄、删除邮箱和团队目录。没有活动团队后，后续工具刷新要把 `Task*` 语义交回规格 11。
- [x] 1.7 在 `microcode/tools/__init__.py` 始终注册 `TeamCreate` 和 `TeamDelete`，这两个工具不走 `Agent` 延迟加载。没有活动团队时主会话工具表不出现 `SendMessage`。
- [x] 1.8 编写并运行任务 1.0 的证明。活跃队员和未合并 Worktree 的删除检查，可以用管理器花名册加上规格 12 的 Worktree 夹具，不必等完整队员主循环。

### [x] 2.0 实现共享任务、邮箱和 `SendMessage`

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_teams.py tests/test_agents.py -q` 通过。没有活动团队时，`TaskCreate` 仍生成后台子 Agent 任务记录。`TeamCreate` 之后，`TaskCreate` 写入该团队 `tasks.json`，`TaskUpdate` 加上 `addBlockedBy` 后，`TaskList` 能看到该依赖。
- Test: 没有活动团队时，主会话工具表不含 `SendMessage`。`TeamCreate` 之后含 `SendMessage`。`TeamDelete` 成功后再次不含 `SendMessage`，且 `Task*` 回到后台子 Agent 任务语义。
- Test: 纯文本 `SendMessage` 缺少 `summary` 时失败。`to` 指向不存在的名字时失败。非 Lead 发送 `plan_approval_response` 失败。`shutdown_response` 发给非 Lead 失败。
- Test: 向 Lead 邮箱写入未读消息后，下一轮模型请求前的对话出现 `<team-notification>`，且与 `<task-notification>` 分开。队员 A 向 `*` 广播后，Lead 对话不因这次广播自动出现该内容，已注册的队员 B 邮箱里能读到该消息。
- Test: 普通 SubAgent 调用 `TaskList` 或 `SendMessage` 失败。

#### 2.0 Tasks

- [x] 2.1 实现共享任务：字段至少含 id、标题、状态、负责人和依赖。状态至少含 `pending`、`in_progress`、`completed`、`blocked`。`TaskUpdate` 接受 `addBlocks` 和 `addBlockedBy`，追加并去重，不整表替换。系统不把任务强制分配给某个队员。
- [x] 2.2 改 `TaskList`、`TaskGet`、`TaskCreate`、`TaskUpdate`：没有活动团队时继续走规格 11 的后台子 Agent 任务；有活动团队时，Lead 和队员只读写该团队共享任务。后台子 Agent 结果继续只靠 `<task-notification>`。
- [x] 2.3 实现文件邮箱：每个收件人一个 JSON 文件，Lead 使用 `lead.json`。写入前用独占锁；抢锁失败按 5 到 100 毫秒随机退避，最多 10 次；超过 10 秒的锁视为过期并清除。拿到锁后整文件读写，消费时把未读标成已读。锁失败或文件损坏时失败关闭。
- [x] 2.4 实现名字注册：队员名和 agent id 互查。`to` 可以是队员名、agent id、`lead` / `Lead`，或 `*`。解析不到则失败。同一活动团队内队员名不能重复。
- [x] 2.5 新增 `SendMessage`：`to` 和 `message` 必填；纯文本必须带 `summary`。结构化消息至少支持 `shutdown_request`、`shutdown_response`、`plan_approval_response`。`plan_approval_response` 只有 Lead 可以发。`shutdown_response` 只能发给 Lead。Lead 可以向队员发 `shutdown_request`。
- [x] 2.6 `*` 广播写给除发送者以外的全体队员，不自动写入 Lead 邮箱。队员之间的消息不自动灌进 Lead 对话，除非收件人就是 Lead。
- [x] 2.7 `TeamCreate` 成功后刷新 Lead 工具表，露出 `SendMessage`。`TeamDelete` 成功后收回。Lead 不打断正在执行的工具；图路径和 loop 路径都在下一轮模型请求前消费 Lead 邮箱，注入 `<team-notification>`，并与 `<task-notification>` 分开。
- [x] 2.8 普通 SubAgent 继续不能调用 `Task*` 和 `SendMessage`。编写并运行任务 2.0 的证明。

### [x] 3.0 接入 In-process 队员、Worktree、空闲续写和计划审批

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_teams.py tests/test_agents.py tests/test_worktree.py tests/test_plan_only.py -q` 通过。未建团队时传入 `team_name` 失败，输出提示先 `TeamCreate`。`TeamCreate` 之后，只传非空 `name` 的 `Agent` 调用会 spawn 队员；不带 `name` 的 `Agent` 调用仍走普通 SubAgent。
- Test: 非 Git 目录 spawn 队员失败，且不创建 `.microcode/worktrees/`。
- Test: Git 仓库中两个队员并行改不同文件，主仓库同名文件保持原样。队员工具读到的是该队员 Worktree 内文件。Worktree 路径落在 `.microcode/worktrees/team-<team>+<name>`。启动时的过期清理不会删掉该团队树。
- Test: 队员不能调用 `Agent`，也不能调用 `TeamCreate`。同一团队内重复队员名失败。Explore 定义被 spawn 成队员后仍保持只读。
- Test: 队员 A `SendMessage` 给队员 B 后，B 的下一轮能看到该消息。队员空闲后，Lead 再 `SendMessage` 给它，该队员带着原对话继续跑。队员停止后再次 `SendMessage`，系统从 `transcripts/<agent_id>.json` 恢复该队员。
- Test: `plan_mode_required=true` 的队员在获批前写文件失败。Lead 发出批准的 `plan_approval_response` 后，写文件重新进入现有用户审批。

#### 3.0 Tasks

- [x] 3.1 执行后端只实现 In-process。不检测 tmux / iTerm2。`backendType` 恒为 `in-process`。队员在当前进程后台线程运行，不新开 CLI 进程，不 `chdir`。Lead 进程退出后队员一起停止。
- [x] 3.2 改 `Agent` 分发：未建团队就传 `team_name` 时失败并提示先 `TeamCreate`。已有活动团队且 `name` 非空时 spawn 队员，不必再传 `team_name`；若同时传入 `team_name`，必须与当前团队一致。不带 `name` 的调用仍走普通 SubAgent / Fork。改写 `tests/test_agents.py` 中拒绝 `team_name` 的断言。
- [x] 3.3 spawn 时有 `subagent_type` 走定义式、从空白对话开始；留空走 Fork、继承 Lead 对话。立即后台启动，Lead 拿回队员 id 和名字。非 Git 仓库 spawn 失败，不创建 Worktree。
- [x] 3.4 队员默认创建 Worktree，slug 为 `team-<team>/<name>`，目录展平为 `team-<team>+<name>`。工具 cwd 是该 Worktree。权限、Hook、Agent 定义、团队配置和共享任务仍读主仓库。队员不能读写 Worktree 根以外的路径。主仓库同名文件保持原样。主会话 `/undo` 不恢复队员文件。普通不带团队的 `Agent` 仍只有显式 `isolation: worktree` 才隔离。团队树不走 `agent-` 过期清理。
- [x] 3.5 队员工具表注入 `TaskCreate`、`TaskGet`、`TaskList`、`TaskUpdate`、`SendMessage`。继续禁止 `Agent`、`TeamCreate`、`TeamDelete`、`ask_user`，也不能开后台子 Agent。Explore / Plan 被 spawn 成队员后仍保持只读。系统提示追加短附录。
- [x] 3.6 队员主循环：每轮先消费未读邮件并注入提醒，然后跑一轮。不再调用工具后标为空闲，向 Lead 邮箱写 idle 通知，再按 500 毫秒等待续写或关闭。对话写入 `transcripts/<agent_id>.json`。
- [x] 3.7 空闲队员收到 `SendMessage` 后带着原对话继续跑。已停止的队员从 transcript 恢复；恢复失败明确报错。收到 `shutdown_request` 后终止并从花名册移除，不留墓碑。
- [x] 3.8 `Agent` 增加可选 `plan_mode_required`。为真时，Lead 批准的 `plan_approval_response` 之前，该队员不能改文件，也不能跑非只读命令。获批后仍走现有用户审批、黑名单和 deny。队员审批请求回到 Lead 这一侧的用户。
- [x] 3.9 编写并运行任务 3.0 的证明，包括两个并行队员、空闲续写和 transcript 恢复。

### [x] 4.0 收口 Coordinator Mode、plan-only、`--once` 和三端接入

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_teams.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py tests/test_tui.py tests/test_web_commands.py tests/test_agents.py -q` 通过。未设置 `MICROCODE_COORDINATOR_MODE` 时，`TeamCreate` 后 Lead 仍能看到 `write_file`。设置该变量为真后，`TeamCreate` 使 Lead 看不到 `write_file`，但仍能看到 `read_file` 和 `Bash`。`TeamDelete` 成功后，Lead 工具表恢复写文件工具。
- Test: plan-only 下 `TeamCreate` 失败。`read` 下 `TeamCreate` 失败。plan-only 下不能 spawn 可写队员。`read` 下不能 spawn 可写队员。
- Test: Skill `fork` 和 Hook `agent` 启动后，工作区不出现新的 `.microcode/teams/` 目录。
- Test: 图路径和 loop 路径对同一条队员 spawn，主仓库文件都不被改，返回结果都含队员名。TUI 和网页对同一条 `TeamCreate`、队员 spawn 和 `SendMessage` 给出与 CLI 同类的结果。网页文件树仍显示主仓库三栏。
- CLI: 临时 Git 仓库中，`.\.venv\Scripts\microcode.exe --mock --once --yes` 能完成 `TeamCreate`、spawn 一名队员，并在队员空闲后退出。过程里出现 `TeamCreate` 和队员名，主仓库目标文件保持原样。
- Diff: `README.md` 写明团队目录、`TeamCreate` / `TeamDelete` / `SendMessage`、队员默认 Worktree、`discard`、`--once` 等待，以及 `MICROCODE_COORDINATOR_MODE`。`docs/design.md` 写明团队队员改的是各自 Worktree，普通 `Agent` 路径不变。

#### 4.0 Tasks

- [x] 4.1 Coordinator Mode 默认关闭。只有 `MICROCODE_COORDINATOR_MODE` 为真时，`TeamCreate` 才让 Lead 进入该模式。不新增配置文件开关，也不新增 `/coordinator`。中途改环境变量不热切换已创建团队。
- [x] 4.2 进入 Coordinator Mode 后，Lead 工具表至少去掉 `write_file`、`edit_file`、`patch_file`、`batch_copy`、`batch_move`、`batch_delete`。保留 `Agent`、`TeamCreate`、`TeamDelete`、`SendMessage`、团队 `Task*`、只读检索工具和 `Bash`。同时注入四阶段提示：Research、Synthesis、Implementation、Verification。Synthesis 要求 Lead 自己写出带路径和改法的指令。
- [x] 4.3 `TeamDelete` 成功后，若先前进入了 Coordinator Mode，恢复 Lead 进入前的完整工具表。
- [x] 4.4 plan-only 和 `read` 下都不能 `TeamCreate`。plan-only 和 `read` 下都不能 spawn 可写队员。主会话 plan-only 规则不变。
- [x] 4.5 Skill `fork` 和 Hook `agent` 不自动建团队，也不变成队员。收敛合并不新增工具，继续用现有 `Bash`。冲突无法可靠解决时中止合并并报告用户。
- [x] 4.6 CLI `--once` 在本轮创建了团队或 spawn 了队员时，等到这些队员空闲或失败，并注入 Lead 邮箱通知后再退出。队员空闲即可视为停稳，不要求先 `TeamDelete`。
- [x] 4.7 图路径和 loop 路径都接入团队工具、共享任务、邮箱通知和 In-process 队员。队员内部继续固定走图路径。CLI、TUI、网页对同一条 `TeamCreate`、队员 spawn 和 `SendMessage` 给出同类结果。网页继续显示主仓库三栏。mock 增加 `discover-team ` 前缀。
- [x] 4.8 更新 `README.md` 和 `docs/design.md`。现有审批、取消、MCP、plan-only、Skill `fork`、Hook、规格 07 压缩、规格 11、12、13 的边界不因团队路径放宽。
- [x] 4.9 运行任务 4.0 的证明、CLI 证明和全量 pytest。确认权限、取消、MCP 审批和压缩回归仍通过。

## 需求到测试对照

| 规格要求 | 任务 | 计划证明 |
| --- | --- | --- |
| 新建 `microcode/teams/` 并拆出约定模块；执行器只在团队路径调用 | 1.1 | `tests/test_teams.py` |
| 团队目录、`config.json`、`tasks.json`、`mailbox/`、`transcripts/`；不用 `.mewcode/` 或 `MICROCODE_HOME/teams/` | 1.2 | `tests/test_teams.py` |
| `.gitignore` 继续忽略团队目录 | 1.2 | `.gitignore` 检查 |
| `TeamCreate` / `TeamDelete` 始终注册，不延迟加载 | 1.7 | `tests/test_tool_contract.py`、`tests/test_teams.py` |
| `TeamCreate` 参数、写配置、登记 Lead、同一会话只一个活动团队 | 1.4 | `tests/test_teams.py` |
| 磁盘同名加数字后缀；不恢复上次活动团队 | 1.4 | `tests/test_teams.py` |
| 进程退出后不恢复团队；团队 Worktree 不走 `agent-` 清理 | 1.4、3.4 | `tests/test_teams.py`、`tests/test_worktree.py` |
| 非 Git 仓库仍可 `TeamCreate` | 1.4 | `tests/test_teams.py` |
| 无团队、名字不一致时 `TeamDelete` 失败；可省略当前团队名 | 1.5 | `tests/test_teams.py` |
| 活跃队员拒绝删除；未合并改动默认拒绝；`discard=true` 才删 | 1.5 | `tests/test_teams.py` |
| 删除后注销名字、停队员、删目录；`Task*` 回到规格 11；`SendMessage` 收回 | 1.6、2.7 | `tests/test_teams.py` |
| 团队名和队员名安全校验；同一团队队员名不重复 | 1.3、2.4、3.5 | `tests/test_teams.py` |
| 无团队时 `Task*` 仍是后台子 Agent 任务 | 2.2 | `tests/test_agents.py`、`tests/test_teams.py` |
| 有团队时 `Task*` 只读写共享任务；后台结果仍靠 `<task-notification>` | 2.2 | `tests/test_teams.py` |
| 共享任务字段、状态、`addBlocks` / `addBlockedBy` 追加去重 | 2.1 | `tests/test_teams.py` |
| 队员用 `TaskList` 自己认领，不强制分配 | 2.1 | `tests/test_teams.py` |
| `SendMessage` 仅在有活动团队时对 Lead 可见；队员始终注入 | 2.7、3.5 | `tests/test_teams.py` |
| `SendMessage` 参数、`summary`、名字解析失败 | 2.5 | `tests/test_teams.py` |
| 结构化消息类型和发送权限 | 2.5 | `tests/test_teams.py` |
| 邮箱锁、退避、过期锁、整文件读写、消费标已读；Lead 邮箱 `lead` | 2.3 | `tests/test_teams.py` |
| `*` 不写入 Lead；队员互信不自动进 Lead 对话 | 2.6 | `tests/test_teams.py` |
| 下一轮模型请求前注入 `<team-notification>`，与 `<task-notification>` 分开 | 2.7 | `tests/test_teams.py` |
| 普通 SubAgent 不能调用 `Task*` 和 `SendMessage` | 2.8 | `tests/test_agents.py` |
| 只实现 In-process；`backendType` 恒为 `in-process` | 3.1 | `tests/test_teams.py` |
| 未建团队传 `team_name` 失败并提示先建团队 | 3.2 | `tests/test_agents.py`、`tests/test_teams.py` |
| 已建团队且 `name` 非空即 spawn；同时传的 `team_name` 必须一致 | 3.2 | `tests/test_teams.py` |
| 不带 `name` 仍走普通 SubAgent / Fork | 3.2 | `tests/test_agents.py` |
| 定义式或 Fork；立即后台启动并返回 id 和名字 | 3.3 | `tests/test_teams.py` |
| 非 Git 仓库不能 spawn 队员 | 3.3 | `tests/test_teams.py` |
| 队员默认 Worktree slug `team-<team>/<name>`；普通 `Agent` 仍要显式 isolation | 3.4 | `tests/test_teams.py`、`tests/test_worktree.py` |
| 团队树不走过期清理 | 3.4 | `tests/test_worktree.py` |
| 队员 cwd、控制面、路径限制、主仓库不动、`/undo` 不恢复队员文件 | 3.4 | `tests/test_teams.py`、`tests/test_checkpoint.py` |
| 同进程、不 `chdir`；Lead 退出则队员停止 | 3.1 | `tests/test_teams.py` |
| 队员不能调用 `Agent`，不能开后台子 Agent | 3.5 | `tests/test_teams.py` |
| 队员注入 `Task*` 和 `SendMessage`；禁止 `TeamCreate` / `TeamDelete` / `ask_user`；只读定义保持只读 | 3.5 | `tests/test_teams.py` |
| 队员短附录三件事 | 3.5 | `tests/test_teams.py` |
| 主循环读邮件、跑一轮、idle 通知、500 毫秒等待 | 3.6 | `tests/test_teams.py` |
| transcript 落盘；空闲续写；停止后恢复；终止后移除花名册 | 3.6、3.7 | `tests/test_teams.py` |
| `plan_mode_required` 获批前不能写文件或跑非只读命令；获批后仍走用户审批 | 3.8 | `tests/test_teams.py` |
| 队员改文件和跑命令继续现有审批，请求回到 Lead 用户 | 3.8 | `tests/test_teams.py` |
| `read` 下不能 spawn 可写队员 | 4.4 | `tests/test_teams.py`、`tests/test_plan_only.py` |
| Coordinator 仅由 `MICROCODE_COORDINATOR_MODE` 打开 | 4.1 | `tests/test_teams.py` |
| Coordinator 去掉写文件工具，保留只读检索和 `Bash` | 4.2 | `tests/test_teams.py` |
| 四阶段提示，Synthesis 不能转包理解 | 4.2 | `tests/test_teams.py` |
| `TeamDelete` 后恢复 Coordinator 前的工具表 | 4.3 | `tests/test_teams.py` |
| plan-only 和 `read` 不能 `TeamCreate`；plan-only 不能 spawn 可写队员 | 4.4 | `tests/test_plan_only.py`、`tests/test_teams.py` |
| 合并不新增工具，用现有 `Bash`；无法解决则中止并报告 | 4.5 | `tests/test_teams.py`、文档检查 |
| `--once` 等到队员空闲或失败并注入通知 | 4.6 | CLI `--mock --once --yes` |
| 三端和双引擎同类结果；队员内部走图路径 | 4.7 | `tests/test_tui.py`、`tests/test_web_commands.py`、`tests/test_agents.py` |
| Skill `fork` 和 Hook `agent` 不建团队 | 4.5 | `tests/test_command_skills.py`、`tests/test_hooks.py` |
| 网页保持主仓库三栏 | 4.7 | `tests/test_web_commands.py` |
| README 和 design 说明 | 4.8 | 文档检查 |
| 旧能力边界不放宽 | 4.8、4.9 | 全量 pytest |
