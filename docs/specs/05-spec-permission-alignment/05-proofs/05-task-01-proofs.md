# 任务 01 证明 - 安全命令白名单和判定顺序

## 任务摘要

本任务给 `run_command` 增加固定只读白名单。`ask` 模式下，名单中的命令在未命中黑名单和 deny 时直接执行，不再询问。`read` 和本地 deny 仍然先拦截。`python -c "print(1)"` 这类非名单命令继续进入审批。`git`、`web_search` 等其他工具不走白名单。

## 本任务证明了什么

- `git status`、`git status -sb` 命中白名单；`git statusfoo`、Tab 分隔、`PWD` 和带管道的命令不命中。
- `ask` 下 `git status` 不询问并真正执行；Windows 上没有 `pwd` 可执行文件时，`pwd` 仍跳过询问，且不会被当成用户拒绝。
- 本地 `deny: run_command(git status)` 盖过白名单，命令不执行。
- `read` 模式下 `pwd` 被拒绝，也不询问。
- `python -c "print(1)"` 在 `ask` 下仍询问；`yes` 和本地 allow 仍按规格 04 放行。
- CLI 在临时工作区先 `/mode ask`，再跑 `/cmd git status`，输出里没有审批提示，命令结果回到会话。

## 证据摘要

- `pytest tests/test_permission_alignment.py -k "whitelist"` 通过 11 个测试。
- deny 和 `read` 相关用例通过 2 个测试。
- CLI 两次 `--once` 都退出码 0；第二次运行出现 `run_command [ok]` 和 `git status` 结果，没有 `Approve?`。

## 证据：白名单匹配和 ask 下直接执行

**证明内容：** 名单命中规则成立，`ask` 下白名单命令不询问并执行，非名单命令仍询问。

**为何重要：** 这是任务 1.0 的主行为：只读命令少问一次，同时不把普通命令自动放行。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_alignment.py -q -k "whitelist"
```

**结果摘要：** 11 个白名单测试全部通过。

```text
...........                                                              [100%]
11 passed in 1.60s
```

## 证据：deny 和 read 盖过白名单

**证明内容：** 本地 deny 命中时 `git status` 不执行；`read` 模式下 `pwd` 被拒绝。

**为何重要：** 白名单不能打开 deny，也不能把只读会话重新变成可执行会话。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_alignment.py -q -k "whitelist_deny or whitelist_read"
```

**结果摘要：** 2 个拦截测试通过。

```text
..                                                                       [100%]
2 passed, 9 deselected in 2.79s
```

## 证据：CLI 在 ask 下跑白名单命令

**证明内容：** 临时工作区先把模式设为 `ask`，再用 `--mock` 执行 `git status`。命令真正跑完，会话收到结果，过程中没有审批提示。

**为何重要：** 单元测试之外，还要确认 CLI 默认审批路径在白名单命中后不再弹出询问。

**命令：**

```powershell
$tmp = Join-Path $env:TEMP "microcode-spec05-wl-e56b8e51"
$env:MICROCODE_HOME = Join-Path $tmp "user-home"
git -C $tmp init
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui "/mode ask"
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui --resume 20261224-034600 "/cmd git status"
```

**结果摘要：** `/mode ask` 后会话模式为 `ask`。随后 `git status` 以退出码 0 完成，输出包含分支信息和 `run_command [ok]`。检查结果为 `APPROVAL_PROMPT=no`、`RUN_COMMAND_PROMPT=no`。临时目录和 `MICROCODE_HOME` 都指向系统临时路径，没有读写真实用户主目录里的规则文件。

```text
=== MODE RUN ===
config: using mock model
approval: prompt for writes and commands
ask_user: disabled (--once)
session: 20261224-034600
permission mode: ask — prompt for writes and commands
=== CMD RUN ===
config: using mock model
approval: prompt for writes and commands
ask_user: disabled (--once)
session: resumed 20261224-034600
→ tool run_command {'command': 'git status'}
On branch master
No commits yet
Untracked files:
  (use "git add <file>..." to include in what will be committed)
	.microcode/
nothing added to commit but untracked files present (use "git add" to track)
← run_command [ok]
exit_code: 0
stdout:
On branch master
No commits yet
Untracked files:
  (use "git add <file>..." to include in what will be committed)
	.microcode/
nothing added to commit but untracked files present (use "git add" to track)
[stop] no_tool_calls
Tool result:

exit_code: 0

stdout:
On branch master

No commits yet

Untracked files:
  (use "git add <file>..." to include in what will be committed)
	.microcode/

nothing added to commit but untracked files present (use "git add" to track)
APPROVAL_PROMPT=no
RUN_COMMAND_PROMPT=no
EXIT=0
```

## 审阅结论

任务 1.0 已把安全命令白名单接到 `run_command` 的审批顺序里。`ask` 下名单命令可以直接执行，`read` 和 deny 仍然先拦住，非名单命令继续询问。
