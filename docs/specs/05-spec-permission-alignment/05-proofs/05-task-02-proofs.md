# 任务 02 证明 - 黑名单补齐和敏感路径禁写

## 任务摘要

本任务保持现有命令硬拦截，并补上文档中的高危模式。fork bomb 的 `|` 落在 token 内部，原先不会被管道检查拦住，现在会在审批前拒绝。内置写类工具在路径解析后拒绝改写 `.env`、本地/项目权限文件、`.microcode/skills/` 和 `.microcode/mcp.json`。`/permissions`、始终允许和本会话放行仍能写规则。读取这些路径不因本次禁写而新增拒绝。

## 本任务证明了什么

- 现有黑名单仍在：普通 `git push` 不被拒绝，`git push --force` 仍被拒绝。
- 根目录 `rm -rf`、`mkfs`、`dd` 写设备、`chmod -R 777 /`、fork bomb、`curl`/`wget` 管道到 shell、重定向覆盖磁盘设备都会失败，并且不询问。`yes` 和本地 allow 打不开这些命令。
- `write_file` 不能改写 `permissions.local.yaml`、`permissions.yaml`、技能文件和 `mcp.json`，内容保持不变。
- `edit_file`、`patch_file`、`batch_copy`、`batch_move`、`batch_delete` 同样走禁写。
- `../` 绕不过禁写。普通文件写入仍走现有审批。
- `read_file` 仍能读取禁写名单中的路径。`/permissions`、始终允许和本会话放行仍能写规则。
- 路径越界和普通批量写操作回归通过。

## 证据摘要

- `pytest tests/test_command_guard.py` 通过 8 个测试。
- `pytest tests/test_permission_alignment.py -k "blacklist or denywrite"` 通过 10 个测试。
- `pytest tests/test_tools.py tests/test_batch_ops.py` 通过 41 个测试。

## 证据：现有命令黑名单回归

**证明内容：** 现有硬拦截仍在，普通 `git push` 不被黑名单拒绝，`git push --force` 仍被拒绝。

**为何重要：** 任务 2.0 要求黑名单只增不减，不能因为白名单而放宽旧拦截。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py -q
```

**结果摘要：** 8 个命令防护测试全部通过。

```text
........                                                                 [100%]
8 passed in 1.37s
```

## 证据：文档高危模式和敏感路径禁写

**证明内容：** fork bomb 和 `curl` 管道到 shell 失败且不询问；`write_file` 不能改写 `.microcode/permissions.local.yaml`。

**为何重要：** 这是任务 2.0 对黑名单补齐和禁写名单的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_alignment.py -q -k "blacklist or denywrite"
```

**结果摘要：** 10 个黑名单和禁写测试通过。

```text
..........                                                               [100%]
10 passed, 10 deselected in 1.46s
```

## 证据：路径越界和普通写入回归

**证明内容：** 内置工具仍不能离开工作区，普通文件写入和批量操作继续可用，`.env` 删除仍被拒绝。

**为何重要：** 禁写扩大后，不能把普通工作区写入或路径沙箱一起改坏。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tools.py tests/test_batch_ops.py -q
```

**结果摘要：** 41 个工具和批量操作测试全部通过。

```text
.........................................                                [100%]
41 passed in 3.53s
```

## 审阅结论

任务 2.0 已补上 fork bomb 硬拦截，并让内置写类工具不能改写约定的敏感路径。现有黑名单、普通 `git push` 审批入口、路径沙箱和规则写入入口保持可用。
