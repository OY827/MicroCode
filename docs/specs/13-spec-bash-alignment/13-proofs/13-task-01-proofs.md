# 任务 01 证明 - 命令工具改名为 `Bash` 并走系统 shell

## 任务摘要

本任务把命令工具名改为 `Bash`，工具表只注册这个名字。前台和后台都把 `command` 交给系统 shell：Windows 使用系统默认 shell，POSIX 使用 `/bin/sh`。参数仍是 `command`、`timeout`、`cwd`、`background`。流式输出、取消、超时、`cwd` 工作区限制、`/cmd` 和 120 秒内部超时都保留。`git` 和 `test_runner` 继续用原来的 argv 启动。

为让 1.0 的串联证明能跑通，命令守卫不再仅仅因为 `|`、`&&`、`;` 或重定向就拒绝。空命令、多行命令和现有危险命令检查仍在执行前生效。整行黑名单补强、白名单和 `Bash(...)` 规则留给任务 2.0。

## 本任务证明了什么

- 内置工具表含 `Bash`，查找 `run_command` 得到空。模型可见 schema 仍有 `command`、`timeout`、`cwd`、`background`。
- `python -c` 普通命令能跑；`echo hi && echo bye` 能看到两段输出。
- 前台命令在结束前就能看到第一段增量输出；取消或超时后进程退出，超时文案含 `timed out`。
- `cwd` 指向工作区内子目录时命令在该目录执行；指向工作区外时失败。
- `background=true` 立刻返回 job id，`await_job` 能收到输出；后台串联命令同样走 shell。
- `/cmd` 解析后的工具名是 `Bash`。`Bash` 内部超时仍为 120 秒，执行层兜底 125 秒。
- CLI 里 `/cmd echo hi && echo bye` 的过程工具名是 `Bash`，输出含 `hi` 和 `bye`。

## 证据摘要

- `pytest` 任务 1.0 套件：66 passed。
- CLI：临时目录启动 `--mock --yes --no-tui` 后执行 `/cmd echo hi && echo bye`，stderr 出现 `Bash [ok]`，stdout 摘要含两段文本。
- 本任务证明范围是 1.0 列出的测试和 CLI。其余仍调用旧名字的测试留给任务 2.0 和 3.0。未提交。

## 证据：任务 1.0 测试套件

**证明内容：** 工具名、shell 串联、流式输出、取消、超时、cwd、后台收取、`/cmd` 和内部超时。

**为何重要：** 这是任务 1.0 要求的回归，确认改名和 shell 启动后，原先的运行优点还在。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py tests/test_tools.py tests/test_command_stream.py tests/test_jobs.py tests/test_shortcuts.py tests/test_tool_timeout.py -q
```

**结果摘要：** 66 个测试全部通过。测试使用临时目录和本地进程，没有调用真实模型。

```text
..................................................................       [100%]
66 passed in 24.35s
```

## 证据：CLI `/cmd` 走 `Bash` 并执行串联命令

**证明内容：** 在临时工作区启动 MicroCode，执行 `/cmd echo hi && echo bye`。

**为何重要：** 人手入口仍叫 `/cmd`，内部已经改调 `Bash`，并且当前平台默认 shell 能跑 `&&`。

**命令：** 临时目录中运行 `microcode --cwd <tmp> --mock --yes --no-tui`，再输入 `/cmd echo hi && echo bye` 和 `/exit`。

**结果摘要：** 过程行是 `Bash [ok]`。命令摘要含 `hi` 和 `bye`，`exit_code: 0`。CLI 在 `/exit` 后以非零码结束，这是交互会话收尾，命令本身成功。

```text
permission mode: yes
Interactive session. Type /help or /exit.
session: 20261226-144611
you> Bash [ok]
exit_code: 0

stdout:
hi

bye
you> Memory tiers unchanged.
bye
```

## 审阅结论

命令工具已经以 `Bash` 对外，前台和后台都经过系统 shell，同时继续流式输出、可取消、可指定工作目录并可用 `await_job` 收取。任务 1.0 的证明材料齐全。
