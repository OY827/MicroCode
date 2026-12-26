# 任务 02 证明 - 创建后设置、显式 cwd 和控制面分离

## 任务摘要

本任务补上新建 Worktree 后的四步设置：复制本地配置、设置 `core.hooksPath`、链接依赖目录、按 `.worktreeinclude` 复制已忽略文件。快速恢复跳过这些步骤。失败只记警告，不中断创建。不默认复制 `.env`。子 Agent 工具 cwd 可以指向 Worktree，图路径另传 `tool_cwd`；Hook、权限、Agent 定义和任务通知仍读主仓库。Worktree 写入不挂主会话 checkpoint。进程不 `chdir`。`Agent` 的 `isolation: worktree` 仍按任务 3.0 再打开。

## 本任务证明了什么

- 新建后，主仓库已有的 `permissions.local.yaml` 出现在 Worktree 中。没有 `.worktreeinclude` 时，Worktree 中没有 `.env`。
- `.worktreeinclude` 列出 `.env` 时，该文件被复制进 Worktree。
- 主仓库存在 `.venv` 时，Worktree 中对应目录是链接；链接失败时只警告，创建仍然成功。
- 工具 cwd 设为 Worktree 后写入 `server.py`，只有 Worktree 文件变化。指向主仓库的绝对路径写入失败。进程 cwd 保持启动目录。
- 上述写入仍触发主仓库 Hook。主会话 `/undo` 不把这次 Worktree 写入改到主仓库。
- 权限规则、Agent 定义加载和任务通知查找仍使用主仓库路径。

## 证据摘要

- `pytest tests/test_worktree.py tests/test_hooks.py tests/test_checkpoint.py -q`：65 passed。
- 临时仓库脚本核对：本地配置已复制、默认不带 `.env`、`.venv` 为链接、Worktree 写入不改主仓库、绝对路径被拒绝、进程 cwd 不变、`.worktreeinclude` 可复制 `.env`。
- 全量 `pytest -q`：790 passed。

## 证据：任务证明测试

**证明内容：** 创建后设置、链接或警告、显式工具 cwd、主仓库 Hook、`/undo` 边界和控制面路径都有自动化测试。

**为何重要：** 后续 `Agent` 隔离依赖这些步骤。本地密钥不能默认铺进每棵树；工具进 Worktree 后，控制面仍要读主仓库。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_worktree.py tests/test_hooks.py tests/test_checkpoint.py -q
```

**结果摘要：** 65 个测试全部通过。覆盖复制本地配置、不默认复制 `.env`、`.worktreeinclude`、`.venv` 链接或警告、工具 cwd 隔离、主仓库 Hook、`/undo` 和控制面路径。

```text
.................................................................        [100%]
65 passed in 36.70s
```

## 证据：临时仓库核对创建后设置和隔离写入

**证明内容：** 在临时 Git 仓库中创建 Worktree，检查本地配置、`.env`、`.venv` 链接、`core.hooksPath`、工具 cwd 写入和进程 cwd。

**为何重要：** 这是任务要求的运行时核对，确认设置和路径守卫不只存在于单元断言里。

**命令：** 临时仓库写入 `permissions.local.yaml`、`.env` 和 `.venv` 后创建 `agent-proof010`，再用 `ToolContext(cwd=Worktree, control_cwd=主仓库)` 写入 `server.py`。随后加上 `.worktreeinclude` 再创建 `agent-proof011`。

**结果摘要：** 本地配置已复制，默认没有 `.env`。`.venv` 是链接，标记文件可读。`core.hooksPath` 指向主仓库 `.git/hooks`。Worktree 中的 `server.py` 已改，主仓库保持原样。指向主仓库的绝对路径写入失败。进程 cwd 未变。列出 `.env` 后，第二棵树复制了该文件。证明使用临时仓库和占位值，没有读取真实密钥。

```text
copied_permissions True
default_env_absent True
venv_linked True
venv_marker dep
hooksPath C:\Users\83596\AppData\Local\Temp\tmpqsd94ruj\.git\hooks
write_ok True
parent_server print('main')
worktree_server print('worktree')
escape_blocked True
process_cwd_unchanged True
include_env SECRET=demo
```

## 证据：全量回归

**证明内容：** 创建后设置和控制面分离没有破坏现有测试。

**为何重要：** 图路径新增可选 `tool_cwd` 后，未隔离调用必须保持原行为。权限、取消、Hook 和 checkpoint 回归应继续通过。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 790 个测试全部通过。第一次全量运行时 `test_cancel_during_tool_keeps_finished_results_and_marks_the_rest` 因取消时机出现空结果列表，单独复跑和随后的全量复跑都通过。该用例依赖 0.12 秒取消窗口，与本次 Worktree 设置无关。

```text
790 passed in 210.88s (0:03:30)
```

## 审阅结论

新建 Worktree 已经能拿到本地配置和依赖链接，默认不复制 `.env`。工具可以在 Worktree 路径下写文件，主仓库 Hook、权限、定义和任务表仍走主仓库，主会话 `/undo` 也不会按相对路径改到主仓库同名文件。任务 2.0 的证明材料齐全。`isolation: worktree` 仍留给任务 3.0。
