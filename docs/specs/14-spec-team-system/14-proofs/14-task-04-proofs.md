# 任务 04 证明 - Coordinator Mode、plan-only、`--once` 和三端接入

## 任务摘要

本任务收口团队功能的可选调度、权限边界和入口一致性。Coordinator Mode 默认关闭，只有 `MICROCODE_COORDINATOR_MODE` 为真时，`TeamCreate` 才收窄 Lead 的写文件工具，并注入 Research、Synthesis、Implementation、Verification 四阶段提示。中途改环境变量不会热切换已创建团队。`TeamDelete` 后 Lead 工具表恢复。plan-only 和 `read` 不能 `TeamCreate`，也不能 spawn 可写队员。Skill `fork` 和 Hook `agent` 不建团队。CLI `--once` 会等到本轮队员空闲，再注入 Lead 邮箱通知后退出。图路径、loop 路径、TUI 和网页对同一条团队调用给出同类结果。网页文件树仍显示主仓库。

## 本任务证明了什么

- 未设置 `MICROCODE_COORDINATOR_MODE` 时，`TeamCreate` 后 Lead 仍能看到 `write_file`。
- 设置该变量为真后，`TeamCreate` 使 Lead 看不到 `write_file`，但仍能看到 `read_file` 和 `Bash`。
- 建团队后改掉环境变量，当前团队仍保持 Coordinator 工具表；`TeamDelete` 后写文件工具恢复。
- Coordinator 注入内容含 Research、Synthesis、Implementation、Verification。
- plan-only 和 `read` 下 `TeamCreate` 失败；这两种模式下都不能 spawn 可写队员。
- Skill `fork` 和 Hook `agent` 启动后，工作区不出现 `.microcode/teams/`。
- 图路径和 loop 路径 spawn 队员后，主仓库文件都不被改，返回结果含队员名。
- TUI 和网页能完成 `TeamCreate`、队员 spawn 和 `SendMessage`；网页 `/api/tree` 仍列出主仓库 `server.py`。
- 临时 Git 仓库中，`--mock --once --yes "discover-team crew alice"` 能建团队、spawn `alice`，并在队员空闲后退出。过程出现 `TeamCreate` 和队员名，主仓库 `server.py` 保持原样。
- `README.md` 和 `docs/design.md` 已写明团队目录、工具、默认 Worktree、`discard`、`--once` 等待和 `MICROCODE_COORDINATOR_MODE`。

## 证据摘要

- `pytest tests/test_teams.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py tests/test_tui.py tests/test_web_commands.py tests/test_agents.py -q`：140 passed。
- 全量 `pytest -q`：852 passed。
- CLI `--mock --once --yes` 退出码 0，主仓库文件未改。
- 本任务不提交。工作区里规格 13 的未提交改动保持原样。

## 证据：任务 4.0 测试套件

**证明内容：** Coordinator 工具表、plan-only / `read` 拦截、Skill `fork` 与 Hook `agent` 不建团队、双引擎 spawn、TUI / 网页团队调用，以及普通 SubAgent 回归。

**为何重要：** 这是任务 4.0 列出的自动化证明。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_teams.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py tests/test_tui.py tests/test_web_commands.py tests/test_agents.py -q --tb=short
```

**结果摘要：** 140 个测试全部通过。测试使用临时目录、临时 Git 仓库、脚本模型和 `--mock`，没有调用真实模型。

```text
........................................................................ [ 51%]
....................................................................     [100%]
140 passed in 43.90s
```

## 证据：CLI `--once` 建团队并等待队员空闲

**证明内容：** 临时 Git 仓库里，mock CLI 能完成 `TeamCreate`、spawn 队员 `alice`，并在队员空闲后退出。主仓库目标文件保持原样。

**为何重要：** `--once` 不能在队员还在跑时提前退出，也不能把主仓库文件改掉。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd <temp-git-repo> --mock --once --yes "discover-team crew alice"
```

**结果摘要：** 退出码 0。stderr 出现 `TeamCreate` 和 spawn `alice`。stdout 为 `Team teammate alice started`。主仓库 `server.py` 仍是 `print('main')`。团队目录和 `team-crew+alice` Worktree 都在。

```text
exit 0
→ tool TeamCreate {'team_name': 'crew'}
← TeamCreate [ok]
→ tool Agent {'description': 'work in your worktree', 'prompt': 'work in your worktree', 'subagent_type': 'general', 'name': 'alice', 'team_name': 'crew'}
← Agent [ok]
{"agent_id": "f68b1a6dbb60", "name": "alice", "team_name": "crew", "backend_type": "in-process", "worktree_path": "...\\team-crew+alice", "worktree_name": "team-crew/alice"}
Team teammate alice started
main print('main')
teams True
worktree True
```

## 证据：README 和 design 说明

**证明内容：** 用户文档写明团队目录、三个团队工具、队员默认 Worktree、`discard`、`--once` 等待和 Coordinator 环境变量；设计说明写明队员改各自 Worktree，普通 `Agent` 路径不变。

**为何重要：** 这是任务 4.0 的文档证明。

**核对结果：**

- `README.md` 含 `.microcode/teams/<team>/`、`TeamCreate`、`TeamDelete`、`SendMessage`、`team-<team>+<name>`、`discard`、`--once` 和 `MICROCODE_COORDINATOR_MODE`。
- `docs/design.md` 含“团队队员改的是各自 Worktree；普通 `Agent` 路径不变。”

## 证据：全量回归

**证明内容：** 权限、取消、MCP 审批、压缩，以及规格 11 / 12 / 13 相关测试继续通过。

**为何重要：** 团队路径不能放宽旧边界。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=line
```

**结果摘要：** 852 个测试全部通过。

```text
852 passed in 281.51s (0:04:41)
```

## Reviewer Conclusion

任务 4.0 已经收口 Coordinator Mode、plan-only / `read`、`--once` 等待和三端接入。规格 14 的四个父任务都已完成，可以进入验证阶段。
