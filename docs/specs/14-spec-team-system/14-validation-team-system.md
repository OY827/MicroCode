# 14-validation-team-system.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。四个演示单元的 53 条功能需求本次全部复核为 Verified。能创建 In-process 团队并 spawn 队员；有活动团队时共享任务和 `SendMessage` 可用；两个队员改各自 Worktree 时主仓库不动；Coordinator Mode 默认关闭；CLI、TUI、网页，以及图路径和 loop 路径，对同一条团队调用给出同类结果。
- **关键指标：**
  - 功能需求已验证：53/53（100%）
  - 证明材料可用：任务清单中的 pytest 证明本次全部复跑通过。CLI 使用仓库现有入口 `microcode.exe`
  - 变更文件与预期：规格 14 的核心改动在 `microcode/teams/`、`TeamCreate` / `TeamDelete` / `SendMessage`、`Agent` 队员分发、共享 `Task*`、邮箱通知、Coordinator 过滤、`--once` 等待，以及 `README.md`、`docs/design.md`

本次验证在提交 `773efcb` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI `--mock --once --yes "discover-team crew alice"`、网页构建，以及全量 `pytest`。临时工作区 `TeamCreate` 后出现 `.microcode/teams/crew/` 下的 `config.json`、`tasks.json`、`mailbox/` 和 `transcripts/`。同一会话再次创建失败。磁盘同名目录会得到 `crew2`，旧目录不会自动变成活动团队。未合并 Worktree 时默认 `TeamDelete` 拒绝并返回保留路径，`discard=true` 后目录和 Worktree 都被删除。非 Git 目录可以建团队，但不能 spawn 队员。建团队后 Lead 才能看到 `SendMessage`。未设置 `MICROCODE_COORDINATOR_MODE` 时 Lead 仍能写文件；设为真后写文件工具从 Lead 工具表消失，只读检索和 `Bash` 仍在。CLI 建团队并 spawn `alice` 后等到队员空闲再退出，主仓库 `server.py` 保持 `print('main')`。

技能目录里没有 Phase 4 参考文件。本次按本仓库规格 01 至 13 的验证报告格式执行：独立复跑证明、按功能需求建覆盖矩阵、记录 git 状态，并写出通过或失败结论。验证过程不改产品代码。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 新增 `microcode/teams/`，至少拆出模型、管理器、共享任务、邮箱、名字注册、In-process 启动、transcript 和 Coordinator 过滤。`Agent` 执行器只在团队路径上调用该模块 | Verified | 独立检查 `MODULES True`。`microcode/teams/` 含 `models.py`、`manager.py`、`shared_task.py`、`mailbox.py`、`registry.py`、`spawn.py`、`transcript.py`、`coordinator.py`。`executor._maybe_spawn_teammate` 只在 `team_name` 或已建团队且 `name` 非空时进入团队 spawn |
| FR-2 团队目录位于当前工作区 `.microcode/teams/<team>/`，至少包含 `config.json`、`tasks.json`、`mailbox/` 和 `transcripts/`。不写 `~/.mewcode/teams/`，也不改用 `MICROCODE_HOME/teams/` | Verified | 独立检查 `TEAM_DIR True`、`NO_HOME_TEAMS True`、`NO_MEWCODE_DIR True`。`test_team_create_writes_directory_and_rejects_second_create` 含在 21 passed 中 |
| FR-3 `.gitignore` 继续忽略 `.microcode/*`。团队目录默认不入库 | Verified | 独立检查 `GITIGNORE True`。`.gitignore` 仍是 `.microcode/*`，只放行 permissions、hooks、agents |
| FR-4 主会话工具表始终注册 `TeamCreate` 和 `TeamDelete`。这两个工具不走 `Agent` 那套延迟加载 | Verified | 独立检查 `ALWAYS_LIFECYCLE True`、`NOT_DEFERRED True`。`tests/test_tool_contract.py` 把这两个名字列入主会话工具表。1.0 套件 28 passed |
| FR-5 `TeamCreate` 必填 `team_name`，可选 `description` 和 `agent_type`。成功后写配置、空任务表和邮箱目录，并把当前主 Agent 登记为 Lead。同一会话只保留一个活动团队；再次创建失败并说明已有活动团队 | Verified | 独立检查 `CREATE_OK True`，返回 `lead_id=lead`。`SECOND_CREATE True`，输出 `an active team already exists: crew` |
| FR-6 磁盘已有同名团队目录、且当前会话没有活动团队时，名称后追加数字后缀再创建。不把上次进程留下的团队目录恢复成当前活动团队 | Verified | 独立检查 `NO_RESTORE True`、`SUFFIX True` 得到 `crew2`、`OLD_DIR_KEPT True`。`test_leftover_team_dir_gets_numeric_suffix_and_is_not_restored` |
| FR-7 进程退出后 In-process 队员停止。下次启动不自动恢复活动团队。上次留下的队员 Worktree 按规格 12 保留，启动时不当成 `agent-` 临时树清掉 | Verified | 独立检查重置管理器后没有活动团队。`is_ephemeral_name("team-crew+alice")` 为假。过期清理后团队树仍在。`tests/test_worktree.py` 覆盖 `team-crew/alice` 不被过期清理 |
| FR-8 非 Git 仓库仍允许 `TeamCreate` 成功 | Verified | 独立检查 `NONGIT_CREATE True`。`test_team_create_works_outside_git_and_rejects_unsafe_names` |
| FR-9 没有活动团队时 `TeamDelete` 失败。有活动团队时 `team_name` 可省略。传入名字与当前活动团队不一致时失败 | Verified | 独立检查 `DELETE_NO_TEAM True`、`DELETE_MISMATCH True`、`DELETE_OMIT_NAME True`。`test_team_delete_requires_active_idle_matching_team` |
| FR-10 `TeamDelete` 可选 `discard`，默认 `false`。仍有活跃队员时拒绝。空闲但 Worktree 有未合并或未提交改动时默认拒绝并返回保留路径。只有 `discard=true` 才删除这些 Worktree 和团队目录 | Verified | 独立检查 `DELETE_ACTIVE True`、`DIRTY_KEEP True` 返回保留路径、`DISCARD_OK True`。`test_team_delete_keeps_dirty_worktree_unless_discard` |
| FR-11 `TeamDelete` 成功后注销队员、停止 In-process 队员、删除邮箱和团队目录。若先前处于 Coordinator Mode，恢复 Lead 工具表。没有活动团队后 `Task*` 回到规格 11，Lead 工具表不再出现 `SendMessage` | Verified | 独立检查 `DELETE_OK True`、`SEND_HIDDEN_AFTER_DELETE True`、`TASK_BACK True` 回到后台任务 `bg-after`。Coordinator 删除后 `COORD_RESTORE True` |
| FR-12 团队名和队员名做与 Worktree slug 同类的安全校验。同一活动团队内队员名不能重复 | Verified | 独立检查 `UNSAFE_NAME True`，`../escape` 失败且工作区外无新目录。`DUP_NAME True`。`test_teammate_tools_duplicates_and_explore_stay_bounded` |
| FR-13 没有活动团队时，`TaskList`、`TaskGet`、`TaskCreate`、`TaskUpdate` 继续表示规格 11 的后台子 Agent 任务 | Verified | 独立检查删除团队后 `TaskCreate` 返回 `name=bg-after` 和 `background=true`。`test_shared_tasks_replace_background_tasks_only_while_team_is_active` |
| FR-14 有活动团队时，Lead 和队员的这四个工具只读写该团队共享任务。后台子 Agent 结果继续只靠 `<task-notification>` | Verified | 独立检查建团队后 `TaskCreate` 写入共享任务，`TaskList` 看不到后台记录。`inject_pending_notifications` 先写 `<task-notification>`，再写 `<team-notification>` |
| FR-15 共享任务至少包含 id、标题、状态、负责人和依赖。状态至少包括 `pending`、`in_progress`、`completed`、`blocked`。`TaskUpdate` 接受 `addBlocks` 和 `addBlockedBy`，追加去重，不整表替换 | Verified | 独立检查共享任务含 `id`、`title`、`status`、`owner`、`blocks`、`blocked_by`。`addBlockedBy=["dep-1"]` 后 `SHARED_DEP True`。`shared_task.VALID_STATUSES` 含四个状态 |
| FR-16 队员通过 `TaskList` 自己认领任务。系统不把任务强制分配给某个队员 | Verified | 独立检查 `OWNER_UNFORCED True`，新建共享任务 `owner` 为空。实现只在调用方传入 `owner` 时写入 |
| FR-17 `SendMessage` 只在已有活动团队时对 Lead 可见。队员工具表始终注入 `SendMessage`。没有活动团队时主会话工具表不出现 `SendMessage` | Verified | 独立检查 `NO_SEND_BEFORE True`、`SEND_AFTER_CREATE True`、删除后再次隐藏。队员注册表 `TEAMMATE_TOOLS` 含 `SendMessage` |
| FR-18 `SendMessage` 必填 `to` 和 `message`。纯文本必须带 `summary`。`to` 可以是队员名、agent id、Lead，或 `*`。解析不到则失败 | Verified | 独立检查 `NEED_SUMMARY True`、`UNKNOWN_TO True`、`TO_LEAD True` 且 `to=Lead` 送到 `lead`。`test_send_message_visibility_and_validation` |
| FR-19 结构化消息至少支持 `shutdown_request`、`shutdown_response` 和 `plan_approval_response`。`plan_approval_response` 只有 Lead 可以发。`shutdown_response` 只能发给 Lead。Lead 可以向队员发送 `shutdown_request` | Verified | 独立检查 `PLAN_NOT_LEAD True`、`SHUTDOWN_NOT_LEAD True`。独立复跑 Lead 向 `forky` 发送 `shutdown_request` 成功。`messaging.STRUCTURED_TYPES` 含这三种类型 |
| FR-20 每个收件人一个 JSON 邮箱文件。Lead 使用固定收件人标识。写入前独占锁；抢锁失败按 5 到 100 毫秒随机退避，最多 10 次。超过 10 秒的锁视为过期并清除。整文件读写，消费时把未读标成已读 | Verified | 独立检查 `LOCK_ATTEMPTS True`、`LOCK_STALE True`、`BACKOFF True`。建团队后存在 `mailbox/lead.json`。`STALE_LOCK True` 能清掉过期锁并写入。`CONSUME_READ True` |
| FR-21 `*` 广播写给除发送者以外的全体队员，不自动写入 Lead 邮箱。队员之间的消息不自动灌进 Lead 对话，除非收件人就是 Lead | Verified | 独立检查 Alice 广播后 `BOB_GOT_BROADCAST True`、`BROADCAST_NOT_LEAD True`。`test_lead_notification_and_broadcast_stay_separate` |
| FR-22 Lead 不打断正在执行的工具。下一次模型请求前消费 Lead 邮箱并注入 `<team-notification>`，并与现有 `<task-notification>` 分开 | Verified | 独立检查 `TEAM_NOTIFY True`，注入文本含 `<team-notification>`、发送者和消息正文。`graph.py` 和 `loop.py` 都在下一轮模型请求前调用 `inject_pending_notifications` |
| FR-23 普通 SubAgent 继续不能调用 `Task*` 和 `SendMessage` | Verified | 独立检查 `SUBAGENT_NO_TASK True`。`test_subagent_cannot_use_task_or_send_message`。`GLOBAL_DENIED_TOOLS` 仍含 `Task*` 和团队工具 |
| FR-24 执行后端只实现 In-process。不检测、不回退、不启动 tmux 或 iTerm2。`backendType` 恒为 `in-process` | Verified | 独立检查 `BACKEND True in-process`、`NO_TMUX_PROBE True`、`BACKEND_TYPE True`、spawn 返回 `backend_type=in-process`。`detect_backend()` 直接返回 `in-process` |
| FR-25 `Agent` 继续接受可选 `team_name`。未建团队就传 `team_name` 时明确失败，并提示先 `TeamCreate` | Verified | 独立检查 `ASK_TEAMCREATE True`，输出 `No active team. Create one with TeamCreate first.`。`test_team_name_without_team_asks_for_team_create` |
| FR-26 当前会话已有活动团队时，只要 `Agent` 的 `name` 非空就 spawn 队员，不必再传 `team_name`。若同时传入 `team_name`，必须与当前活动团队一致 | Verified | 独立检查只传 `name=alice` 的 `SPAWN_OK True`。`TEAM_MISMATCH True`。`test_named_agent_spawns_teammate_unnamed_stays_subagent` |
| FR-27 不带 `name` 的 `Agent` 调用仍走普通 SubAgent / Fork。不带团队、也不带上述队员条件的调用，继续保持规格 11 / 12 的行为 | Verified | 独立检查 `UNNAMED_SUBAGENT True`，返回后台任务 id 而不是队员记录。测试断言普通 `general` 调用返回摘要且不含 `agent_id` |
| FR-28 spawn 时有 `subagent_type` 走定义式、从空白对话开始；留空走 Fork、继承 Lead 对话。立即后台启动，Lead 拿回队员 id 和名字，不等待队员跑完 | Verified | 独立复跑省略 `subagent_type` 后 `FORK_TYPE fork`，transcript 含 Lead 历史 `lead-history-unique`。定义式 spawn 在 3.0 套件中返回队员名。spawn 在线程启动后立刻返回 id 和名字 |
| FR-29 非 Git 仓库不能 spawn 队员，明确失败。失败点和规格 12 的 Worktree 创建失败同类 | Verified | 独立检查 `NONGIT_SPAWN True`，输出含 `not a git repository`，且不创建 `.microcode/worktrees/`。`test_non_git_spawn_fails_without_worktree_dir` |
| FR-30 队员默认创建并进入自己的 Worktree，slug 为 `team-<team>/<name>`，展平后把 `/` 换成 `+`。普通不带团队的 `Agent` 仍只有显式 `isolation: worktree` 才隔离 | Verified | 独立检查 `WORKTREE_FLAT True`，路径为 `team-crew+alice`，`worktree_name=team-crew/alice`。普通无名 `Agent` 未创建团队树 |
| FR-31 团队 Worktree 不走 `agent-` 加 8 位 hex 的过期清理 | Verified | 独立检查 `EPHEMERAL_NOT_TEAM True`、`STALE_KEEPS_TEAM True`。`test_two_teammates_write_in_isolated_worktrees` 把团队树时间拨旧后，过期清理仍保留该目录 |
| FR-32 队员工具 cwd 是该 Worktree。权限、Hook、Agent 定义、团队配置和共享任务仍读主仓库。队员不能读写 Worktree 根以外的路径。主仓库同名文件保持原样。主会话 `/undo` 不恢复队员 Worktree 内文件 | Verified | 3.0 套件两个队员并行改文件后主仓库原文仍在；队员能读自己树内文件，读主仓库绝对路径失败。`test_parent_undo_does_not_restore_teammate_files`。独立 spawn 后 `MAIN_UNCHANGED True` |
| FR-33 队员在当前进程后台运行，不新开 CLI 进程，不 `chdir`。Lead 进程退出后 In-process 队员一起停止 | Verified | 独立检查 `NO_CHDIR True`、`THREAD_ALIVE True`。`spawn.py` 用 `threading.Thread` 启动队员，没有 `subprocess` 队员进程。句柄在管理器重置时停止 |
| FR-34 队员不能 spawn 其他队员，继续不能调用 `Agent`，也不能开后台子 Agent | Verified | 队员注册表不含 `Agent`。`test_teammate_tools_duplicates_and_explore_stay_bounded` 中队员调用 `Agent` 失败。后台子 Agent 依赖 `Agent`，因此也不能再开 |
| FR-35 队员工具表注入四个 `Task*` 和 `SendMessage`。继续禁止 `TeamCreate`、`TeamDelete` 和 `ask_user`。Explore / Plan 这类只读定义被 spawn 成队员后仍保持只读 | Verified | 独立检查 `TEAMMATE_TOOLS True`。Explore 队员注册表不含 `write_file`。队员调用 `TeamCreate` 失败 |
| FR-36 队员系统提示追加短附录，至少说明：纯文本回复队友看不见，必须用 `SendMessage`；用户主要和 Lead 交互；工作在自己的 Worktree 里 | Verified | 独立检查 `APPENDIX True`，spawn 后 transcript 系统提示含这三件事。`TEAMMATE_APPENDIX` 写明这三项 |
| FR-37 队员主循环每轮开始先消费未读邮件并注入提醒，然后跑一轮。模型不再调用工具后标为空闲，向 Lead 邮箱写 idle 通知，再等待续写或关闭。等待间隔 500 毫秒 | Verified | 独立检查 `IDLE_500 True`。主循环先 `consume_unread`，无工具调用后 `_mark_idle_and_notify`，再 `stop_event.wait(0.5)`。CLI 退出前注入了 alice 的 idle 通知 |
| FR-38 队员对话写入 `transcripts/<agent_id>.json`。空闲时 `SendMessage` 把新消息当作下一轮输入并带着原对话继续跑。已停止后从 transcript 恢复。恢复失败明确报错。关闭终止后从花名册移除，不留墓碑 | Verified | `test_idle_resume_and_transcript_restore` 覆盖空闲续写、停止后恢复和损坏 transcript 失败。独立复跑 `shutdown_request` 后 `SHUTDOWN_REMOVED True`、`HANDLE_DEAD True` |
| FR-39 spawn 可传 `plan_mode_required`。为真时，Lead 批准前该队员不能改文件，也不能跑非只读命令。获批后仍走现有用户审批、黑名单和 deny。主会话 plan-only 规则不变 | Verified | `test_plan_mode_required_blocks_until_lead_approves`：获批前文件保持 `before`，审批次数为 0；Lead 批准后写文件进入 `on_approve`，最终写成 `approved`。`hooks.invoke._blocked_by_teammate_plan` 只在批准前拦截 |
| FR-40 队员改文件和跑非白名单命令继续走现有审批。审批请求回到 Lead 这一侧的用户 | Verified | 上述计划审批测试把 `permission_mode=ask` 和 `on_approve` 传给队员 spawn，获批后的写文件触发了 Lead 侧审批回调 |
| FR-41 `read` 模式下不能 spawn 可写队员 | Verified | `test_plan_only_and_read_block_team_create_and_writable_spawn` 中 `read` 下 spawn `bob` 失败，花名册没有该队员。`spawn_teammate` 在 `permission_mode == "read"` 时拒绝可写队员 |
| FR-42 Coordinator Mode 默认关闭。只有 `MICROCODE_COORDINATOR_MODE` 为真时，`TeamCreate` 才让 Lead 进入该模式。不另做配置文件开关，也不新增 `/coordinator` | Verified | 独立检查未设变量时 `COORD_OFF_WRITE True`。命令表和 `microcode/` 没有 `/coordinator`。`coordinator_enabled()` 只读该环境变量。中途去掉环境变量后 `COORD_NO_HOT True` |
| FR-43 进入 Coordinator Mode 后，Lead 工具表去掉写文件类工具，至少去掉 `write_file`、`edit_file`、`patch_file`、`batch_copy`、`batch_move`、`batch_delete`。保留 `Agent`、生命周期工具、`SendMessage`、团队 `Task*`、只读检索和 `Bash` | Verified | 独立复测 `WRITES_HIDDEN True`。列表仍含只读检索、`Bash`、`TeamCreate`、`TeamDelete`、`SendMessage`、`Task*`。`Agent` 仍走延迟加载，`ToolSearch` 后可发现 |
| FR-44 进入 Coordinator Mode 后注入四阶段提示：Research、Synthesis、Implementation、Verification。Synthesis 要求 Lead 自己写出带路径和改法的指令，不能把理解再转包给队员 | Verified | 独立检查 `COORD_PROMPT True`。`COORDINATOR_PROMPT` 含四阶段名称，以及 `Do not hand understanding off to teammates` |
| FR-45 `TeamDelete` 成功后，若先前进入了 Coordinator Mode，Lead 工具表恢复为进入前的完整集合 | Verified | 独立检查 `COORD_RESTORE True`，删除后 `write_file` 重新出现。`test_coordinator_mode_filters_lead_writes_only_when_enabled` |
| FR-46 plan-only 和 `read` 下都不能 `TeamCreate`。plan-only 下不能 spawn 可写队员 | Verified | 独立检查 `PLAN_CREATE True`、`READ_CREATE True`。`test_plan_only_blocks_team_create`。3.0 / 4.0 套件覆盖 plan-only 不能 spawn 可写队员 |
| FR-47 收敛阶段由 Lead 用现有 `Bash` 合并各队员分支。不新增 merge 工具。冲突无法可靠解决时中止合并并报告用户 | Verified | 独立检查 `NO_MERGE_TOOL True`。工具表没有 merge / cherry-pick。Coordinator 提示写明用现有 `Bash` 合并，并把剩余冲突报告给用户。README 仍写合并不做内置工具 |
| FR-48 CLI `--once` 在本轮创建了团队或 spawn 了队员时，等到这些队员空闲或失败，并把 Lead 邮箱通知注入后再退出。队员空闲即可视为停稳，不要求先 `TeamDelete` | Verified | CLI `--mock --once --yes "discover-team crew alice"` 退出码 0。过程出现 `TeamCreate` 和队员 `alice`。退出前会话记下 alice 的 idle `<team-notification>`。团队目录和 Worktree 仍在，没有先删团队 |
| FR-49 CLI、TUI、网页对同一条 `TeamCreate`、队员 spawn 和 `SendMessage` 给出同类结果。图路径和 loop 路径都接入团队工具、共享任务、邮箱通知和 In-process 队员。队员内部继续固定走图路径 | Verified | CLI 证明退出 0。`test_tui_team_create_spawn_and_send_message`、网页 `discover-team` / `send-team` 含在 140 passed 中。`test_graph_and_loop_spawn_keep_main_repo_untouched` 对 graph 和 loop 都断言主仓库不动且结果含队员名。队员回合调用 `run_graph_turn` |
| FR-50 Skill `fork` 和 Hook `agent` 不自动建团队，也不变成队员 | Verified | `test_command_skills.py` 在 fork 后断言没有 `.microcode/teams/`。`test_hooks.py` 在 Hook `agent` 后同样断言没有团队目录。4.0 套件 140 passed |
| FR-51 网页继续显示主仓库三栏，不把文件树切到队员 Worktree | Verified | 独立检查 `WEB_PANES True`。网页团队测试请求 `/api/tree` 仍列出主仓库 `server.py`。`npm run build` 成功 |
| FR-52 `README.md` 说明团队目录、三个团队工具、队员默认 Worktree、`discard`、`--once` 等待和 `MICROCODE_COORDINATOR_MODE`。`docs/design.md` 补上团队队员改各自 Worktree，普通 `Agent` 路径不变 | Verified | 独立检查 `README True`、`DESIGN True`。design 原文为“团队队员改的是各自 Worktree；普通 `Agent` 路径不变。” |
| FR-53 现有审批、取消、MCP、plan-only、Skill `fork`、Hook、规格 07 压缩、规格 11 子 Agent、规格 12 Worktree 和规格 13 `Bash`，不因团队路径而放宽写文件或其他工具的边界 | Verified | 全量 `pytest`：852 passed。4.0 相关套件 140 passed。`pyproject.toml` 未新增依赖 |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、默认 LangGraph 路径和现有 session JSON。团队主路径集中在 `microcode/teams/`。loop 路径接到同一套团队工具和通知。队员内部固定走图路径 |
| 测试模式 | Verified | 证明使用临时目录、临时 Git 仓库、`--mock`、脚本模型和本地 pytest。不调用真实模型。用户级目录指向临时 `MICROCODE_HOME` |
| 质量门 | Verified | 全量 `pytest`：852 passed。`web` 下 `npm run build` 成功 |
| 文档 | Verified | 规格、任务、审计、四份证明和本验证报告都在。`README.md`、`docs/design.md` 已写团队说明。本报告使用中文 |
| 依赖 | Verified | `pyproject.toml` 未改。没有新增第三方依赖。邮箱锁和 Git Worktree 继续使用现有文件系统与子进程方式 |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_teams.py -q` | Verified | 21 passed in 30.88s |
| 1.0 | `pytest tests/test_teams.py tests/test_tool_contract.py -q` | Verified | 28 passed in 22.37s |
| 1.0 | 建团队目录、二次创建失败、同名后缀、删除保护、`discard`、非 Git 建团队、工具表 | Verified | 对应用例本次通过；独立检查覆盖同一组行为 |
| 2.0 | `pytest tests/test_teams.py tests/test_agents.py -q` | Verified | 39 passed in 21.64s |
| 2.0 | 无团队时后台任务、有团队时共享任务、`SendMessage` 可见性、缺 summary、广播不进 Lead、普通 SubAgent 拒绝 | Verified | 对应用例本次通过 |
| 3.0 | `pytest tests/test_teams.py tests/test_agents.py tests/test_worktree.py tests/test_plan_only.py -q` | Verified | 90 passed in 117.71s |
| 3.0 | 队员 spawn、非 Git 失败、双队员隔离、空闲续写、transcript 恢复、`plan_mode_required` | Verified | 对应用例本次通过 |
| 4.0 | `pytest tests/test_teams.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py tests/test_tui.py tests/test_web_commands.py tests/test_agents.py -q` | Verified | 140 passed in 62.17s |
| 4.0 | Coordinator 工具表、plan-only / `read`、Skill `fork` 与 Hook `agent` 不建团队、双引擎 spawn、TUI / 网页 | Verified | 对应用例本次通过 |
| 4.0 | CLI `--cwd <tmp> --mock --once --yes "discover-team crew alice"` | Verified | 退出码 0。过程出现 `TeamCreate` 和队员 `alice`。主仓库 `server.py` 仍是 `print('main')`。团队目录和 `team-crew+alice` 都在 |
| 4.0 | `README.md`、`docs/design.md` | Verified | 两份文档本次已核对 |
| 4.0 | 全量 pytest | Verified | 852 passed in 331.36s |
| 4.0 | 网页三栏布局 | Verified | `App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane`。`npm run build` 成功 |

任务 1.0 实现当时 `tests/test_teams.py` 只有生命周期用例。后续任务把共享任务、队员和 Coordinator 用例补进同一文件，所以本次复跑该文件是 21 passed，不是实现当时记录的 6 passed。任务 2.0 套件同理从实现当时的 28 passed 增加到 39 passed。这是用例增长，不是回归失败。

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| LOW | 第一次独立检查 Coordinator 保留工具时，把 `Agent` 算进了必须立刻出现在 `list()` 的名单。`Agent` 仍走延迟加载，发现前不在列表里。随后先 `ToolSearch`，`Agent` 可以找到。 | 不影响 Coordinator 结论。写文件工具已被去掉，只读检索和 `Bash` 仍在。 | 不必改产品代码。`Agent` 继续按规格 11 延迟加载即可。 |
| LOW | 任务证明文件里的测试计数小于本次复跑计数。实现过程中后续任务往 `tests/test_teams.py` 追加了用例。 | 不影响本次通过结论。本次以复跑输出为准。 | 不必回写历史证明。若要统一计数，可另开文档清理，不在本规格验证范围内改产品代码。 |
| LOW | 仓库测试没有单独断言 `shutdown_request` 后队员从花名册移除。本次独立复跑了这条路径：发送成功，队员从花名册消失，线程句柄停止。 | 功能本身成立。自动化回归对这条关闭路径覆盖偏少。 | 如需把关闭路径锁进回归，可另加测试，不阻塞本次验证。 |
| LOW | 规格 13 和规格 14 的实现、规格文档和本验证报告都还没有提交。HEAD 仍是 `773efcb`。工作区同时留着规格 13 的未提交改动。 | 不影响本次功能复核。合并前需要分开或按用户要求纳入提交范围。 | 提交时不要把规格 13 和规格 14 混在一次提交里，除非用户明确要求。 |
| LOW | 工作区仍有未跟踪的 `.cursor/`、`evaluation/reports/` 和 `mcp-server.pid`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 14。 |
| LOW | 本机技能目录缺少 Phase 4 参考文件。本次改按仓库既有验证报告格式执行。 | 验证步骤没有对照那份缺失模板逐条勾选。 | 不影响本次对规格 14 的功能复核结论。 |
| LOW | CLI mock 启动时仍出现 Hugging Face 未认证提示和权重加载进度。这是现有记忆检索启动噪音，不是团队路径失败。 | `--once` 退出码仍是 0，团队工具调用成功。 | 保持现状即可。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 14 的核心改动都能映射到本规格任务，不构成 GATE D1。覆盖矩阵没有 Unknown 或 Partial，所以总体结果是 PASS。证明过程没有发现真实密钥、令牌或密码。非目标保持成立：不做 tmux 后端，不做 iTerm2 后端，不做 Pane 唤醒或独立 CLI 队员进程，不引入 `.mewcode/`，不把网页文件树切到队员 Worktree，不做内置 merge / cherry-pick 工具，不让 Skill `fork` 和 Hook `agent` 自动建团队，不改普通 SubAgent 的星型通信，不让队员再调用 `Agent`，不新增 `/coordinator`，不在下次启动时自动恢复上次活动团队，不重开权限模式、MCP 审批或 Hook `command` 执行器，不回写历史规格 01 到 13 的验收记录。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`773efcb`  
对照基线：`773efcb`  
工作区：规格 11 和规格 12 已在 `773efcb` 及前一提交中。规格 13 和规格 14 的实现、规格文档都尚未提交。`.cursor/`、`evaluation/reports/` 和 `mcp-server.pid` 不在提交范围内。

本次按工作区相对 `773efcb` 的改动做映射。规格 13 的命令工具改动仍留在工作区，本次验证不把它们算作规格 14 的实现范围。

### 规格 14 直接改动的文件

核心实现：

```text
microcode/teams/__init__.py
microcode/teams/models.py
microcode/teams/manager.py
microcode/teams/shared_task.py
microcode/teams/mailbox.py
microcode/teams/registry.py
microcode/teams/spawn.py
microcode/teams/transcript.py
microcode/teams/coordinator.py
microcode/teams/messaging.py
microcode/tools/team_tools.py
microcode/tools/__init__.py
microcode/tools/task_tools.py
microcode/tools/agent_tool.py
microcode/tools/registry.py
microcode/agents/executor.py
microcode/agents/filter.py
microcode/agents/models.py
microcode/agents/tasks.py
microcode/agent/graph.py
microcode/agent/loop.py
microcode/app/main.py
microcode/hooks/invoke.py
microcode/model/mock.py
README.md
docs/design.md
```

本规格测试与支持文件：

```text
tests/test_teams.py
tests/test_agents.py
tests/test_worktree.py
tests/test_plan_only.py
tests/test_command_skills.py
tests/test_hooks.py
tests/test_tui.py
tests/test_web_commands.py
tests/test_tool_contract.py
docs/team-alignment-checklist.md
docs/team-system-design.md
docs/specs/14-spec-team-system/**
```

`graph.py` 和 `loop.py` 相对 HEAD 没有出现在本次 `git diff --name-only` 中，因为它们已经在接入 `inject_pending_notifications`；团队通知由该方法内部追加。规格 13 仍改动了 `Bash`、权限、若干测试和 `web/src/App.jsx`，这些文件继续保持未提交。

### 独立复跑的证明命令

```text
pytest tests/test_teams.py tests/test_tool_contract.py -q
28 passed in 22.37s

pytest tests/test_teams.py -q
21 passed in 30.88s

pytest tests/test_teams.py tests/test_agents.py -q
39 passed in 21.64s

pytest tests/test_teams.py tests/test_agents.py tests/test_worktree.py tests/test_plan_only.py -q
90 passed in 117.71s

pytest tests/test_teams.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py tests/test_tui.py tests/test_web_commands.py tests/test_agents.py -q
140 passed in 62.17s

pytest -q
852 passed in 331.36s (0:05:31)
```

独立检查：

```text
MODULES True
BACKEND True in-process
NO_TMUX_PROBE True
NO_CHDIR True
IDLE_500 True
APPENDIX True
LOCK_ATTEMPTS True
LOCK_STALE True
BACKOFF True
GITIGNORE True
NO_MEWCODE_DIR True
NO_MERGE_TOOL True
WEB_PANES True
README True
DESIGN True
NO_NEW_DEPS True
ALWAYS_LIFECYCLE True
NO_SEND_BEFORE True
NOT_DEFERRED True
CREATE_OK True
BACKEND_TYPE True
TEAM_DIR True
NO_HOME_TEAMS True
SECOND_CREATE True
SEND_AFTER_CREATE True
SHARED_TASK_CREATE True
SHARED_DEP True
OWNER_UNFORCED True
NEED_SUMMARY True
UNKNOWN_TO True
TO_LEAD True
TEAM_NOTIFY True
PLAN_NOT_LEAD True
SHUTDOWN_NOT_LEAD True
BROADCAST_OK True
BOB_GOT_BROADCAST True
BROADCAST_NOT_LEAD True
SUBAGENT_NO_TASK True
DELETE_OK True
SEND_HIDDEN_AFTER_DELETE True
TASK_BACK True
NO_RESTORE True
SUFFIX True
OLD_DIR_KEPT True
NONGIT_CREATE True
NONGIT_SPAWN True
UNSAFE_NAME True
DELETE_NO_TEAM True
DELETE_MISMATCH True
DELETE_ACTIVE True
DELETE_OMIT_NAME True
ASK_TEAMCREATE True
PLAN_CREATE True
READ_CREATE True
COORD_OFF_WRITE True
COORD_HIDE_WRITE True
COORD_KEEP False
COORD_PROMPT True
COORD_NO_HOT True
COORD_RESTORE True
SPAWN_OK True
SPAWN_NAME True
SPAWN_BACKEND True
WORKTREE_FLAT True
MAIN_UNCHANGED True
THREAD_ALIVE True
EPHEMERAL_NOT_TEAM True
STALE_KEEPS_TEAM True
TEAMMATE_TOOLS True
DUP_NAME True
UNNAMED_SUBAGENT True
TEAM_MISMATCH True
DIRTY_KEEP True
DISCARD_OK True
STALE_LOCK True
CONSUME_READ True
```

Coordinator 保留工具复测：

```text
WRITES_HIDDEN True
KEEP True []
FIND_AGENT_BEFORE False
FIND_AGENT_AFTER True
AGENT_IN_LIST_AFTER True
```

Fork、附录和关闭复测：

```text
FORK_SPAWN True
FORK_TYPE fork
APPENDIX_IN_TRANSCRIPT True
FORK_HISTORY True
SHUTDOWN_SEND True
SHUTDOWN_REMOVED True
HANDLE_DEAD True
```

CLI：

```text
.\.venv\Scripts\microcode.exe --cwd <tmp> --mock --once --yes "discover-team crew alice"
ONCE_EXIT 0
→ tool TeamCreate {'team_name': 'crew'}
← TeamCreate [ok]
→ tool Agent {'description': 'work in your worktree', 'prompt': 'work in your worktree', 'subagent_type': 'general', 'name': 'alice', 'team_name': 'crew'}
← Agent [ok]
{"agent_id": "36b4bb7333ab", "name": "alice", "team_name": "crew", "backend_type": "in-process", "worktree_path": "...\\team-crew+alice", "worktree_name": "team-crew/alice"}
Team teammate alice started
MAIN print('main')
TEAMS True
WORKTREE True
```

网页构建：

```text
cd web
npm run build
✓ 17 modules transformed.
✓ built in 405ms
```

### 文件检查

- 四个父任务均为 `[x]`。
- 四份任务证明都在，且先写结论再给命令输出。
- 证明输出中未发现 API key、token 或 password。
- 临时目录都指向系统临时路径。
- 历史规格 01 到 13 没有被回写。
- 网页仍是三栏布局。
- 工作区没有 `.mewcode/`。
- 没有 tmux / iTerm2 产品代码，也没有内置 merge 工具。

**验证完成时间：** 2026-12-27 04:15 PM UTC+8  
**验证执行者：** Composer
