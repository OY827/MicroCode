# Bash 对照清单

请直接在本文件中勾选。保存后告诉我即可。

对照来源是 Python 版 MewCode 的 `mewcode/tools/bash.py`、`mewcode/permissions/rules.py`、`mewcode/permissions/dangerous.py` 和 `mewcode/permissions/checker.py`。MewCode 的命令工具名是 `Bash`，参数是 `command` 和 `timeout`，通过系统 shell 执行。权限规则写成 `Bash(...)`。只读命令可自动放行；危险命令在权限检查里拦截。

你已确认：工具名改成 `Bash`；命令经过系统 shell；同时保留本仓库现有的流式输出、取消、工作目录限制、后台任务、审批和更强黑名单。下面按对照条目列出，并补上 MicroCode 已有、MewCode 这段实现没写的行为。未勾选的项本次不做。

规格 03 确认过 `run_command` 不经过 shell，默认 30 秒、上限 120 秒。规格 05 确认过规则用 `run_command(...)`，不接受 `Bash(...)`。这次若勾选 shell 和新工具名，由后续规格取代这两处约定。规格 04 / 05 的 `ask` / `yes` / `read`、四层规则和 MCP 审批不重开。规格 10 的 Hook `command` 动作已经走 shell，本次不改 Hook 执行器。规格 11 / 12 的 Explore 只读命令、Worktree 工具 cwd 继续有效，只把工具名从 `run_command` 换成 `Bash`。

## 填写结果

已按你的勾选收口。原则选 **(C)**。第 2 到第 11 题都选了推荐项。

冲突项按 (C) 改：工具名改为 `Bash`；命令经过系统 shell；允许管道、串联和重定向。同时保留流式输出、取消、`cwd`、后台任务、现有超时、审批和现有黑名单。

同时保留对照实现没写、但已勾选的现有行为：`/cmd`、旧规则 `run_command(...)` 继续命中、旧调用重放映射到 `Bash`、`git` / `test_runner`、Explore / plan-only / `read` / Worktree cwd、三端共用。

下面几处按这次收口，不再沿用原推荐项：

- 第 1 题只保留 (C)。(B) 不采用。超时不改成 120 / 600，参数继续保留 `cwd` 和 `background`，前台继续流式返回。

## 1. 对齐原则

当前命令工具是 `run_command`。它把命令拆成 argv 后直接启动程序，拒绝管道、`&&`、`;` 和重定向。执行前走 `refuse_command()`、四层规则、白名单和审批。前台默认 30 秒、上限 120 秒；运行中流式交出 stdout/stderr；取消或超时后结束进程树。可选 `cwd` 必须落在当前工具工作区内。`background=true` 后用 `await_job` 收结果。MewCode 的 `Bash` 把整行交给 `asyncio.create_subprocess_shell`，默认 120 秒、上限 600 秒，等到结束才返回，没有 `cwd` 和 `background`。

- [ ] (A) 只把工具名改成 `Bash`。执行继续不经过 shell，继续拒绝管道和串联
- [ ] (B) 按 MewCode 的 `Bash` 重做。工具名、shell、超时 120 / 600、参数只留 `command` 和 `timeout`，等到结束才返回
- [x] (C) 工具名改成 `Bash`，命令经过系统 shell。同时保留流式输出、取消、`cwd`、后台任务、现有超时、审批和现有黑名单
- [ ] (D) 逐项决定：下面各题分别选择
- [ ] (E) 其他（请说明）

**推荐：** (C)。名字和 shell 按你刚确认的方向对齐。流式、取消、Worktree cwd 和后台任务已经进规格 03 / 12，不因改名丢掉。

## 2. 工具名和参数

MewCode 注册 `Bash`，必填 `command`，可选 `timeout`。当前工具名是 `run_command`，参数有 `command`、`timeout`、`cwd`、`background`。`/cmd` 把人手输入转成这条工具。网页把命令类工具算进 `RUN_TOOLS`。

- [x] 2.1 工具表只注册 `Bash`，不再向模型暴露 `run_command`
- [ ] 2.2 `run_command` 继续作为兼容别名，两个名字都能调用
- [x] 2.3 参数保留 `command` 和 `timeout`
- [x] 2.4 继续保留可选 `cwd`。相对路径按当前工具工作区解析，并且不能逃出该根
- [x] 2.5 继续保留 `background`。启动后立刻返回 job id，再用 `await_job` 收取
- [x] 2.6 `/cmd` 继续作为人手入口，内部改调 `Bash`
- [ ] 2.7 把 `/cmd` 改名为 `/bash`
- [ ] 2.8 其他（请说明）

**推荐：** 2.1、2.3、2.4、2.5、2.6。规格 11 取消旧工具名时没有留别名。`cwd` 是 Worktree 隔离需要的。`/cmd` 是人手快捷方式，不必改成 `/bash`。

## 3. 是否经过 shell

MewCode 用系统 shell 执行整行命令，因此管道、`&&`、`;` 和重定向可以出现在 `command` 里。当前 `refuse_command()` 遇到这些符号就拒绝，`run_streaming()` 和后台任务在传入 argv 时也不走 shell。Hook 的 `command` 动作已经是 `shell=True`。

- [x] 3.1 `Bash` 把 `command` 交给系统 shell 执行，允许管道、串联和重定向
- [ ] 3.2 继续不经过 shell，继续拒绝 `|`、`&&`、`;`、`>` 这类符号
- [ ] 3.3 没有 shell 控制符时仍按 argv 启动；只有出现管道或串联时才交给 shell
- [x] 3.4 前台和 `background=true` 使用同一种启动方式
- [ ] 3.5 其他（请说明）

**推荐：** 3.1、3.4。你已确认经过 shell。前台和后台必须一致，否则同一条命令两种结果。

## 4. Windows 上用哪一个 shell

Python 在 Windows 上的系统 shell 是 `cmd.exe`。模型和 MewCode 写的名字是 `Bash`，常见写法是 bash 语法。本机如果装了 Git，通常能找到 `bash.exe`。当前非 shell 路径不依赖某一种 shell 语法。

- [x] 4.1 各平台都用系统默认 shell。Windows 走 `cmd.exe`，与 MewCode 的 `create_subprocess_shell` 以及现有 Hook `command` 一致
- [ ] 4.2 Windows 优先使用 Git Bash 或 PATH 里的 `bash`；找不到时再退回 `cmd.exe`
- [ ] 4.3 Windows 固定使用 PowerShell
- [ ] 4.4 其他（请说明）

**推荐：** 4.1。先和对照实现、现有 Hook 命令保持同一套 shell。若你更希望 Windows 也能跑 bash 语法，改选 4.2，并接受“没装 bash 时行为回退”。

## 5. 超时

MewCode `Bash` 默认 120 秒，上限 600 秒。当前 `run_command` 默认 30 秒，上限 120 秒；工具执行层再加 5 秒兜底。规格 03 确认过保持这些数字。长命令现在可以 `background=true`。

- [x] 5.1 继续默认 30 秒、上限 120 秒
- [ ] 5.2 改成 MewCode 的默认 120 秒、上限 600 秒
- [ ] 5.3 默认仍 30 秒，上限改到 600 秒
- [ ] 5.4 其他（请说明）

**推荐：** 5.1。长命令走后台。把前台上限制拉到 600 秒会让取消和网页等待明显变长。

## 6. 硬拦截

当前黑名单在审批前执行，命中后直接失败。至少包括：空命令、多行命令、管道和重定向、`rm -rf`、Windows 递归删除、`chmod 777`、`git reset --hard`、`git clean`、`git push --force`、PowerShell 编码执行，以及 `format`、`mkfs`、`fdisk`、`diskpart`、`dd`、`shutdown`、`reboot`。`yes` 和 allow 规则不能打开黑名单。MewCode 的危险命令检测更窄，例如只拦删根目录的 `rm -rf /`，并且放在只读白名单之后。

- [x] 6.1 继续使用现有黑名单，并改成在整行上检查。`echo ok && git push --force` 仍要拦住
- [ ] 6.2 改成 MewCode 的危险命令列表，替换现有黑名单
- [x] 6.3 经过 shell 后，不再拒绝管道、串联和重定向
- [x] 6.4 继续拒绝空命令和多行命令
- [x] 6.5 黑名单继续先于审批；`yes` 和 allow 仍不能打开黑名单
- [ ] 6.6 其他（请说明）

**推荐：** 6.1、6.3、6.4、6.5。shell 对齐后要放开管道和串联，现有高危命令仍应在询问前拦住。

## 7. 白名单、Explore 和带控制符的命令

当前 `ask` 下，`is_safe_command()` 为真的 `run_command` 不询问。判定要求整句等于名单项，或“名单项 + 空格 + 后续参数”；出现 `|`、`;`、`&&`、`>`、`$()`、反引号则不算安全。Explore 只能跑 `git` 的 `status` / `diff` / `log`，以及通过该判定的命令。plan-only 仍拦截全部命令。MewCode 的只读名单更长，同样拒绝带这些符号的命令。

- [x] 7.1 白名单继续只作用于 `Bash`。`git`、`test_runner`、网页和 MCP 不走这层自动放行
- [x] 7.2 白名单判定继续拒绝带 shell 控制符的命令。`git status` 可自动放行；`git status | cat` 要询问
- [ ] 7.3 把白名单扩成 MewCode 的只读名单
- [x] 7.4 Explore 继续只能跑只读 `git` 和通过 `is_safe_command()` 的 `Bash`
- [x] 7.5 plan-only 继续拦截全部 `Bash` 调用
- [ ] 7.6 其他（请说明）

**推荐：** 7.1、7.2、7.4、7.5。先改执行方式和工具名。扩大名单会改变“哪些命令不用问”，放到后面单独做。

## 8. 权限规则

当前规则写成 `run_command(git *)`。解析器拒绝 `Bash(...)`。始终允许写入该次调用的完整命令。本地 deny 盖过白名单。`read` 拒绝全部命令。MewCode 规则写成 `Bash(git *)`。

- [x] 8.1 新规则使用 `Bash(...)`。`/permissions` 和新的始终允许写入 `Bash(...)`
- [x] 8.2 已保存的 `run_command(...)` 继续命中，读入后按 `Bash` 判断
- [ ] 8.3 旧规则不再接受。现有 YAML 需要人手改成 `Bash(...)`
- [x] 8.4 带 `*` 或 `?` 的 allow 规则只自动放行没有 shell 控制符的单条命令。`Bash(git *)` 不能放行 `git status && curl ...`
- [x] 8.5 deny 规则继续按整行匹配
- [x] 8.6 判定顺序保持：黑名单、无效规则和 deny、`read`、allow、白名单、`yes`、询问
- [ ] 8.7 其他（请说明）

**推荐：** 8.1、8.2、8.4、8.5、8.6。改名后旧规则还应能用。allow 前缀在 shell 下必须收紧，否则一条 `git` * 会放行后面接上的任意命令。

## 9. 执行过程中保留的行为

当前前台命令边跑边输出。取消或超时后结束进程树，Windows 用 `taskkill /T`。结果摘要带 `exit_code`，超过 8000 字符截断。非零退出码算失败。超时失败和用户取消可以区分。路径沙箱只约束内置文件工具，命令进程内部的文件访问不关进沙箱。

- [x] 9.1 前台 `Bash` 继续在运行中交出 stdout/stderr，结束后再给完整摘要
- [x] 9.2 取消或超时后立刻结束该 shell 及其子进程，已读输出保留
- [x] 9.3 结果继续使用现有 `exit_code` / stdout / stderr 摘要和 8000 字符截断
- [ ] 9.4 改成 MewCode 的 `STDOUT:` / `STDERR:` 文本，工具内不截断
- [x] 9.5 `cwd` 继续只能落在当前工具工作区内。Worktree 子 Agent 的命令在该树内执行
- [x] 9.6 路径沙箱继续只约束内置文件工具。重定向写文件与现在命令进程写文件同一边界
- [ ] 9.7 本次给命令进程加 OS 级沙箱或 cgroup 限制
- [ ] 9.8 其他（请说明）

**推荐：** 9.1、9.2、9.3、9.5、9.6。这些是现有优点。OS 级沙箱规格 05 已定为后续项。

## 10. 其他工具和提示词

当前还有独立的 `git` 和 `test_runner`。系统提示要求复制、移动、删除走批量文件工具，不要用命令做这些事。`git` 只提供 `status` / `diff` / `log` / `add` / `commit`，其余 git 动词走命令工具。

- [x] 10.1 保留 `git` 和 `test_runner`，不并进 `Bash`
- [ ] 10.2 取消 `git` 和 `test_runner`，相关操作都改走 `Bash`
- [x] 10.3 系统提示、工具说明和 mock 脚本改用 `Bash`，并写明可以通过 shell 使用管道和串联
- [x] 10.4 后台子 Agent 白名单、Explore 过滤、Hook 条件和网页命令工具集合都改认 `Bash`
- [ ] 10.5 其他（请说明）

**推荐：** 10.1、10.3、10.4。`git` 和 `test_runner` 有自己的审批和超时，这次只换命令工具。

## 11. 兼容和重放

会话导出、mock、测试和旧回合记录里会留下 `run_command`。权限文件里会留下 `run_command(...)`。历史规格 01 到 12 的验收记录仍写旧名字。

- [x] 11.1 重放或恢复时，旧的 `run_command` 调用映射到 `Bash` 执行
- [ ] 11.2 旧调用不再映射，遇到 `run_command` 视为未知工具
- [x] 11.3 README、当前设计说明、Hook 示例和运行时代码改用 `Bash`
- [x] 11.4 历史规格和验收报告保持原文，不回写旧名字
- [ ] 11.5 其他（请说明）

**推荐：** 11.1、11.3、11.4。旧会话和旧规则还应能用。已经验收的历史文档不必改写。

## 12. 验收

按已勾选范围验收。未勾选项不作为本次通过条件。下列条目已按收口结果填写。

- [x] 12.1 工具表只注册 `Bash`。模型侧不再看到 `run_command`。`run_command` 不作为兼容别名
- [x] 12.2 `Bash` 经过系统 shell。`pytest -q` 能跑。`echo hi && echo bye` 这类串联不再因为控制符被拒绝。前台和 `background=true` 使用同一种启动方式。Windows 走系统默认 shell `cmd.exe`
- [x] 12.3 现有黑名单改在整行上检查。`git status && git push --force` 仍在询问前失败。空命令和多行命令继续拒绝。`yes` 和 allow 仍不能打开黑名单
- [x] 12.4 本地规则 `Bash(git *)` 不能自动放行带 `&&` 的命令。deny 仍按整行匹配。判定顺序保持黑名单、无效规则和 deny、`read`、allow、白名单、`yes`、询问
- [x] 12.5 前台 `Bash` 能看到增量输出。取消或超时后该 shell 及其子进程退出。`cwd` 不能逃出工具工作区。默认超时 30 秒、上限 120 秒。`background=true` 仍立刻返回 job id，并可用 `await_job` 收取。结果继续使用现有 `exit_code` 摘要和 8000 字符截断
- [x] 12.6 已有 `deny: run_command(git status)` 仍能拦住对应 `Bash` 调用。新的始终允许和 `/permissions` 写入 `Bash(...)`。重放或恢复时，旧的 `run_command` 调用映射到 `Bash`
- [x] 12.7 白名单继续只作用于 `Bash`，并且带 shell 控制符的命令不算安全。Explore 只能跑只读 `git` 和通过 `is_safe_command()` 的 `Bash`。plan-only 继续拦截全部 `Bash`。`read` 继续拒绝全部 `Bash`。Worktree 子 Agent 的 `Bash` 在该树内执行
- [x] 12.8 `/cmd` 仍是人手入口，内部改调 `Bash`。`git` 和 `test_runner` 保留。CLI、TUI、网页对同一条 `Bash` 调用给出同类结果
- [x] 12.9 全量 `pytest` 通过

## 本次范围摘要

要做：

- 工具表只注册 `Bash`，取消向模型暴露 `run_command`
- 参数保留 `command`、`timeout`、`cwd`、`background`
- 命令经过系统 shell，允许管道、串联和重定向；前台和后台同一启动方式
- Windows 使用系统默认 shell `cmd.exe`
- 超时继续默认 30 秒、上限 120 秒
- 现有黑名单改在整行上检查；不再因管道、串联、重定向拒绝；继续拒绝空命令和多行命令
- 白名单只作用于 `Bash`，带控制符的命令仍要询问
- 新规则写成 `Bash(...)`；旧规则 `run_command(...)` 继续命中；带通配符的 allow 不放行带控制符的命令
- 保留流式输出、取消或超时结束进程树、现有结果摘要、工作区 `cwd`、后台任务和 `await_job`
- `/cmd` 内部改调 `Bash`；保留 `git` 和 `test_runner`
- 系统提示、工具说明、mock、后台白名单、Explore 过滤、Hook 条件和网页命令工具集合改认 `Bash`
- 旧 `run_command` 调用重放时映射到 `Bash`
- README、当前设计说明、Hook 示例和运行时代码改用 `Bash`
- 历史规格和验收报告保持原文

不做：

- 按 MewCode 把超时改成 120 / 600，或只保留 `command` 和 `timeout`
- 等到命令结束才返回，取消流式输出
- `run_command` 继续作为模型可见别名
- 把 `/cmd` 改名为 `/bash`
- Windows 优先 Git Bash，或固定 PowerShell
- 改用 MewCode 的较窄危险命令列表，或扩大只读白名单
- 旧规则不再接受
- 改成 MewCode 的 `STDOUT:` / `STDERR:` 文本
- OS 级沙箱或 cgroup
- 取消 `git` 和 `test_runner`
- 旧调用不再映射
- 回写历史规格里的旧工具名
