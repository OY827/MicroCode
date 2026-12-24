# 任务 01 证明 - 正则黑名单和内置工具路径沙箱

## 任务摘要

本任务把 `run_command` 的硬拦截改成先拆 argv、再用正则检查命令文本。命中后直接失败，不进入审批。普通 `git push` 不被黑名单拒绝。内置工具路径沙箱和写入 `.env` 的拒绝保持不变。命令进程和 MCP 进程没有新增路径沙箱。

## 本任务证明了什么

- 高危命令仍在询问前被拒绝，包括 `rm -rf`、`git reset --hard`、`git clean`、`git push --force`。
- 普通 `git push` 和 `git push origin main` 不被黑名单拒绝。
- 引号里的 `&&` 仍不触发管道/串联拒绝。
- 本地记住的放行和 `yes` 模式都不能打开 `git push --force`。
- 写入 `.env` 仍被拒绝，内置路径仍不能离开工作区。
- `git` 工具继续拒绝 `push` 动作。

## 证据摘要

- `pytest tests/test_command_guard.py` 通过 8 个测试。
- `blacklist_survives_allow` 通过 1 个测试。
- 路径越界和 `.env` 回归通过 4 个测试。
- 任务 1.6 规定套件 50 个测试通过。

## 证据：命令黑名单回归

**证明内容：** 高危命令被拒绝，普通 `git push` 不被黑名单拒绝。

**为何重要：** 这是任务 1.0 对正则硬拦截和普通 push 边界的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py -q
```

**结果摘要：** 8 个命令防护测试全部通过。

```text
........                                                                 [100%]
8 passed in 2.50s
```

## 证据：放行不能打开黑名单

**证明内容：** 本地记住的 allow 和 `yes` 模式仍不能执行 `git push --force`，并且不会进入审批。

**为何重要：** 规格要求黑名单先于规则和放行模式。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py -k "blacklist_survives_allow" -q
```

**结果摘要：** 该用例通过。

```text
.                                                                        [100%]
1 passed, 7 deselected in 0.89s
```

## 证据：路径沙箱和 `.env` 拒绝

**证明内容：** 内置工具仍不能离开工作区，写入 `.env` 仍被拒绝。

**为何重要：** 任务 1.0 要求保持现有内置沙箱，而不是扩大到命令进程。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tools.py -k "env or escape" -q
```

**结果摘要：** 4 个相关测试通过。

```text
....                                                                     [100%]
4 passed, 23 deselected in 0.97s
```

## 证据：任务 1.6 回归套件

**证明内容：** 命令防护、内置工具和 git 工具回归一起通过。

**为何重要：** 确认黑名单改动没有带偏现有工具行为，`git` 工具仍不提供 push。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py tests/test_tools.py tests/test_git.py -q
```

**结果摘要：** 50 个测试全部通过。

```text
..................................................                       [100%]
50 passed in 7.24s
```

## 审阅结论

任务 1.0 的黑名单已改为拆 argv 后的正则检查。高危命令仍拦得住，普通 `git push` 仍可进入后续审批，内置路径沙箱和 `.env` 拒绝保持不变。
