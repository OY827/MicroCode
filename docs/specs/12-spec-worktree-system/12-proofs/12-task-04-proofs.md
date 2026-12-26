# 任务 04 证明 - 过期清理、文档和三端接入

## 任务摘要

本任务在 CLI / TUI 和网页启动时各扫一次 `.microcode/worktrees/`。过期清理只处理 `agent-` 加 8 位小写 hex 的临时名：跳过仍在运行的树，未满 24 小时跳过，有未提交修改、新 commit 或未推送 commit 则保留，其余删除目录和分支。图路径和 loop 路径都走同一套 `Agent` 隔离。mock 增加 `discover-agent-worktree `。`README.md` 和 `docs/design.md` 补上 Worktree 说明。

## 本任务证明了什么

- 超过 24 小时、无变更、名称匹配临时模式的树在启动扫描后被删除。
- 未满 24 小时、有未提交修改、有新 commit、有未推送 commit、名称不匹配临时模式，或仍在运行占用的树被保留。
- 图路径和 loop 路径对同一条 `isolation: worktree` 调用，主仓库文件都不被改，摘要带保留说明。
- TUI 和网页对带 isolation 的定义式调用给出清理说明。
- CLI `--mock --once --yes` 先发现 `Agent`，再以 `isolation=worktree` 调用 `general`。主仓库 `server.py` 保持原样。
- 未要求隔离的规格 11 测试继续通过。现有 `git` 工具动作列表不含 `worktree`。
- `README.md` 写明 Worktree 目录、`isolation: worktree`、保留或清理，以及合并不做内置工具。`docs/design.md` 写明隔离副本和主会话 `/undo` 边界。

## 证据摘要

- `pytest tests/test_worktree.py tests/test_agents.py tests/test_web_commands.py tests/test_tui.py -q`：94 passed。
- CLI 证明：主仓库 `server.py` 仍是 `print('main')`，Worktree 内写成 `changed`，结果含 `Worktree kept at`。
- 全量 `pytest -q`：809 passed。

## 证据：任务证明测试

**证明内容：** 过期扫描、双引擎隔离、TUI / 网页摘要，以及未隔离规格 11 行为都有自动化测试。

**为何重要：** 异常退出留下的临时树必须在启动时安全清掉。三端和双引擎要对同一条隔离调用给出同类结果。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_worktree.py tests/test_agents.py tests/test_web_commands.py tests/test_tui.py -q
```

**结果摘要：** 94 个测试全部通过。

```text
........................................................................ [ 76%]
......................                                                   [100%]
94 passed in 57.30s
```

## 证据：CLI mock 隔离写入

**证明内容：** 临时 Git 仓库中执行任务写明的 CLI 命令。

**为何重要：** 这是任务要求的端到端证明：先发现 `Agent`，再以 `isolation=worktree` 调用 `general`，主仓库文件不被改。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd <tmp> --mock --once --yes "discover-agent-worktree general /write server.py::changed"
```

**结果摘要：** 返回码 0。stderr 显示 `Agent` 调用带 `'isolation': 'worktree'`。主仓库 `server.py` 仍是 `print('main')\n`。Worktree 内 `server.py` 为 `changed`。摘要含保留路径和分支。

```text
→ tool Agent {'description': '/write server.py::changed', 'prompt': '/write server.py::changed', 'subagent_type': 'general', 'isolation': 'worktree'}
Worktree kept at C:\Users\83596\AppData\Local\Temp\mc-wt-bbq_bsvf\.microcode\worktrees\agent-75f0f582 on branch worktree-agent-75f0f582. Review before merge.
parent_server "print('main')\\n"
child_server 'changed'
```

## 证据：文档检查

**证明内容：** `README.md` 和 `docs/design.md` 已写入任务要求的说明。

**为何重要：** 使用者需要知道隔离目录、保留或清理措辞、合并不做内置工具，以及 `/undo` 不恢复 Worktree 内文件。

**结果摘要：**

- `README.md`：调用传入 `isolation: worktree`，或定义里写了该字段时，子 Agent 在 `.microcode/worktrees/` 的独立 Git Worktree 中改文件。无有效改动返回 `Worktree cleaned up.`；有改动返回 `Worktree kept at <path> on branch <branch>. Review before merge.`。合并不做内置工具。
- `docs/design.md`：Worktree 子 Agent 改的是隔离副本；主会话 `/undo` 不恢复 Worktree 内文件。

## 证据：全量回归

**证明内容：** 过期清理和三端接入后，现有测试继续通过。

**为何重要：** 权限、取消、MCP 审批、压缩和未隔离的规格 11 子 Agent 行为不能被这次接入破坏。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 809 个测试全部通过。

```text
809 passed in 204.26s (0:03:24)
```

## 审阅结论

启动扫描已按五层过滤处理过期临时树。CLI、TUI、网页，以及图路径和 loop 路径，对带 `isolation: worktree` 的定义式调用给出同类隔离结果。文档已补上 Worktree 边界。任务 4.0 的证明材料齐全。四个父任务都已完成；下一步按 Task Mode 等待确认后再进入验证。
