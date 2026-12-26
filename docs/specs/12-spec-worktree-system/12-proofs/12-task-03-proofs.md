# 任务 03 证明 - Agent 集成、通知、自动提交和自动清理

## 任务摘要

本任务把 `isolation: worktree` 接到 `Agent`。调用传入 `worktree`，或定义里写了 `worktree` 时，先按 plan-only 规则拦截，再创建临时树。空的调用值不能关掉定义里的隔离。`team_name` 继续失败。子任务文本前面加上 `[WORKTREE CONTEXT]`。子 Agent 结束后，管理器提交有效改动并排除 `.env`；无有效变更则删除目录和分支，有变更则保留路径和分支。Skill `fork` 和 Hook `agent` 不自动建树。Fork 只有显式 isolation 才隔离。

## 本任务证明了什么

- 调用 `isolation: worktree` 后，子 Agent 写文件发生在对应 Worktree，主仓库同名文件不变。
- 定义 isolation 且调用未传或传空值时，同样进入 Worktree。未要求隔离时不创建 `.microcode/worktrees/`。
- Fork 默认不建树；Fork 带 `isolation: worktree` 时建树。
- `team_name` 失败。子任务含 `[WORKTREE CONTEXT]`、Worktree 路径和主仓库路径。
- 有改动时结果含 `Worktree kept at`；无改动时删除并含 `Worktree cleaned up.`。管理器提交不含 `.env`。子 Agent 已自行 commit 时不再重复提交。
- plan-only 下带 isolation 仍不能启动 Fork 或 `general`。Skill `fork` 和 Hook `agent` 不创建 Worktree。
- 两个并行 Worktree 子 Agent 改同名文件互不影响。非 Git 仓库启动失败，主工作区文件不动。超时转后台时不销毁已创建的树。取消无改动的前台子 Agent 后清理。

## 证据摘要

- `pytest tests/test_worktree.py tests/test_agents.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py -q`：95 passed。
- 临时仓库脚本：隔离写入后主仓库不变，结果含保留说明；无改动的 Explore 返回清理说明。
- 全量 `pytest -q`：802 passed。

## 证据：任务证明测试

**证明内容：** Agent 隔离、定义 isolation、Fork、通知、提交排除 `.env`、清理或保留、plan-only、Skill / Hook 不建树、并行互不影响都有自动化测试。

**为何重要：** 规格 11 原先拒绝 `isolation: worktree`。本任务改为真正隔离，同时不能放宽 plan-only、后台白名单和团队路径。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_worktree.py tests/test_agents.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py -q
```

**结果摘要：** 95 个测试全部通过。

```text
........................................................................ [ 75%]
.......................                                                  [100%]
95 passed in 50.57s
```

## 证据：临时仓库核对保留和清理

**证明内容：** 在临时 Git 仓库中，`general` 带 `isolation: worktree` 改 `server.py`；随后无改动的 `explore` 带同样 isolation。

**为何重要：** 这是任务要求的运行时核对，确认主仓库文件不动，并且保留或清理说明会回到调用方。

**命令：** 临时仓库中发现 `Agent` 后，先调用 `general` 写 `server.py`，再调用只读 `explore`。

**结果摘要：** 主仓库 `server.py` 仍是 `print('main')`。子 Agent 写入落在保留的 Worktree。有改动时结果含 `Worktree kept at`。无改动的 Explore 返回 `Worktree cleaned up.`，对应临时树被删除。

```text
kept_ok True
kept_note True
parent print('main')
kept_count 1
child print('child')
cleaned_ok True
cleaned_note True
remaining_after_clean 1
```

说明：`remaining_after_clean` 为 1，是因为先保留下来的 `general` 树仍在；无改动的 Explore 树已被删除。

## 证据：全量回归

**证明内容：** Agent 集成后，现有测试继续通过。

**为何重要：** 未要求隔离的子 Agent、审批、取消和 Hook 行为不能被这次接入破坏。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 802 个测试全部通过。

```text
802 passed in 206.28s (0:03:26)
```

## 审阅结论

`Agent` 已能按调用或定义进入 Worktree，子任务带有上下文通知，结束后按有效变更提交、保留或清理。主仓库文件、plan-only、Skill `fork`、Hook `agent` 和 `team_name` 边界仍在。任务 3.0 的证明材料齐全。过期清理、文档和三端接入留给任务 4.0。
