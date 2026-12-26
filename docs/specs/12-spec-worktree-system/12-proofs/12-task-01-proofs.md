# 任务 01 证明 - Worktree 模块、slug、创建恢复和变更检测

## 任务摘要

本任务新增 `microcode/worktree/`，拆出模型、slug、管理器、创建后设置、变更检测、清理和通知。管理器 git 命令设置 `GIT_TERMINAL_PROMPT=0`、空 `GIT_ASKPASS`，并丢弃 stdin。并发创建用 `threading.Lock`。合法 slug 会在 `.microcode/worktrees/` 下创建 Worktree，分支名为 `worktree-<flatSlug>`。已存在且能读出 HEAD 的目录走快速恢复。变更检测在 git 失败时视为有变更。有变更且未确认丢弃时拒绝删除。`.gitignore` 继续忽略 `.microcode/worktrees/`。

## 本任务证明了什么

- 合法 slug 能创建 Worktree，目录和分支名符合规格。非法 slug 失败，仓库外不出现新目录。
- 已存在的 Worktree 走快速恢复，不再次执行 `git worktree add`。
- 干净树无变更；改文件或新增 commit 后有变更；模拟 git 失败时视为有变更。
- 有变更时未确认丢弃的删除被拒绝。非 Git 仓库创建失败，已有文件保持原样。
- `git worktree list` 能看到临时名 `agent-3f2b1c0a` 和分支 `worktree-agent-3f2b1c0a`。

## 证据摘要

- `pytest tests/test_worktree.py -q`：8 passed。
- 临时仓库创建后，`git worktree list` 列出主仓库和 `worktree-agent-3f2b1c0a`。
- `git check-ignore` 命中 `.gitignore` 的 `.microcode/*`。
- 全量 `pytest -q`：780 passed。

## 证据：管理器单元测试

**证明内容：** 新增 `tests/test_worktree.py`，覆盖 slug、创建、快速恢复、变更检测、删除保护和忽略规则。

**为何重要：** 后续 `Agent` 隔离依赖这套管理器。非法名称和失败的 git 检查都不能落到仓库外或误删目录。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_worktree.py -q
```

**结果摘要：** 8 个测试全部通过。测试使用临时 Git 仓库和本地 `user.name` / `user.email`，没有读取真实密钥。

```text
........                                                                 [100%]
8 passed in 5.48s
```

## 证据：`git worktree list` 看到新建树

**证明内容：** 在临时 Git 仓库中用管理器创建 `agent-3f2b1c0a` 后，列出 worktree。

**为何重要：** 这是任务要求的 CLI 核对，确认目录和分支真的由 git 登记。

**命令：** 临时仓库中调用 `WorktreeManager.create("agent-3f2b1c0a")`，再执行 `git worktree list`。

**结果摘要：** 列表同时包含主仓库和新建 Worktree。路径在 `.microcode/worktrees/agent-3f2b1c0a`，分支为 `worktree-agent-3f2b1c0a`。

```text
path C:\Users\83596\AppData\Local\Temp\mc-wt-24twjgrg\.microcode\worktrees\agent-3f2b1c0a
branch worktree-agent-3f2b1c0a
C:/Users/83596/AppData/Local/Temp/mc-wt-24twjgrg                                     053daf0 [master]
C:/Users/83596/AppData/Local/Temp/mc-wt-24twjgrg/.microcode/worktrees/agent-3f2b1c0a 053daf0 [worktree-agent-3f2b1c0a]
```

## 证据：worktrees 目录保持忽略

**证明内容：** `.microcode/worktrees/` 继续被 git 忽略，不入库。

**为何重要：** Worktree 是本地隔离副本，不能进入版本库。

**命令：**

```powershell
git check-ignore -v .microcode/worktrees/agent-3f2b1c0a
```

**结果摘要：** 命中 `.gitignore` 第 10 行的 `.microcode/*`。

```text
.gitignore:10:.microcode/*	.microcode/worktrees/agent-3f2b1c0a
```

## 证据：全量回归

**证明内容：** 新增模块后，现有测试继续通过。

**为何重要：** 任务 1.0 不能破坏已验收的工具、子 Agent 和 Hook 行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 780 个测试全部通过。

```text
780 passed in 156.99s (0:02:36)
```

## 审阅结论

管理器已经能按安全名称创建或恢复 Worktree，并能在有变更或 git 检查失败时保留目录。任务 1.0 的证明材料齐全。
