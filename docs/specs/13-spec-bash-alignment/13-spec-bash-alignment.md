# 13-spec-bash-alignment.md

## Introduction/Overview

MicroCode 现在用 `run_command` 跑命令：先拆成 argv，再直接启动一个程序，并拒绝管道、`&&`、`;` 和重定向。对照实现把命令工具做成 `Bash`，把整行交给系统 shell。本功能按已确认的 `docs/bash-alignment-checklist.md` 和第 1 轮澄清问题，把命令工具改名为 `Bash`，改为经过系统 shell 执行，同时保留流式输出、取消、`cwd`、后台任务、现有超时、审批和现有黑名单。规格 03 里“不经过 shell、拒绝管道和串联”，以及规格 05 里“不接受 `Bash(...)`、规则继续用 `run_command(...)`”，都由本规格取代。规格 04 / 05 的 `ask` / `yes` / `read`、四层规则和 MCP 审批不重开。

## Goals

- 工具表只注册 `Bash`。参数保留 `command`、`timeout`、`cwd`、`background`。`/cmd` 继续作为人手入口，内部改调 `Bash`。
- `Bash` 把 `command` 交给系统 shell 执行，允许管道、串联和重定向。Windows 使用系统默认 shell `cmd.exe`。前台和后台使用同一种启动方式。
- 保留默认 30 秒、上限 120 秒、流式 stdout/stderr、取消或超时后结束进程树，以及现有 `exit_code` 摘要和 8000 字符截断。
- 现有黑名单改在整行上检查。白名单、Explore、plan-only、`read` 和 Worktree 工具 cwd 的现有边界在新工具名下继续成立。
- 新规则写成 `Bash(...)`。已保存的 `run_command(...)` 继续命中。带通配符的 allow 不放行带 shell 控制符的命令。
- CLI、TUI、网页，以及图路径和 loop 路径，对同一条 `Bash` 调用给出同类结果。

## User Stories

- **作为使用 MicroCode 改代码的人**，我想让模型用 `Bash` 跑带管道或 `&&` 的命令，这样一条常见的构建或测试命令不必拆成多次调用。
- **作为使用 MicroCode 改代码的人**，我想在长命令运行时继续看到中间输出，并能取消后立刻停掉进程，这样改成 shell 之后等待行为不会退回“结束才看得见”。
- **作为维护项目约定的人**，我想继续用现有黑名单和 deny 拦住高危命令，并且 `Bash(git *)` 不能放行后面接上的其他命令。
- **作为已经保存过规则的人**，我想让旧的 `run_command(...)` 继续生效，这样不必先改完所有权限文件才能继续用。
- **作为维护 MicroCode 的工程师**，我想保留 `git`、`test_runner`、`/cmd`、Worktree cwd 和三端入口，这样这次只换命令工具，不重做已验收子系统。

## Demoable Units of Work

### Unit 1: 工具名、shell 执行和保留的运行行为

**Purpose:** 模型看到的命令工具变成 `Bash`。命令经过系统 shell，同时继续流式输出、可取消、可指定工作目录、可放后台。

**Functional Requirements:**

- 系统应把命令工具名从 `run_command` 改为 `Bash`。工具表只注册 `Bash`，不再向模型暴露 `run_command`，也不把 `run_command` 做成模型可见别名。
- `Bash` 的必填参数是 `command`。可选参数是 `timeout`、`cwd`、`background`。未传 `timeout` 时默认 30 秒；传入值小于 1 时失败；大于 120 时按 120 秒执行。工具执行层兜底仍为 120 秒加现有宽限。
- `cwd` 未传时使用当前工具工作目录。传入时按现有 `resolve_tool_path` 解析，并且不能逃出该根。Worktree 子 Agent 的 `Bash` 默认在该 Worktree 路径执行。
- `background=true` 时立刻返回 job id，之后用 `await_job` 收取。前台和后台都把 `command` 交给系统 shell，不得一个走 argv、一个走 shell。
- 系统 shell 按平台默认选择：POSIX 使用 `/bin/sh`；Windows 使用系统默认 shell，即 `cmd.exe` / `COMSPEC`。本次不优先查找 Git Bash，也不固定 PowerShell。
- 前台 `Bash` 运行期间持续交出已经读到的 stdout 和 stderr。结束后再给出与现在一致的完整摘要：`exit_code`、stdout、stderr，超过 8000 字符截断。非零退出码算失败。
- 用户取消本轮，或前台命令到达超时时，系统应立刻结束该 shell 及其子进程，已读输出保留。超时失败与用户取消应能区分。
- `await_job` 等待超时后仍返回现有“仍在运行”结果，不因这次等待超时结束后台进程。
- `/cmd` 继续作为人手快捷方式，内部改为调用 `Bash`。不新增 `/bash`。
- `git` 和 `test_runner` 继续作为独立工具，不并进 `Bash`。

**Proof Artifacts:**

- Test: 工具表含 `Bash`，不含 `run_command`。模型可见 schema 的名字是 `Bash`。
- Test: `pytest -q` 或当前平台上等价的单条测试命令能跑完。`echo hi && echo bye` 这类串联不再因为控制符被拒绝，并能看到两段输出。
- Test: 一条会分段写出 stdout 的前台命令，在结束前就能观察到至少一段增量输出，结束后仍得到完整结果摘要。
- Test: 前台命令运行中取消后，本轮以用户取消结束，对应进程已经退出，已读输出仍在。
- Test: 前台命令到达现有超时后，对应进程已经退出，结果为超时失败，且与取消可区分。
- Test: `cwd` 指向工作区内子目录时命令在该目录执行；指向工作区外时失败。
- Test: `background=true` 立刻返回 job id，随后 `await_job` 能收到输出。

### Unit 2: 黑名单、白名单和权限规则

**Purpose:** 放开 shell 语法之后，高危命令仍在询问前失败。只读白名单和规则匹配按新工具名工作，并且前缀 allow 不能借 shell 串联放行。

**Functional Requirements:**

- 系统应继续在执行 `Bash` 前做硬拦截。空命令和多行命令继续拒绝。现有黑名单至少包括：`rm -rf`、Windows 递归删除、`chmod 777`、`git reset --hard`、`git clean`、`git push --force`、PowerShell 编码执行，以及 `format`、`mkfs`、`fdisk`、`diskpart`、`dd`、`shutdown`、`reboot`、fork bomb。
- 黑名单改为在整行上检查。`echo ok && git push --force` 仍须在询问前失败。`yes`、白名单和 allow 都不能打开黑名单。
- 经过 shell 后，不再仅仅因为出现 `|`、`&&`、`;` 或重定向就拒绝。普通 `git push` 仍不得被黑名单拒绝。
- 规格 05 要求继续失败、且原先主要靠“拒绝管道或重定向”拦住的模式，改由整行黑名单拦住，不得进入审批。至少包括：`curl` 或 `wget` 管道到 shell，以及重定向覆盖磁盘设备。
- 白名单继续只作用于 `Bash`，名单项和匹配方式保持规格 05。命令中若出现 `|`、`;`、`&&`、`>`、`$(` 或反引号，不得按白名单放行。`git status | cat` 在 `ask` 下要询问。
- 判定顺序保持：黑名单；无效规则和 deny；`read` 拒绝全部 `Bash`；规则 allow；白名单；`yes`；询问。
- 新规则使用 `Bash(...)`。`/permissions` 和新的始终允许写入 `Bash(...)`。始终允许继续写入该次调用的完整命令，不改成前缀加 `*`。
- 已保存的 `run_command(...)` 继续命中，读入后按 `Bash` 判断。解析器接受 `Bash(...)`，不再把 `Bash` 当成非法别名。
- 没有 `*` 或 `?` 的 allow 规则按整句精确匹配。用户始终允许过的完整命令，包括带 `&&` 的命令，下次可以自动放行。
- 带 `*` 或 `?` 的 allow 规则只自动放行没有上述 shell 控制符的命令。`Bash(git *)` 不能放行 `git status && curl ...`。
- deny 规则继续按整行匹配。`deny: run_command(git status)` 仍能拦住对应的 `Bash` 调用。
- `read` 继续拒绝全部 `Bash`，包括白名单命令。
- 路径沙箱继续只约束内置文件工具。shell 重定向写文件，与现在命令进程写文件同一边界。本次不加 OS 级沙箱或 cgroup。

**Proof Artifacts:**

- Test: `git status && git push --force` 在询问前失败，审批回调未被调用。
- Test: `echo hi && echo bye` 不被黑名单拒绝。
- Test: `curl` 或 `wget` 管道到 shell 的命令仍然失败，且不会进入审批。
- Test: `ask` 下 `Bash` 执行 `git status` 不询问；`git status | cat` 进入审批。
- Test: 本地 `deny: run_command(git status)` 命中时，`Bash` 的 `git status` 不执行。
- Test: 本地 `Bash(git *)` 可以放行 `git status -sb`，不能自动放行 `git status && echo hi`。
- Test: 精确 allow `Bash(echo hi && echo bye)` 可以自动放行同一条命令。
- Test: `read` 下 `pwd` 被拒绝。

### Unit 3: 集成、兼容和三端接入

**Purpose:** 子 Agent、Hook、重放、提示词和三端入口都改认 `Bash`。清单和澄清问题里明确不映射的旧名字，按不映射处理。

**Functional Requirements:**

- Explore 继续只能跑 `git` 的 `status` / `diff` / `log`，以及通过 `is_safe_command()` 的 `Bash`。不能跑带 shell 控制符的命令，也不能 `git add` / `git commit`。
- plan-only 继续拦截全部 `Bash` 调用。
- 后台子 Agent 白名单改认 `Bash`。后台子 Agent 仍不能调用 `Agent` 或 `Task*`。
- 自定义 Agent 定义的 `tools` 和 `disallowedTools` 不把 `run_command` 映射成 `Bash`。仍写 `run_command` 的项匹配不到当前工具。定义要继续允许或禁止命令工具时，必须写成 `Bash`。
- 已有 Hook 条件里的 `tool == "run_command"` 不映射到 `Bash`，因此不再命中新的命令调用。新的 Hook 示例和运行时条件使用 `Bash`。本次不改 Hook 的 `command` 执行器。
- 重放、恢复或执行旧会话时，旧的 `run_command` 调用映射到 `Bash` 再执行。工具表本身仍不注册 `run_command`。
- 系统提示、工具说明、mock 脚本、`git` / `test_runner` / 批量文件工具里提到命令工具的句子，以及网页命令工具集合，都改用 `Bash`。提示应写明可以通过 shell 使用管道和串联。复制、移动、删除仍走批量文件工具。
- CLI、TUI、网页对同一条 `Bash` 调用给出同类结果。图路径和 loop 路径都改到 `Bash` 和 shell 执行。
- `README.md` 应说明命令工具名为 `Bash`、经过系统 shell、保留的超时和后台收取方式。`docs/design.md` 和 `docs/hook-system-design.md` 的当前说明改用 `Bash`。历史规格 01 到 12 的验收记录保持原文。
- 现有审批、取消、MCP、Skill `fork`、Hook `agent`、规格 07 压缩、规格 11 子 Agent 和规格 12 Worktree，不因这次改名而放宽写文件或其他工具的边界。Worktree 子 Agent 的命令改走 `Bash`，仍在该树内执行。

**Proof Artifacts:**

- Test: Explore 调用 `Bash` 执行 `git status` 仍走现有只读路径；执行 `git status | cat` 或 `python -c "print(1)"` 失败。
- Test: plan-only 下 `Bash` 不能执行。
- Test: 自定义定义 `tools: [run_command]` 看不到 `Bash`；`tools: [Bash]` 看得到。`disallowedTools: [run_command]` 拦不住 `Bash`。
- Test: Hook 条件 `tool == "run_command"` 对一次 `Bash` 调用不命中；`tool == "Bash"` 能命中。
- Test: 重放一条旧的 `run_command` 调用时，实际执行的是 `Bash`。
- Test: 图路径和 loop 路径对同一条 `Bash` 串联命令给出同类成功结果。
- Test: Worktree 子 Agent 的 `Bash` cwd 是该 Worktree 路径，逃出该根的 `cwd` 失败。
- CLI: `--mock --once --yes` 能完成一条会调用 `Bash` 的任务，工具过程里出现 `Bash` 而不是 `run_command`。

## Non-Goals (Out of Scope)

1. **不按 MewCode 把超时改成默认 120 秒、上限 600 秒，也不把参数收成只有 `command` 和 `timeout`。**
2. **不等到命令结束才返回，不取消流式输出。**
3. **不把 `run_command` 继续暴露给模型，也不做调用别名。**
4. **不把 `/cmd` 改名为 `/bash`。**
5. **不在 Windows 上优先 Git Bash，也不固定 PowerShell。**
6. **不改用 MewCode 的较窄危险命令列表，也不扩大只读白名单。**
7. **不拒绝已保存的 `run_command(...)` 规则。**
8. **不把自定义 Agent 定义和 Hook 条件里的 `run_command` 自动映射成 `Bash`。**
9. **不改成 MewCode 的 `STDOUT:` / `STDERR:` 文本。**
10. **不做 OS 级沙箱或 cgroup。**
11. **不取消 `git` 和 `test_runner`。**
12. **不回写历史规格里的旧工具名。**
13. **不重开权限模式、MCP 审批或 Hook `command` 执行器。**

## Design Considerations

- 工具说明可以继续使用现有英文风格，只要写明 `Bash`、shell、超时、后台收取和危险命令拒绝。
- 黑名单命中、工作目录越界、超时和取消的具体措辞可以由实现选择，只要用户能区分这些失败。
- `/cmd` 的帮助文本可以继续写 `/cmd`，不必改成 `/bash`。
- 自定义 Agent 定义和 Hook 配置不会自动改名。当前 README 或 Hook 说明应提示：命令工具名是 `Bash`，旧的 `run_command` 定义项和 Hook 条件需要人手改。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。loop 路径也要接到同一套 `Bash` 执行和权限。
- 测试继续不联网、不调用真实模型。命令证明使用当前平台 shell 能执行的本地命令，不依赖未安装的 bash。
- 用户级目录继续用 `MICROCODE_HOME` 指到临时目录。
- 用户可见的 SDD 说明和本规格使用中文。代码标识符、命令和路径保持现有形式。
- 不新增第三方依赖。进程启动继续使用现有子进程方式。
- 现有测试、mock 和权限用例里的 `run_command` 调用，实现时改成 `Bash`；专门证明旧规则或旧重放的用例除外。

## Technical Considerations

- Python 官方文档把 `shell=True` 的安全责任放在调用方：元字符会按 shell 规则解释。本仓库用启动前的黑名单、审批、规则和 `cwd` 限制承担这层检查，而不是再拆回 argv。
- POSIX 上 `shell=True` 默认 `/bin/sh`。Windows 上默认 shell 是 `cmd.exe`。证明里的串联命令要选当前平台 shell 能执行的写法。
- 前台流式读取继续同时消费 stdout 和 stderr，避免管道堵死。取消或超时后结束进程树；Windows 继续用现有 `taskkill /T` 路径。
- 后台任务启动改为始终传入命令字符串并走 shell，不再走“有 argv 就不走 shell”的分支。
- 权限主体从命令文本取出。规则工具名以 `Bash` 为新名字；读入 `run_command` 规则时视为 `Bash`。
- 带通配符的 allow 在匹配前先看命令是否含规格 05 的控制符标记。精确 allow 不做这层拒绝。
- `invoke_tool`、Explore 过滤和 `read` 模式按新工具名拦截。重放映射发生在真正查找工具之前。

## Security Considerations

- 放开 shell 后，管道和串联可以执行。防护改为整行黑名单、审批、deny，以及收紧后的通配符 allow。
- `yes` 和 allow 不能打开黑名单。`read` 和 plan-only 继续拦住命令。
- 通配符 allow 不得放行带控制符的命令，避免 `Bash(git *)` 变成任意后续命令的通行证。
- `cwd` 继续不能逃出当前工具工作区。Worktree 隔离不因 shell 而改回主仓库。
- 自定义定义和 Hook 条件不自动映射旧名字。规格要求在当前说明里提示人手更新，避免 `disallowedTools: [run_command]` 被误当成仍能禁止 `Bash`。
- 路径沙箱仍不覆盖命令进程内部的文件访问。证明不读取或写入真实密钥。

## Success Metrics

1. **入口收干净：** 工具表只有 `Bash`，没有模型可见的 `run_command`。`/cmd` 仍可用。
2. **shell 可演示：** 串联或管道命令能跑完；单条普通命令仍能跑。
3. **旧优点仍在：** 前台有增量输出；取消或超时后进程退出；`cwd` 和 `background` 仍可用；超时仍是 30 / 120 秒。
4. **硬拦截仍在：** 整行上的 `git push --force`、`rm -rf` 和 `curl` 管道到 shell 仍在询问前失败。
5. **规则可过渡：** 新规则用 `Bash(...)`；旧 `run_command(...)` deny 仍生效；`Bash(git *)` 不放行带 `&&` 的命令；精确始终允许仍可放行完整串联命令。
6. **旧边界仍在：** Explore、plan-only、`read`、Worktree cwd、`git` 和 `test_runner` 继续按原边界工作。
7. **三端和双引擎一致：** CLI、TUI、网页，以及图路径和 loop 路径，对同一条 `Bash` 调用给出同类结果。

## Open Questions

1. 黑名单命中、超时、取消和 `cwd` 越界的具体句子可以由实现选择，只要信息完整，并且超时与取消能区分。
2. 提示用户更新自定义 Agent 定义和 Hook 条件的具体位置可以由实现选择，但 README 或 Hook 说明里必须能看到“命令工具名是 `Bash`”。
3. 控制符判定继续沿用规格 05 的字符标记，不在本次改成按引号解析的完整 shell 语法树。
