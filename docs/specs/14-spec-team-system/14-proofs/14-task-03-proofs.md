# 任务 03 证明 - In-process 队员、Worktree、空闲续写和计划审批

## 任务摘要

本任务把已建团队后的队员接到 In-process 后端。`backendType` 恒为 `in-process`，不检测 tmux 或 iTerm2。未建团队就传 `team_name` 会失败，并提示先 `TeamCreate`。已有活动团队且 `name` 非空时，`Agent` 会 spawn 队员；不带 `name` 的调用仍走普通 SubAgent。队员默认进入 `team-<team>/<name>` Worktree，主仓库同名文件保持原样。队员不能调用 `Agent` 或 `TeamCreate`。空闲后可用 `SendMessage` 续写；线程停止后从 transcript 恢复。`plan_mode_required=true` 时，Lead 批准前不能改文件，批准后仍走现有用户审批。

## 本任务证明了什么

- 未建团队时传入 `team_name` 失败，输出提示先 `TeamCreate`。
- `TeamCreate` 之后，只传非空 `name` 的 `Agent` 调用会 spawn 队员，并返回队员 id、名字和 Worktree。
- 不带 `name` 的 `Agent` 调用仍走普通 SubAgent，返回摘要而不是队员 id。
- 非 Git 目录 spawn 队员失败，且不创建 `.microcode/worktrees/`。
- 两个队员并行改不同文件时，主仓库同名文件保持原样；队员读到的是自己 Worktree 内文件。
- Worktree 目录展平为 `team-<team>+<name>`；过期清理不会删掉该团队树。
- 队员不能调用 `Agent`，也不能调用 `TeamCreate`。同一团队内重复队员名失败。Explore 队员仍保持只读。
- 队员 A 发给队员 B 的消息会出现在 B 的后续对话里。
- 队员空闲后，Lead 再 `SendMessage` 会带着原对话继续跑。停止后再次发送会从 transcript 恢复；transcript 损坏时明确失败。
- `plan_mode_required=true` 的队员在获批前写文件失败；Lead 批准后，写文件重新进入现有用户审批。
- 主会话 checkpoint 不会记下队员 Worktree 内的改动。

## 证据摘要

- `pytest tests/test_teams.py tests/test_agents.py tests/test_worktree.py tests/test_plan_only.py -q`：86 passed。
- 临时 Git 仓库里直接 spawn 队员 `alice`，主仓库 `server.py` 仍是 `print('main')`，Worktree 副本变成 `print('alice')`，随后 `SendMessage` 续写成功。
- 非 Git 临时目录里 `TeamCreate` 成功，spawn 失败，且没有 `.microcode/worktrees/`。
- 本任务不提交。工作区里规格 13 的未提交改动保持原样。

## 证据：任务 3.0 测试套件

**证明内容：** 队员分发、非 Git 失败、并行 Worktree 隔离、工具边界、互信、空闲续写、transcript 恢复、计划审批，以及普通 SubAgent、Worktree 和 plan-only 回归。

**为何重要：** 这是任务 3.0 列出的自动化证明。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_teams.py tests/test_agents.py tests/test_worktree.py tests/test_plan_only.py -q --tb=short
```

**结果摘要：** 86 个测试全部通过。测试使用临时目录；涉及队员 Worktree 的用例使用临时 Git 仓库和本地 `user.name` / `user.email`。没有调用真实模型。

```text
........................................................................ [ 83%]
..............                                                           [100%]
86 passed in 73.05s
```

## 证据：临时 Git 仓库中的队员 spawn、隔离和续写

**证明内容：** 未建团队传 `team_name` 失败；建团队后 spawn `alice`；主仓库文件不动；空闲后 `SendMessage` 续写；不带 `name` 的 `Agent` 仍返回普通摘要。

**为何重要：** 审阅者可以独立看到分发条件、Worktree 路径和主仓库隔离。

**命令：**

```powershell
.\.venv\Scripts\python.exe C:\Users\83596\AppData\Local\Temp\microcode-team-task3-demo.py
```

**结果摘要：** 未建团队时提示先 `TeamCreate`。spawn 返回 `backend_type=in-process`，Worktree 目录为 `team-crew+alice`。主仓库仍是 `print('main')`，队员副本是 `print('alice')`。续写后 transcript 含 `please continue` 和 `alice resumed`。不带 `name` 的调用返回 `plain summary`。

```text
no-team False No active team. Create one with TeamCreate first.
created {"team_name": "crew", "lead_id": "lead", "config_path": "C:\\Users\\83596\\AppData\\Local\\Temp\\tmpjmwg4grq\\.microcode\\teams\\crew\\config.json", "backend_type": "in-process"}
spawn True {"agent_id": "e2a445d0645a", "name": "alice", "team_name": "crew", "backend_type": "in-process", "worktree_path": "C:\\Users\\83596\\AppData\\Local\\Temp\\tmpjmwg4grq\\.microcode\\worktrees\\team-crew+alice", "worktree_name": "team-crew/alice"}
backend in-process
worktree team-crew+alice
main print('main')
copy print('alice')
resume True {"delivered": ["e2a445d0645a"], "from": "lead", "type": "text"}
transcript-has-resume True
ordinary True plain summary
```

## 证据：非 Git 目录不能 spawn 队员

**证明内容：** 非 Git 临时目录可以建团队，但不能 spawn 队员，也不会创建 Worktree 目录。

**为何重要：** 规格要求失败点与 Worktree 创建失败同类，并且失败后不留下隔离目录。

**命令：**

```powershell
.\.venv\Scripts\python.exe -c "<TeamCreate then Agent name=alice in a non-git temp dir>"
```

**结果摘要：** 建团队成功。spawn 失败，输出说明当前目录不是 Git 仓库。`worktrees` 目录不存在。

```text
created True
spawn False Cannot spawn teammate: current directory is not a git repository. Use a Git repository and retry.
worktrees False
```

## Reviewer Conclusion

任务 3.0 已经能在活动团队里用 In-process 拉起队员，默认隔离到各自 Worktree，并支持空闲续写、transcript 恢复和 `plan_mode_required`。Coordinator Mode、plan-only 建团队拦截、`--once` 等待和三端接入留给任务 4.0。
