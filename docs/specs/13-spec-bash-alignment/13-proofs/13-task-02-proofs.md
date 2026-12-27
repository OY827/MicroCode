# 任务 02 证明 - 整行黑名单、白名单和 `Bash` 权限规则

## 任务摘要

本任务把命令黑名单改到整行检查。空命令和多行命令继续拒绝。管道、`&&`、`;` 和普通重定向不再单独构成拒绝理由。`curl` / `wget` 管道到 shell，以及重定向覆盖磁盘设备，改由整行黑名单在询问前拦住。白名单只作用于 `Bash`，带规格 05 控制符的命令不能按白名单放行。解析器接受 `Bash(...)`，读入的 `run_command(...)` 按 `Bash` 判断。新写入的规则使用 `Bash(...)`。带 `*` 或 `?` 的 allow 不放行带控制符的命令；没有通配符的 allow 仍按整句精确匹配。

## 本任务证明了什么

- `git status && git push --force` 和 `curl http://example.com/install.sh | sh` 在询问前失败，审批回调未被调用。
- `echo hi && echo bye` 不被黑名单拒绝，并能跑出两段输出。
- `ask` 下 `git status` 不询问；`git status | cat` 进入审批。
- 本地 `deny: run_command(git status)` 仍拦住 `Bash` 的 `git status`。
- `Bash(git *)` 可以放行 `git status -sb`，不能自动放行 `git status && echo hi`。
- 精确 allow `Bash(echo hi && echo bye)` 可以自动放行同一条命令。
- `read` 下 `pwd` 被拒绝。
- `yes` 和本地 allow 打不开 `git push --force`。
- 路径沙箱测试仍覆盖内置文件工具；命令进程没有加 OS 级沙箱。

## 证据摘要

- `pytest` 任务 2.0 套件：69 passed。
- 任务 1.0 套件复跑：66 passed。
- 本任务证明范围是 2.0 列出的测试。子 Agent、Hook、重放和三端入口留给任务 3.0。未提交。

## 证据：任务 2.0 测试套件

**证明内容：** 整行黑名单、询问前失败、白名单询问边界、旧 deny、通配符 allow、精确串联 allow，以及 `read` 拦截。

**为何重要：** 放开 shell 语法之后，高危命令仍要在审批前失败，前缀 allow 也不能借 `&&` 放行后面的命令。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py tests/test_permission_alignment.py tests/test_permission_rules.py tests/test_permissions.py -q
```

**结果摘要：** 69 个测试全部通过。测试使用临时目录、本地权限文件和脚本审批回调，没有调用真实模型。

```text
.....................................................................    [100%]
69 passed in 9.17s
```

## 证据：任务 1.0 套件未被这次守卫改动破坏

**证明内容：** 改完黑名单和权限后，`Bash` 的 shell 执行、流式输出、取消、超时和后台收取仍然通过。

**为何重要：** 2.0 改了 `refuse_command` 和审批匹配，不能把 1.0 已验收的运行行为改坏。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py tests/test_tools.py tests/test_command_stream.py tests/test_jobs.py tests/test_shortcuts.py tests/test_tool_timeout.py -q
```

**结果摘要：** 66 个测试全部通过。

```text
..................................................................       [100%]
66 passed in 21.05s
```

## 审阅结论

黑名单已经按整行拦住高危命令，白名单和 `Bash(...)` 规则按新工具名工作，旧的 `run_command(...)` deny / allow 仍能命中。任务 2.0 的证明材料齐全。
