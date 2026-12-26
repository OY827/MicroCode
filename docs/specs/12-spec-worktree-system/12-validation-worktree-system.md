# 12-validation-worktree-system.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。四个演示单元的 44 条功能需求本次全部复核为 Verified。带 `isolation: worktree` 的子 Agent 改隔离副本，主仓库同名文件不动；无变更删除并返回 `Worktree cleaned up.`；有变更保留路径和分支。
- **关键指标：**
  - 功能需求已验证：44/44（100%）
  - 证明材料可用：任务清单中的 pytest 证明本次全部复跑通过。CLI 使用仓库现有入口 `microcode.exe`
  - 变更文件与预期：规格 12 的核心改动在 `microcode/worktree/`、`Agent` 执行器、工具 cwd 与控制面分离、启动扫描、mock、`README.md` 和 `docs/design.md`。规格 11 仍是未提交前置实现

本次验证在提交 `74509a1` 之后，于仓库根目录独立复跑了任务清单中的证明命令、`git worktree list`、CLI `--mock --once --yes`、网页构建，以及全量 `pytest`。合法 slug 会在 `.microcode/worktrees/` 下创建 Worktree。子 Agent 工具 cwd 换成 Worktree 后，`git`、`run_command` 和写文件都落在该根内，指向主仓库的绝对路径写入失败。权限、Hook、Agent 定义和任务通知仍读主仓库。CLI、TUI、网页，以及图路径和 loop 路径，对同一条隔离调用给出同类保留或清理说明。启动扫描只删除过期、无变更、名称匹配临时模式的树。

技能目录里没有 Phase 4 参考文件。本次按本仓库规格 01 至 11 的验证报告格式执行：独立复跑证明、按功能需求建覆盖矩阵、记录 git 状态，并写出通过或失败结论。验证过程不改产品代码。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 新增 `microcode/worktree/`，至少拆出模型、slug、管理器、创建后设置、变更检测、清理和上下文通知。`Agent` 执行器只通过该模块创建、进入和清理 Worktree | Verified | 目录含 `models.py`、`slug.py`、`manager.py`、`setup.py`、`changes.py`、`cleanup.py`、`notice.py`，另有 `gitcmd.py` 和 `finish.py`。`executor.py` 调用 `get_manager`、`generate_worktree_name` 和 `finish_agent_worktree` |
| FR-2 slug 不能为空，总长不超过 64。可用 `/` 分段。每段只允许字母、数字、`.`、`_`、`-`。禁止空段、`.`、`..`。`flatten_slug` 把 `/` 换成 `+`。目录名用展平后的 slug。分支名是 `worktree-<flatSlug>` | Verified | `test_validate_and_flatten_slug`；独立检查 `SLUG_DOT True`、`SLUG_SPACE True`、`SLUG_OK_SLASH True`。创建 `agent-3f2b1c0a` 后分支为 `worktree-agent-3f2b1c0a` |
| FR-3 子 Agent 使用的临时名是 `agent-` 加 8 位小写 hex。过期清理匹配 `^agent-[0-9a-f]{8}$` | Verified | `generate_worktree_name`；独立检查 `EPHEMERAL True`。`is_ephemeral_name` 使用该正则。`test_stale_cleanup_filters` 保留 `keep-manual` |
| FR-4 Worktree 放在主仓库 `.microcode/worktrees/<flatSlug>/`。路径必须落在该目录内 | Verified | `test_create_worktree_under_microcode`；`test_invalid_slug_does_not_create_outside_repo`。`_ensure_inside` 拒绝逃出该根的路径 |
| FR-5 创建前校验 slug。同名已在管理器中则失败。若目录已存在且能从 `.git` 指针读出 HEAD SHA，走快速恢复，不先跑 `git worktree add`。否则在主仓库执行 `git worktree add -B <branch> <path> <base>`。`base` 默认 `HEAD` | Verified | `manager.create` 先校验再恢复或 `worktree add -B`。`test_fast_restore_skips_worktree_add` |
| FR-6 所有由管理器发起的 git 命令应设置 `GIT_TERMINAL_PROMPT=0`、空 `GIT_ASKPASS`，并丢弃 stdin | Verified | `gitcmd.py` 的 `git_env` 和 `stdin=subprocess.DEVNULL`。独立检查 `GIT_PROMPT True`、`GIT_ASKPASS True` |
| FR-7 当前目录不是 Git 仓库，或 `git worktree add` 失败时，该次创建失败，主工作区文件保持原样 | Verified | `test_create_fails_outside_git_repo`；`test_non_git_isolation_leaves_files`；`tests/test_agents.py` 在非 Git 临时目录调用 `isolation: worktree` 失败且不建树 |
| FR-8 并发创建用线程锁保护 | Verified | `WorktreeManager._lock`。独立检查并发创建 `agent-aaa00000` 和 `agent-aaa00001`：`CONCURRENT [] True True`。`test_parallel_worktree_agents_do_not_clash` |
| FR-9 `has_worktree_changes` 检查未提交修改和新 commit。任一成立即为有变更。git 命令失败时视为有变更 | Verified | `test_change_detection_and_fail_closed` |
| FR-10 删除前若未显式丢弃变更，且存在未提交修改或新 commit，应拒绝删除。自动清理走同一套变更检查 | Verified | `test_remove_rejects_dirty_worktree`。自动清理对设置文件和依赖链接按任务 3.5 视为无有效变更；有源文件改动时保留 |
| FR-11 `.gitignore` 应继续忽略 `.microcode/*`。`.microcode/worktrees/` 保持忽略，不入库 | Verified | `test_gitignore_keeps_worktrees_ignored`。独立检查 `git check-ignore` 命中 `.gitignore:1:.microcode/` |
| FR-12 仅新建时做创建后设置。快速恢复跳过。四步全部 best-effort：失败只记警告，不中断创建 | Verified | `test_fast_restore_skips_post_creation_setup`；`test_setup_copy_failure_is_warning` |
| FR-13 本地配置至少复制主仓库已存在的 `.microcode/permissions.local.yaml`、`.microcode/hooks.local.yaml`、`.microcode/mcp.json`。不默认复制 `.env` | Verified | `test_new_worktree_copies_local_config_but_not_env` |
| FR-14 主仓库若存在 `.husky/` 或自定义 `core.hooksPath`，把同一路径写到该 Worktree 的 git config。都没有时回退 `.git/hooks` | Verified | `test_hooks_path_uses_worktree_config`。设置走 `extensions.worktreeConfig` 和 `git config --worktree`，避免改主仓库共享配置 |
| FR-15 依赖目录链接默认名单为 `.venv`、`venv`、`node_modules`、`vendor`。源存在且目标不存在时创建链接。Windows 先尝试目录 symlink，权限不足时再试 directory junction。两种都失败时记录警告，不整目录复制 | Verified | `test_dependency_dir_is_linked_or_warns` |
| FR-16 若主仓库根有 `.worktreeinclude`，按 gitignore 语法，把匹配到的已忽略文件复制进 Worktree。`.env` 只有写进这份名单才会复制 | Verified | `test_worktreeinclude_copies_env` |
| FR-17 不 `chdir` 进程目录。主进程 cwd 保持启动目录 | Verified | `test_tool_cwd_write_stays_inside_worktree` 断言 `os.getcwd()` 不变 |
| FR-18 Worktree 子 Agent 的工具工作目录是 Worktree 路径。`resolve_tool_path`、`run_command`、`git` 都在该路径下执行，且不能逃出该根 | Verified | 写入只改 Worktree 内 `server.py`；主仓库绝对路径写入失败。独立检查 `GIT_STATUS_OK True`、`RUN_CWD True`，`run_command` 的 cwd 是 Worktree 路径 |
| FR-19 控制面根目录仍是主仓库路径：`PermissionStore`、Hook 运行时、`get_loader`、`get_task_manager`、`inject_pending_notifications`、会话和 tape 都继续用主仓库。子图路径不得把现有单一 `cwd` 直接改成 Worktree | Verified | `test_graph_tool_cwd_keeps_control_plane_on_parent`。图路径 `cwd` 仍是主仓库，`tool_cwd` 另传。`invoke_tool` 用 `control_root()` 取 Hook 运行时。`task_tools.py` 用控制面 cwd 取任务表 |
| FR-20 Worktree 子 Agent 不挂主会话的 `WriteCheckpoint`。主会话 `/undo` 继续只恢复主工作区 | Verified | `_child_context` 在隔离时把 `checkpoint` 设为 `None`。`test_undo_does_not_apply_worktree_writes_to_parent` |
| FR-21 主会话、网页文件树、主 Agent 工具仍用原来的工作区根 | Verified | loop 主路径 `ToolContext.cwd` 仍是工作区根。网页 `/api/tree` 和 `/api/file` 绑定启动时的 `root`。`web/src/App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane` |
| FR-22 调用参数 `isolation` 为 `worktree`，或调用未要求隔离但定义里的 `isolation` 为 `worktree` 时，启用 Worktree。调用显式传入空值不能关掉定义里的 `worktree`。定义和调用都没有要求时，继续在主工作区执行 | Verified | `test_agent_isolation_writes_worktree_and_keeps_changes`；`test_definition_isolation_and_empty_call_cannot_disable`；`test_unisolated_agent_keeps_main_workspace` |
| FR-23 传入 `team_name` 时仍然明确失败，不走团队路径 | Verified | `test_include_escape_invalid_mode_and_team_name_are_rejected`；独立检查 `TEAM True True` |
| FR-24 规格 11 中“传入 `isolation: worktree` 时应明确失败，不创建工作树”由本条取代。现有断言 Worktree 被拒绝的测试应改成新行为 | Verified | Git 仓库中的隔离调用现在真正建树。`tests/test_agents.py` 仍覆盖非 Git 目录失败，不再要求 Git 仓库拒绝 `isolation: worktree` |
| FR-25 启用时先创建 Worktree，再按原来的 Fork 或定义式执行。Fork 只有显式 `isolation: worktree` 才隔离，默认仍在主工作区 | Verified | `test_fork_isolation_default_and_explicit` |
| FR-26 内置 `explore` / `plan` / `general` / `verification` 不改默认 `isolation`。需要隔离时由调用方传入，或由项目定义写上该字段 | Verified | 四份内置 Markdown 都没有 `isolation:`。独立检查 explore / plan / general 的 isolation 为空字符串 |
| FR-27 启动时把 `[WORKTREE CONTEXT]` 加到子任务文本前面。通知至少包含：当前在独立 Git Worktree 中、Worktree 路径、主仓库路径、父对话中的路径需要翻译、编辑前重新读取文件。定义式和 Fork 都要加这段通知 | Verified | `notice.py` 含这五项。`test_agent_isolation_writes_worktree_and_keeps_changes` 断言子任务含该标签和主仓库路径。Fork 隔离路径调用 `_prepend_notice` |
| FR-28 前台 Worktree 子 Agent 仍由主循环等待。后台和 Fork 立即返回任务 id，Worktree 保持到任务结束。前台超过 120 秒转后台时，不销毁已经创建的 Worktree | Verified | 定义式隔离测试等到摘要后才断言保留或清理。Fork 立即返回。`test_timeout_keeps_worktree_until_child_finishes` |
| FR-29 取消当前回时，停止该前台子 Agent，然后走自动清理。有变更则保留 | Verified | `test_cancel_cleans_unchanged_worktree`。独立检查：先写入 Worktree 内 `server.py` 再取消，`RAISED True`、`KEPT 1`、主仓库仍是 `print('main')` |
| FR-30 plan-only 下继续只放行只读 Explore / Plan。即使传入 `isolation: worktree`，Fork、`general`、Verification 仍拦截。只读 Explore / Plan 若被要求 Worktree，可以创建 | Verified | `tests/test_plan_only.py` 拦截带 isolation 的 `general` 和 Fork，且不建树。独立检查 plan-only 下 Explore 带 isolation：`PLAN_EXPLORE True`、`PLAN_EXPLORE_CLEANED True` |
| FR-31 Skill `fork` 和 Hook `agent` 不自动建 Worktree。它们仍走现有底座和原来的步数上限 | Verified | `test_fork_none_hides_main_history_and_returns_assistant` 断言没有 `.microcode/worktrees/`。`test_agent_action_cannot_nest_and_respects_plan_only` 同样断言未建树。Skill / Hook 仍走 `run_skill_or_hook_agent` |
| FR-32 子 Agent 结束后，若有未提交修改，由管理器在该 Worktree 内提交。提交说明包含子 Agent 类型和任务名。提交前排除 `.env`。若只有被忽略文件的变化，按无有效变更处理。子 Agent 自己已经 commit 过的，管理器不再重复提交。这次提交由管理器发起，不经过模型的 `git` 工具审批 | Verified | 独立检查保留树最新说明为 `microcode: general editor`。`test_manager_commit_excludes_env`；`test_manager_does_not_recommit_child_commit`。`finish.py` 直接调用 `run_git`，不走模型 `git` 工具 |
| FR-33 自动清理只针对子 Agent 创建的临时 Worktree。无未提交修改且无新 commit 则删除目录和分支；否则保留 | Verified | `test_clean_worktree_is_removed`；有改动的隔离写入测试保留目录。过期清理另外只处理临时名 |
| FR-34 返回给主 Agent 的结果在摘要后追加固定说明。无变更并已删除时追加 `Worktree cleaned up.`。有变更并保留时追加 `Worktree kept at <path> on branch <branch>. Review before merge.` | Verified | 清理和保留测试都断言固定措辞。CLI 证明输出含实际路径和分支 |
| FR-35 不提供内置 merge。主 Agent 如需合并，使用现有 `run_command`，并走现有审批 | Verified | 工具表没有 `merge` 或 `worktree`。独立检查 `NO_MERGE_TOOL True` |
| FR-36 后台工具白名单不因 Worktree 放宽。后台子 Agent 仍不能调用 `Agent` 或 `Task*` | Verified | `test_background_whitelist_still_hides_agent` |
| FR-37 子 Agent 内部工具继续走共用 `invoke_tool` | Verified | 图路径工具节点调用 `invoke_tool`。Worktree 写入 Hook 测试走该入口 |
| FR-38 CLI、TUI 进程启动时，以及网页服务启动时，扫一次 `.microcode/worktrees/`。第一期不做常驻清理循环 | Verified | `main.py` 在 `start_process_hooks` 后调用一次 `cleanup_stale_worktrees`。TUI 走同一 CLI 启动路径。网页 lifespan 启动时扫一次。`test_cli_startup_cleans_stale_worktree`；`test_web_startup_cleans_stale_worktree`。`repl.py` 没有清理循环 |
| FR-39 过期清理顺序为：名称匹配临时模式；跳过仍在运行的树；未满 24 小时跳过；有未提交修改或新 commit 则保留；有未推送 commit 则保留；其余删除目录和分支 | Verified | `cleanup_stale_worktrees` 按该顺序过滤。`test_stale_cleanup_filters`；`test_stale_cleanup_keeps_in_use_and_unpushed` |
| FR-40 删除 `git worktree remove --force` 之后，短暂等待再 `git branch -D`。失败则重试，仍失败就留下并记警告 | Verified | `remove_worktree` 重试 3 次，remove 成功后等待再删分支。过期清理捕获异常并写 stderr 警告 |
| FR-41 CLI `--once`、TUI、网页对同一条带 `isolation: worktree` 的定义式 `Agent` 调用应给出同类摘要，并带上清理或保留说明 | Verified | CLI 证明含 `Worktree kept at`。`test_tui_worktree_agent_returns_cleanup_summary`；`test_web_worktree_agent_returns_cleanup_summary` |
| FR-42 图路径和 loop 路径都接入 Worktree 隔离。子 Agent 内部继续固定走图路径 | Verified | `test_graph_and_loop_isolate_worktree_writes`。`run_isolated_agent` 固定调用 `run_graph_turn` |
| FR-43 现有权限审批、取消、超时、MCP、plan-only、Skill `fork`、Hook、规格 07 压缩和规格 11 子 Agent 行为，不因 Worktree 而放宽或收紧。未要求隔离的 `Agent` 调用保持规格 11 的主工作区行为 | Verified | 回归套件 232 passed。全量 `pytest` 809 passed。`test_unisolated_agent_keeps_main_workspace` |
| FR-44 `README.md` 应说明 Worktree 目录、`isolation: worktree`、结束后保留或清理，以及合并不做内置工具。`docs/design.md` 应补一句：Worktree 子 Agent 改的是隔离副本；主会话 `/undo` 不恢复 Worktree 内文件 | Verified | 两份文档本次已核对 |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、默认 LangGraph 路径和现有 session JSON。Worktree 主路径集中在 `microcode/worktree/`。不 `chdir`，不引入 `.mewcode/` |
| 测试模式 | Verified | 新测试在 `tests/test_worktree.py`；证明使用临时 Git 仓库、脚本模型和 `--mock`；不调用真实模型 |
| 质量门 | Verified | 全量 `pytest`：809 passed。`web` 下 `npm run build` 成功 |
| 文档 | Verified | 规格、任务、审计、四份证明和本验证报告都在。`README.md` 和 `docs/design.md` 已更新 |
| 依赖 | Verified | 继续使用已有 Git 子进程和 PyYAML，没有新增第三方依赖 |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_worktree.py -q` | Verified | 32 passed in 47.76s。该文件现在也包含后续任务用例 |
| 1.0 | 合法 slug 创建、非法 slug 失败、快速恢复、变更检测、删除保护 | Verified | 对应用例本次通过 |
| 1.0 | 临时仓库创建 `agent-3f2b1c0a` 后 `git worktree list` | Verified | 列出主仓库和 `.microcode/worktrees/agent-3f2b1c0a`，分支 `worktree-agent-3f2b1c0a` |
| 2.0 | `pytest tests/test_worktree.py tests/test_hooks.py tests/test_checkpoint.py -q` | Verified | 81 passed in 54.59s |
| 2.0 | 本地配置复制、不默认复制 `.env`、`.worktreeinclude`、依赖链接、显式 cwd、Hook 和 `/undo` | Verified | 对应用例本次通过 |
| 3.0 | `pytest tests/test_worktree.py tests/test_agents.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py -q` | Verified | 99 passed in 56.98s |
| 3.0 | 调用或定义 isolation、Fork、`team_name`、通知、保留或清理、plan-only、Skill / Hook 不建树、并行互不影响 | Verified | 对应用例本次通过 |
| 4.0 | `pytest tests/test_worktree.py tests/test_agents.py tests/test_web_commands.py tests/test_tui.py -q` | Verified | 94 passed in 57.80s |
| 4.0 | 过期扫描、双引擎隔离、TUI / 网页摘要 | Verified | 对应用例本次通过 |
| 4.0 | CLI `--mock --once --yes "discover-agent-worktree general /write server.py::changed"` | Verified | 退出码 0。先 `ToolSearch`，再以 `'isolation': 'worktree'` 调用 `general`。主仓库 `server.py` 仍是 `print('main')`，Worktree 内写成 `changed` |
| 4.0 | 权限、取消、MCP 审批和压缩回归 | Verified | 232 passed in 44.50s |
| 4.0 | 全量 pytest | Verified | 809 passed in 204.22s |
| 4.0 | `README.md` 和 `docs/design.md` | Verified | README 写明目录、isolation、保留或清理和不合入内置工具。design 写明隔离副本和 `/undo` 边界 |
| 4.0 | 网页三栏布局 | Verified | `App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane`。`npm run build` 成功 |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| LOW | 规划期 Relevant Files 没有列出 `microcode/tools/task_tools.py`。该文件现用控制面 cwd 查找任务表。 | 文件清单和实际改动不完全重合。任务 2.6 已要求任务表继续用主仓库路径。 | 如需清单一致，可补上该文件。 |
| LOW | 任务 1.0 证明当时记录 `tests/test_worktree.py` 为 8 passed。本次同一命令是 32 passed，因为后续任务把用例加进了同一文件。 | 证明计数和当前文件内容不完全相同，功能复核仍可通过。 | 不必回改旧证明；以本次复跑结果为准。 |
| LOW | 没有远端时，`has_unpushed_commits` 返回 False。过期清理仍会因新 commit 或未提交修改保留目录。 | 不影响“有未推送 commit 则保留”在有远端时的行为。本地无远端仓库也能清掉真正无变更的过期树。 | 保持现状即可。若要文案更严，可在说明里写明无远端时不把本地 commit 当成未推送。 |
| LOW | 规格 11 和规格 12 的实现、规格文档和本验证报告都还没有提交。HEAD 仍是 `74509a1`。 | 不影响本次功能复核。合并前需要把前置规格 11 和本规格一起纳入提交范围。 | 提交时带上规格 11 和规格 12 的实现与文档，不要带上本地产物。 |
| LOW | 工作区仍有未跟踪的 `.cursor/`、`evaluation/reports/` 和 `mcp-server.pid`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 12。 |
| LOW | 本机技能目录缺少 Phase 4 参考文件。本次改按仓库既有验证报告格式执行。 | 验证步骤没有对照那份缺失模板逐条勾选。 | 不影响本次对规格 12 的功能复核结论。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 12 的核心改动都能映射到本规格任务或规格 11 前置实现，不构成 GATE D1。覆盖矩阵没有 Unknown 或 Partial，所以总体结果是 PASS。证明过程没有发现真实密钥、令牌或密码。非目标保持成立：不做团队路径、主会话进入 Worktree、手动 `/worktree create`、内置 merge、网页文件树切换、`.mewcode/`、按 Agent 文件缓存；Skill `fork` 和 Hook `agent` 不自动隔离；内置类型默认 isolation 为空；`git` 工具动作仍是 `status` / `diff` / `log` / `add` / `commit`。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`74509a1`  
对照基线：`74509a1`  
工作区：规格 11 和规格 12 的实现、规格文档和本验证报告尚未提交。`.cursor/`、`evaluation/reports/` 和 `mcp-server.pid` 不在提交范围内。

本次按工作区相对 `74509a1` 的改动做映射。规格 11 文件视为已验证前置，不记为规格 12 的范围外核心改动。

### 规格 12 直接改动的文件

核心实现：

```text
microcode/worktree/__init__.py
microcode/worktree/models.py
microcode/worktree/slug.py
microcode/worktree/gitcmd.py
microcode/worktree/manager.py
microcode/worktree/setup.py
microcode/worktree/changes.py
microcode/worktree/cleanup.py
microcode/worktree/finish.py
microcode/worktree/notice.py
microcode/agents/executor.py
microcode/tools/agent_tool.py
microcode/tools/task_tools.py
microcode/tools/registry.py
microcode/agent/graph.py
microcode/agent/loop.py
microcode/hooks/invoke.py
microcode/app/main.py
microcode/server/app.py
microcode/model/mock.py
.gitignore
README.md
docs/design.md
```

本规格测试与支持文件：

```text
tests/test_worktree.py
tests/test_agents.py
tests/test_plan_only.py
tests/test_command_skills.py
tests/test_hooks.py
tests/test_checkpoint.py
tests/test_tui.py
tests/test_web_commands.py
docs/worktree-system-design.md
docs/specs/12-spec-worktree-system/**
```

### 独立复跑的证明命令

```text
pytest tests/test_worktree.py -q
32 passed in 47.76s

pytest tests/test_worktree.py tests/test_hooks.py tests/test_checkpoint.py -q
81 passed in 54.59s

pytest tests/test_worktree.py tests/test_agents.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py -q
99 passed in 56.98s

pytest tests/test_worktree.py tests/test_agents.py tests/test_web_commands.py tests/test_tui.py -q
94 passed in 57.80s

pytest tests/test_permission_alignment.py tests/test_permissions.py tests/test_permission_rules.py tests/test_turn_cancel.py tests/test_external_cancel.py tests/test_tool_timeout.py tests/test_plan_only.py tests/test_mcp.py tests/test_mcp_alignment.py tests/test_context_alignment.py tests/test_compact.py tests/test_command_skills.py tests/test_hooks.py tests/test_agents.py tests/test_git.py -q
232 passed in 44.50s

pytest -q
809 passed in 204.22s (0:03:24)
```

独立检查：

```text
SLUG_DOT True
SLUG_SPACE True
SLUG_OK_SLASH True
EPHEMERAL True
GIT_PROMPT True
GIT_ASKPASS True
NOTICE True True
BUILTIN_ISO explore ''
BUILTIN_ISO plan ''
BUILTIN_ISO general ''
GIT_STATUS_OK True
RUN_CWD True
TEAM True True
PLAN_EXPLORE True
PLAN_EXPLORE_CLEANED True
COMMIT_MSG microcode: general editor
KEPT_NOTE True
PARENT_UNCHANGED True
CONCURRENT [] True True
MAIN_CLEANUP True
WEB_CLEANUP True
NO_REPL_LOOP_CLEANUP True
GIT_ACTIONS ('status', 'diff', 'log', 'add', 'commit')
NO_WORKTREE_ACTION True
NO_MERGE_TOOL True
MEWCODE False
CANCEL_AFTER_WRITE RAISED True KEPT 1 PARENT print('main') CHILD print('child')
```

CLI：

```text
临时仓库创建 agent-3f2b1c0a
git worktree list
C:/Users/83596/AppData/Local/Temp/mc-wt-list-jxz719r7                                     5af69a5 [master]
C:/Users/83596/AppData/Local/Temp/mc-wt-list-jxz719r7/.microcode/worktrees/agent-3f2b1c0a 5af69a5 [worktree-agent-3f2b1c0a]
git check-ignore -v .microcode/worktrees/agent-3f2b1c0a
.gitignore:1:.microcode/	.microcode/worktrees/agent-3f2b1c0a

.\.venv\Scripts\microcode.exe --cwd <tmp> --mock --once --yes "discover-agent-worktree general /write server.py::changed"
CLI_EXIT 0
→ tool ToolSearch {'query': 'select:Agent'}
→ tool Agent {'description': '/write server.py::changed', 'prompt': '/write server.py::changed', 'subagent_type': 'general', 'isolation': 'worktree'}
→ tool general/write_file {'path': 'server.py', 'content': 'changed'}
Worktree kept at C:\Users\83596\AppData\Local\Temp\mc-wt-cli-6c0_wvl5\.microcode\worktrees\agent-e96d554a on branch worktree-agent-e96d554a. Review before merge.
PARENT "print('main')\\n"
CHILD 'changed'
```

网页构建：

```text
cd web
npm run build
✓ 17 modules transformed.
✓ built in 169ms
```

### 文件检查

- 四个父任务均为 `[x]`。
- 四份任务证明都在，且先写结论再给命令输出。
- 证明输出中未发现 API key、token 或 password。任务 2 证明里的 `SECRET=demo` 是临时仓库演示值。
- 临时目录都指向系统临时路径。
- 工作区没有 `.mewcode/`。
- 网页仍是三栏布局。

**验证完成时间：** 2026-12-26 8:55 PM UTC+8  
**验证执行者：** Composer
