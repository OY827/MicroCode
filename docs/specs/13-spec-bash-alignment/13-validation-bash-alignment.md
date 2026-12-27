# 13-validation-bash-alignment.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。三个演示单元的 33 条功能需求本次全部复核为 Verified。工具表只注册 `Bash`。命令经过系统 shell，串联 `echo hi && echo bye` 能跑出两段输出。流式输出、取消、超时、`cwd`、后台收取、现有黑名单和旧 `run_command(...)` 规则都还在。自定义 Agent 定义和 Hook 条件里的旧名字按规格不映射。
- **关键指标：**
  - 功能需求已验证：33/33（100%）
  - 证明材料可用：任务清单中的 pytest 证明本次全部复跑通过。CLI 使用仓库现有入口 `microcode.exe`
  - 变更文件与预期：规格 13 的核心改动在命令工具改名与 shell 启动、整行黑名单、`Bash(...)` 权限规则、子 Agent / Hook / 重放 / 提示词 / 三端入口，以及 `README.md`、`docs/design.md`、`docs/hook-system-design.md`

本次验证在提交 `773efcb` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI `/cmd`、`--mock --once --yes`、网页构建，以及全量 `pytest`。Windows 上 `COMSPEC` 是 `C:\Windows\system32\cmd.exe`，串联命令走系统默认 shell。前台命令在结束前就能看到第一段增量输出。`git status && git push --force` 和 `curl` 管道到 shell 在询问前失败。`ask` 下 `git status` 不询问，带控制符的命令要询问。旧 `deny: run_command(git status)` 仍拦住 `Bash`。`Bash(echo *)` 可以放行 `echo hello`，不能自动放行 `echo hello && echo world`。CLI、TUI、网页，以及图路径和 loop 路径，对同一条 `Bash` 串联给出同类成功结果。

技能目录里没有 Phase 4 参考文件。本次按本仓库规格 01 至 12 的验证报告格式执行：独立复跑证明、按功能需求建覆盖矩阵、记录 git 状态，并写出通过或失败结论。验证过程不改产品代码。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 命令工具名从 `run_command` 改为 `Bash`。工具表只注册 `Bash`，不再向模型暴露 `run_command`，也不把 `run_command` 做成模型可见别名 | Verified | 独立检查 `HAS_BASH True`、`NO_RUN_COMMAND True`。`bash_tool.name` 是 `Bash`。`test_builtin_registry_lists_spec_tool_names` 含在 66 passed 中 |
| FR-2 `Bash` 必填参数是 `command`。可选参数是 `timeout`、`cwd`、`background`。未传 `timeout` 时默认 30 秒；小于 1 失败；大于 120 按 120 秒执行。工具执行层兜底仍为 120 秒加现有宽限 | Verified | 独立检查 `SCHEMA_PARAMS True`、`TIMEOUT_DEFAULT True`、`TIMEOUT_LT1 True`、`TIMEOUT_CLAMP True`、`INTERNAL_TIMEOUT True`。`execution_timeout_seconds("Bash")` 为 125 |
| FR-3 `cwd` 未传时使用当前工具工作目录。传入时按现有 `resolve_tool_path` 解析，并且不能逃出该根。Worktree 子 Agent 的 `Bash` 默认在该 Worktree 路径执行 | Verified | 独立检查 `CWD_INSIDE True`、`CWD_ESCAPE True`。`test_bash_cwd_stays_inside_worktree` 含在 156 passed 中 |
| FR-4 `background=true` 时立刻返回 job id，之后用 `await_job` 收取。前台和后台都把 `command` 交给系统 shell，不得一个走 argv、一个走 shell | Verified | 独立检查 `BG_JOB True`、`BG_AWAIT True`，后台串联 `echo hi && echo bye` 收到两段输出。前台 `run_streaming(command=...)` 使用 `shell=True`。`jobs.start` 在未传 argv 时 `shell=True`。`Bash` 后台启动不再传入 argv |
| FR-5 系统 shell 按平台默认选择：POSIX 使用 `/bin/sh`；Windows 使用系统默认 shell，即 `cmd.exe` / `COMSPEC`。本次不优先查找 Git Bash，也不固定 PowerShell | Verified | 独立检查 `PLATFORM True nt`、`COMSPEC True C:\Windows\system32\cmd.exe`。`process.py` 对命令字符串只设 `shell=True`，没有 `executable=`。本机证明使用 `cmd.exe` 能执行的 `&&`，不依赖 Git Bash |
| FR-6 前台 `Bash` 运行期间持续交出已经读到的 stdout 和 stderr。结束后再给出与现在一致的完整摘要：`exit_code`、stdout、stderr，超过 8000 字符截断。非零退出码算失败 | Verified | 独立检查 `STREAM_BEFORE_DONE True`、`TRUNCATE True`、`NONZERO_FORMAT True`、`MAX_OUTPUT True`。`test_foreground_command_streams_before_exit` 和 `test_bash_nonzero_exit_is_error` 含在 1.0 套件中 |
| FR-7 用户取消本轮，或前台命令到达超时时，系统应立刻结束该 shell 及其子进程，已读输出保留。超时失败与用户取消应能区分 | Verified | `test_foreground_command_cancel_kills_process`、`test_foreground_command_timeout_kills_process`。超时文案含 `timed out`。取消走 `TurnCancelled` |
| FR-8 `await_job` 等待超时后仍返回现有“仍在运行”结果，不因这次等待超时结束后台进程 | Verified | `test_await_job_timeout_leaves_process_running`、`test_await_job_timeout_still_running` |
| FR-9 `/cmd` 继续作为人手快捷方式，内部改为调用 `Bash`。不新增 `/bash` | Verified | 独立检查 `CMD_BASH True`、`NO_BASH_SHORTCUT True`。CLI REPL `/cmd echo hi && echo bye` 过程行是 `Bash [ok]`。命令表和 `microcode/` 没有 `/bash` |
| FR-10 `git` 和 `test_runner` 继续作为独立工具，不并进 `Bash` | Verified | 独立检查 `HAS_GIT True`、`HAS_TEST_RUNNER True`。`git._run_git` 仍传入 `["git", *args]`。`test_runner` 仍把 argv 列表交给 `run_streaming` |
| FR-11 执行 `Bash` 前继续硬拦截。空命令和多行命令继续拒绝。现有黑名单至少包括：`rm -rf`、Windows 递归删除、`chmod 777`、`git reset --hard`、`git clean`、`git push --force`、PowerShell 编码执行，以及 `format`、`mkfs`、`fdisk`、`diskpart`、`dd`、`shutdown`、`reboot`、fork bomb | Verified | 独立检查 `EMPTY_REFUSE True`、`MULTILINE_REFUSE True`。`test_refuse_destructive_git_and_rm`、`test_refuse_remaining_hard_blocks` |
| FR-12 黑名单改为在整行上检查。`echo ok && git push --force` 仍须在询问前失败。`yes`、白名单和 allow 都不能打开黑名单 | Verified | 独立检查 `FORCE_ON_LINE True`、`FORCE_BEFORE_ASK True`，审批次数为 0。`test_chained_force_push_and_curl_pipe_fail_before_ask`、`test_blacklist_survives_allow` |
| FR-13 经过 shell 后，不再仅仅因为出现管道、串联或重定向就拒绝。普通 `git push` 仍不得被黑名单拒绝 | Verified | 独立检查 `CHAIN_ALLOWED True`、`PIPE_ALLOWED True`、`GIT_PUSH_OK True`、`CHAIN_RUN True`。`test_ordinary_git_push_is_not_blacklisted`、`test_bash_runs_shell_chain` |
| FR-14 规格 05 要求继续失败、且原先主要靠拒绝管道或重定向拦住的模式，改由整行黑名单拦住，不得进入审批。至少包括 curl 或 wget 管道到 shell，以及重定向覆盖磁盘设备 | Verified | 独立检查 `CURL_PIPE True`、`WGET_PIPE True`、`DISK_REDIR True`、`CURL_BEFORE_ASK True` |
| FR-15 白名单继续只作用于 `Bash`，名单项和匹配方式保持规格 05。命令中若出现规格 05 控制符，不得按白名单放行。`git status` 接管道时在 `ask` 下要询问 | Verified | `registry.approve` 只在 `tool == "Bash"` 且 `is_safe_command` 时自动放行。独立检查 `SAFE_GIT True`、`SAFE_PIPE_NOT True`、`ASK_SAFE True`（询问 0 次）、`ASK_PIPE True`（询问 1 次）。`test_whitelist_pipe_still_asks` |
| FR-16 判定顺序保持：黑名单；无效规则和 deny；`read` 拒绝全部 `Bash`；规则 allow；白名单；`yes`；询问 | Verified | `Bash._run` 先 `refuse_command`，再 `approve`。`approve` 内先处理规则 error / deny，再 `read`，再 allow，再白名单，再 `yes`，最后询问。黑名单命令在 `yes` 和 allow 下仍不进入审批 |
| FR-17 新规则使用 `Bash(...)`。`/permissions` 和新的始终允许写入 `Bash(...)`。始终允许继续写入该次调用的完整命令，不改成前缀加 `*` | Verified | 独立检查 `ALWAYS_WRITES_BASH True`，写入 `Bash(python -c "print(1)")`。`test_always_remembers_command` 断言同一完整规则 |
| FR-18 已保存的 `run_command(...)` 继续命中，读入后按 `Bash` 判断。解析器接受 `Bash(...)`，不再把 `Bash` 当成非法别名 | Verified | 独立检查 `RULE_BASH True`、`RULE_OLD True`。`test_bash_rule_is_accepted_and_run_command_maps_to_bash` |
| FR-19 没有 `*` 或 `?` 的 allow 规则按整句精确匹配。用户始终允许过的完整命令，包括带 `&&` 的命令，下次可以自动放行 | Verified | 独立检查 `EXACT_CHAIN True`，询问 0 次。`test_wildcard_allow_skips_shell_control_and_exact_allow_keeps_chain` |
| FR-20 带 `*` 或 `?` 的 allow 规则只自动放行没有上述 shell 控制符的命令。`Bash(git *)` 不能放行 `git status && curl ...` | Verified | 独立复测 `WILD_ECHO True 0`、`WILD_ECHO_CHAIN True 1`。`test_wildcard_allow_skips_shell_control_and_exact_allow_keeps_chain` 在 Git 仓库里断言 `Bash(git *)` 放行 `git status -sb`，不自动放行 `git status && echo hi` |
| FR-21 deny 规则继续按整行匹配。`deny: run_command(git status)` 仍能拦住对应的 `Bash` 调用 | Verified | 独立检查 `OLD_DENY True`，输出 `Permission denied by local rule` |
| FR-22 `read` 继续拒绝全部 `Bash`，包括白名单命令 | Verified | 独立检查 `READ_BLOCK True`。`test_whitelist_read_mode_blocks_pwd` |
| FR-23 路径沙箱继续只约束内置文件工具。shell 重定向写文件，与现在命令进程写文件同一边界。本次不加 OS 级沙箱或 cgroup | Verified | 独立检查 `SHELL_WRITE True`、`NO_CGROUP True`。`microcode/` 没有 cgroup 或 OS sandbox 实现。文件工具路径逃逸测试仍在 1.0 套件中 |
| FR-24 Explore 继续只能跑 `git` 的 `status` / `diff` / `log`，以及通过 `is_safe_command()` 的 `Bash`。不能跑带 shell 控制符的命令，也不能 `git add` / `git commit` | Verified | 独立检查 `EXPLORE_SAFE True`、`EXPLORE_PIPE True`、`EXPLORE_PYTHON True`、`EXPLORE_GIT_STATUS True`、`EXPLORE_GIT_ADD True`。`test_explore_hides_writes_and_blocks_unsafe_command` |
| FR-25 plan-only 继续拦截全部 `Bash` 调用 | Verified | 独立检查 `PLAN_BLOCKS_BASH True`、`PLAN_ONLY True`。`test_plan_only_fork_cannot_write_or_run_commands` |
| FR-26 后台子 Agent 白名单改认 `Bash`。后台子 Agent 仍不能调用 `Agent` 或 `Task*` | Verified | 独立检查 `BG_ALLOW_BASH True`、`BG_NO_AGENT True`。`test_background_whitelist_still_hides_agent` |
| FR-27 自定义 Agent 定义的 `tools` 和 `disallowedTools` 不把 `run_command` 映射成 `Bash`。仍写 `run_command` 的项匹配不到当前工具。定义要继续允许或禁止命令工具时，必须写成 `Bash` | Verified | 独立检查 `CUSTOM_TOOLS_OLD True []`、`CUSTOM_TOOLS_NEW True ['Bash']`、`CUSTOM_DENY_OLD True`。`test_custom_agent_tool_lists_do_not_map_run_command` |
| FR-28 已有 Hook 条件里的 `tool == "run_command"` 不映射到 `Bash`，因此不再命中新的命令调用。新的 Hook 示例和运行时条件使用 `Bash`。本次不改 Hook 的 `command` 执行器 | Verified | `test_hook_conditions_do_not_map_run_command_to_bash`。`docs/hook-system-design.md` 示例条件已是 `tool == "Bash"`，并写明旧条件需要人手改 |
| FR-29 重放、恢复或执行旧会话时，旧的 `run_command` 调用映射到 `Bash` 再执行。工具表本身仍不注册 `run_command` | Verified | 独立检查 `REPLAY_BASH True`。`invoke_tool` 在查找工具前把 `run_command` 改成 `Bash`。`test_legacy_run_command_call_replays_as_bash` 断言 `tools.find("run_command") is None` |
| FR-30 系统提示、工具说明、mock 脚本、`git` / `test_runner` / 批量文件工具里提到命令工具的句子，以及网页命令工具集合，都改用 `Bash`。提示应写明可以通过 shell 使用管道和串联。复制、移动、删除仍走批量文件工具 | Verified | `SYSTEM_PROMPT` 写了 `Use Bash` 和 `Pipes, &&, and redirection are allowed through the system shell`。`mock.py` 发 `Bash`。`App.jsx` 的 `RUN_TOOLS` 含 `Bash`。`batch_ops.py` 仍要求不要用 `Bash` 做复制、移动、删除 |
| FR-31 CLI、TUI、网页对同一条 `Bash` 调用给出同类结果。图路径和 loop 路径都改到 `Bash` 和 shell 执行 | Verified | CLI `--once` 过程行 `tool Bash`，输出含 `hi` 和 `bye`。`test_tui_shows_command_output_before_final_summary` 使用 `Bash`。`test_shortcut_cmd_runs_bash_chain`。`test_graph_and_loop_run_the_same_bash_chain` |
| FR-32 `README.md` 应说明命令工具名为 `Bash`、经过系统 shell、保留的超时和后台收取方式。`docs/design.md` 和 `docs/hook-system-design.md` 的当前说明改用 `Bash`。历史规格 01 到 12 的验收记录保持原文 | Verified | README 写了 `Bash`、系统 shell、30/120 秒、`await_job`，以及旧定义和 Hook 条件需要人手改。design 写了 `Bash` 和系统 shell。Hook 说明写了 `Bash` 和不自动映射。`git diff --name-only` 没有改动规格 01 到 12 |
| FR-33 现有审批、取消、MCP、Skill `fork`、Hook `agent`、规格 07 压缩、规格 11 子 Agent 和规格 12 Worktree，不因这次改名而放宽写文件或其他工具的边界。Worktree 子 Agent 的命令改走 `Bash`，仍在该树内执行 | Verified | 回归套件 236 passed。全量 `pytest` 827 passed。`test_bash_cwd_stays_inside_worktree` |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、默认 LangGraph 路径和现有 session JSON。loop 路径接到同一套 `Bash`。实现文件仍叫 `run_command.py`，对外工具名是 `Bash` |
| 测试模式 | Verified | 证明使用临时目录、`--mock`、脚本模型和本地 pytest。串联命令使用当前 Windows 默认 shell 能执行的 `&&`。不调用真实模型 |
| 质量门 | Verified | 全量 `pytest`：827 passed。`web` 下 `npm run build` 成功 |
| 文档 | Verified | 规格、任务、审计、三份证明和本验证报告都在。`README.md`、`docs/design.md`、`docs/hook-system-design.md` 已更新 |
| 依赖 | Verified | `pyproject.toml` 未改。没有新增第三方依赖。进程启动继续使用现有子进程方式 |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_tool_contract.py tests/test_tools.py tests/test_command_stream.py tests/test_jobs.py tests/test_shortcuts.py tests/test_tool_timeout.py -q` | Verified | 66 passed in 21.50s |
| 1.0 | 工具表 `Bash`、shell 串联、流式输出、取消、超时、cwd、后台收取、`/cmd`、内部超时 | Verified | 对应用例本次通过 |
| 1.0 | CLI `--cwd <tmp> --mock --yes --no-tui` 后 `/cmd echo hi && echo bye` | Verified | 过程行 `Bash [ok]`，摘要含 `hi` 和 `bye`，`exit_code: 0`。`/exit` 后会话以 1 结束，命令本身成功 |
| 2.0 | `pytest tests/test_command_guard.py tests/test_permission_alignment.py tests/test_permission_rules.py tests/test_permissions.py -q` | Verified | 69 passed in 8.54s |
| 2.0 | 整行强制推送、curl 管道、白名单询问边界、旧 deny、通配符和精确 allow、`read` | Verified | 对应用例本次通过 |
| 3.0 | `pytest tests/test_agents.py tests/test_plan_only.py tests/test_hooks.py tests/test_worktree.py tests/test_tui.py tests/test_web_commands.py tests/test_repl.py -q` | Verified | 156 passed in 97.37s |
| 3.0 | Explore / plan-only、自定义定义和 Hook 不映射、旧调用重放、Worktree cwd、图/loop 串联、网页 `/cmd` | Verified | 对应用例本次通过 |
| 3.0 | CLI `--mock --once --yes "/cmd echo hi && echo bye"` | Verified | 退出码 0。stderr 出现 `tool Bash` 和 `Bash [ok]`。合并输出没有 `run_command` |
| 3.0 | `README.md`、`docs/design.md`、`docs/hook-system-design.md` | Verified | 三份文档本次已核对 |
| 3.0 | 权限、取消、MCP 审批和压缩回归 | Verified | 236 passed in 55.04s |
| 3.0 | 全量 pytest | Verified | 827 passed in 246.49s |
| 3.0 | 网页三栏布局 | Verified | `App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane`。`npm run build` 成功 |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| LOW | 交互 REPL 在 `/cmd` 成功后执行 `/exit`，进程退出码是 1。任务 1.0 证明里也记录过这一现象。 | 命令本身已经成功，工具名和两段输出都对。退出码来自会话收尾，不是 `Bash` 失败。 | 保持现状即可。若要交互会话以 0 结束，需要另开退出码任务，不在本规格范围内。 |
| LOW | 本机验证跑在 Windows 上，独立检查确认的是 `COMSPEC=cmd.exe` 和 `shell=True`。POSIX `/bin/sh` 没有在这台机器上实跑。 | 不影响本次 Windows 证明。Python `shell=True` 在 POSIX 上默认走 `/bin/sh`，实现没有覆盖 `executable`。 | 若要补 POSIX 实跑，可在有 `/bin/sh` 的环境再跑同一条串联证明。 |
| LOW | 第一次独立检查用 `Bash(git *)` 放行 `git status -sb` 时，临时目录不是 Git 仓库，命令以 128 退出。规则本身没有询问。随后用 `Bash(echo *)` 复测，自动放行成立。 | 不影响权限结论。仓库测试已在真实 Git 仓库里覆盖 `Bash(git *)`。 | 不必改产品代码。 |
| LOW | 规格 13 的实现、规格文档和本验证报告都还没有提交。HEAD 仍是 `773efcb`。 | 不影响本次功能复核。合并前需要纳入提交范围。 | 提交时带上规格 13 的实现与文档，不要带上本地产物。 |
| LOW | 工作区仍有未跟踪的 `.cursor/`、`evaluation/reports/` 和 `mcp-server.pid`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 13。 |
| LOW | 本机技能目录缺少 Phase 4 参考文件。本次改按仓库既有验证报告格式执行。 | 验证步骤没有对照那份缺失模板逐条勾选。 | 不影响本次对规格 13 的功能复核结论。 |
| LOW | 命令工具实现文件仍叫 `microcode/tools/run_command.py`。 | 对外工具名、schema 和提示都已是 `Bash`。文件名不影响模型可见入口。 | 如需文件名也改掉，可另开清理任务。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 13 的核心改动都能映射到本规格任务，不构成 GATE D1。覆盖矩阵没有 Unknown 或 Partial，所以总体结果是 PASS。证明过程没有发现真实密钥、令牌或密码。非目标保持成立：超时仍是 30 / 120 秒，不改成 120 / 600；保留流式输出；不把 `run_command` 暴露给模型；`/cmd` 不改名为 `/bash`；Windows 不优先 Git Bash，也不固定 PowerShell；不改用更窄的危险命令列表，也不扩大只读白名单；不拒绝已保存的 `run_command(...)`；不自动映射自定义定义和 Hook 条件里的旧名字；不改成 MewCode 的 `STDOUT:` / `STDERR:` 文本；不做 OS 级沙箱或 cgroup；不取消 `git` 和 `test_runner`；不回写历史规格；不重开权限模式、MCP 审批或 Hook `command` 执行器。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`773efcb`  
对照基线：`773efcb`  
工作区：规格 11 和规格 12 已在 `773efcb` 及前一提交中。规格 13 的实现、规格文档和本验证报告尚未提交。`.cursor/`、`evaluation/reports/` 和 `mcp-server.pid` 不在提交范围内。

本次按工作区相对 `773efcb` 的改动做映射。

### 规格 13 直接改动的文件

核心实现：

```text
microcode/tools/run_command.py
microcode/tools/process.py
microcode/workspace/guard.py
microcode/session/permissions.py
microcode/tools/registry.py
microcode/tools/__init__.py
microcode/app/shortcuts.py
microcode/hooks/invoke.py
microcode/agents/filter.py
microcode/agents/models.py
microcode/app/main.py
microcode/model/mock.py
microcode/tools/await_job.py
microcode/tools/git.py
microcode/tools/test_runner.py
microcode/tools/batch_ops.py
README.md
docs/design.md
docs/hook-system-design.md
web/src/App.jsx
```

本规格测试与支持文件：

```text
tests/test_tool_contract.py
tests/test_tools.py
tests/test_command_stream.py
tests/test_jobs.py
tests/test_shortcuts.py
tests/test_tool_timeout.py
tests/test_command_guard.py
tests/test_permission_alignment.py
tests/test_permission_rules.py
tests/test_permissions.py
tests/test_agents.py
tests/test_plan_only.py
tests/test_hooks.py
tests/test_worktree.py
tests/test_tui.py
tests/test_web_commands.py
tests/test_repl.py
docs/bash-alignment-checklist.md
docs/specs/13-spec-bash-alignment/**
```

`microcode/session/jobs.py` 原本就在未传 argv 时走 shell，本次 `Bash` 后台启动改为不传 argv，因此没有改该文件。

### 独立复跑的证明命令

```text
pytest tests/test_tool_contract.py tests/test_tools.py tests/test_command_stream.py tests/test_jobs.py tests/test_shortcuts.py tests/test_tool_timeout.py -q
66 passed in 21.50s

pytest tests/test_command_guard.py tests/test_permission_alignment.py tests/test_permission_rules.py tests/test_permissions.py -q
69 passed in 8.54s

pytest tests/test_agents.py tests/test_plan_only.py tests/test_hooks.py tests/test_worktree.py tests/test_tui.py tests/test_web_commands.py tests/test_repl.py -q
156 passed in 97.37s

pytest tests/test_permission_alignment.py tests/test_permissions.py tests/test_permission_rules.py tests/test_turn_cancel.py tests/test_external_cancel.py tests/test_tool_timeout.py tests/test_plan_only.py tests/test_mcp.py tests/test_mcp_alignment.py tests/test_context_alignment.py tests/test_compact.py tests/test_command_skills.py tests/test_hooks.py tests/test_agents.py tests/test_git.py -q
236 passed in 55.04s

pytest -q
827 passed in 246.49s (0:04:06)
```

独立检查：

```text
HAS_BASH True
NO_RUN_COMMAND True
HAS_GIT True
HAS_TEST_RUNNER True
SCHEMA_NAME True
SCHEMA_PARAMS True
DEFAULT_TIMEOUT True
INTERNAL_TIMEOUT True
TIMEOUT_CLAMP True
TIMEOUT_DEFAULT True
TIMEOUT_LT1 True
EMPTY_REFUSE True
MULTILINE_REFUSE True
CHAIN_ALLOWED True
PIPE_ALLOWED True
GIT_PUSH_OK True
FORCE_ON_LINE True
CURL_PIPE True
WGET_PIPE True
DISK_REDIR True
SAFE_GIT True
SAFE_PIPE_NOT True
CMD_BASH True
NO_BASH_SHORTCUT True
RULE_BASH True
RULE_OLD True
PLAN_BLOCKS_BASH True
BG_ALLOW_BASH True
EXPLORE_PIPE True
EXPLORE_PYTHON True
PLATFORM True nt
COMSPEC True C:\Windows\system32\cmd.exe
CUSTOM_TOOLS_OLD True
CUSTOM_TOOLS_NEW True
CUSTOM_DENY_OLD True
CHAIN_RUN True
STREAM_BEFORE_DONE True
FORCE_BEFORE_ASK True
CURL_BEFORE_ASK True
CWD_INSIDE True
CWD_ESCAPE True
BG_JOB True
BG_AWAIT True
REPLAY_BASH True
ASK_SAFE True
ASK_PIPE True
ALWAYS_WRITES_BASH True
OLD_DENY True
EXACT_CHAIN True
READ_BLOCK True
SHELL_WRITE True
PLAN_ONLY True
WILD_ECHO True 0
WILD_ECHO_CHAIN True 1
```

CLI：

```text
.\.venv\Scripts\microcode.exe --cwd <tmp> --mock --once --yes "/cmd echo hi && echo bye"
ONCE_EXIT 0
→ tool Bash {'command': 'echo hi && echo bye'}
hi
bye
← Bash [ok]
exit_code: 0

stdout:
hi
bye

.\.venv\Scripts\microcode.exe --cwd <tmp> --mock --yes --no-tui
then /cmd echo hi && echo bye
you> Bash [ok]
exit_code: 0

stdout:
hi
bye
REPL_EXIT 1
```

网页构建：

```text
cd web
npm run build
✓ 17 modules transformed.
✓ built in 333ms
```

### 文件检查

- 三个父任务均为 `[x]`。
- 三份任务证明都在，且先写结论再给命令输出。
- 证明输出中未发现 API key、token 或 password。
- 临时目录都指向系统临时路径。
- 历史规格 01 到 12 没有被回写。
- 网页仍是三栏布局。
- 实现文件名仍是 `run_command.py`，注册名是 `Bash`。

**验证完成时间：** 2026-12-26 11:18 PM UTC+8  
**验证执行者：** Composer
