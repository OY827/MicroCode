# 任务 04 证明 - 代理谱系、只读结果查看和说明更新

## 任务摘要

本任务把当前工作区的普通子 Agent 和活动团队接进网页左栏，并把结果查看放进右栏：

- 左栏当前会话下显示普通子 Agent（名称、类型、状态）和活动团队及其队员；没有普通子 Agent 或活动团队时不渲染空节点。普通子 Agent 用 `subagent-node`，队员放在团队节点下用 `teammate-node`，两者可区分。
- 选中普通子 Agent 时中栏仍是主会话，右栏显示任务状态、摘要和结果，不新做完整内部对话回放；选区操作不调用取消或重开会话。
- 选中队员时中栏只读显示该队员 transcript（`.teammate-transcript.read-only`），Lead 输入框禁用并提示 `Read-only teammate view — return to Lead to send`，`Back to Lead` 返回主会话后再由 Lead 调用 `SendMessage`。
- 选中队员时右栏只读显示 Worktree 路径、分支、是否有未合并改动、Diff、变更状态和只读文件浏览器；网页没有保存 Worktree 文件的入口。
- 新增只读接口：`GET /api/sessions/{session_id}/agents`、`GET /api/sessions/{session_id}/agents/{task_id}`、`GET /api/sessions/{session_id}/teams/{agent_id}/transcript`、`GET /api/sessions/{session_id}/teams/{agent_id}/worktree/files`、`GET .../worktree/file`、`GET .../worktree/diff`。读取按各自根目录沙箱校验，路径逃逸返回 400，未知队员或任务返回 404，不回退到主仓库。
- 现有 `/api/file` 和 `/api/sessions/{session_id}/file` 的保存入口拒绝写入 `.microcode/worktrees/` 下的队员 Worktree；主仓库文件仍可保存。
- `/api/tree` 继续只列主仓库并跳过 `.microcode/`；选中队员不会切换文件树根。
- 进程重启后 `TeamManager` 不会把旧团队目录恢复为活动团队，`GET /agents` 的 `team` 为 `null`，左栏不画旧团队节点。
- `README.md` 和 `docs/design.md` 已改为左导航、中对话、右结果的三栏工作台说明，写明右栏看结果与文件、统一状态词、卡通外观、TUI 默认交互面、三端同类语义、graph 和 loop 路径语义不变，以及历史规格 01-14 验收记录不回写。

## 本任务证明了什么

- `microcode/agents/tasks.py`、`microcode/agents/executor.py`、`microcode/app/repl.py` 给任务记录补充 `session_id`，普通子 Agent 只出现在创建它的网页会话下；直接工具调用没有会话归属时仍按工作区可见。
- `microcode/teams/models.py`、`microcode/teams/manager.py`、`microcode/tools/team_tools.py`、`microcode/teams/spawn.py` 把会话归属写入活动团队配置，团队与队员归当前会话查看；新建管理器仍是空活动团队，不恢复历史目录。
- `microcode/server/lineage.py` 提供普通子 Agent 列表/详情、活动团队花名册、队员 transcript、Worktree 文件列表、只读文件内容、Diff 和改动状态读取，并把所有路径限制在对应根目录内。
- `microcode/server/app.py` 挂载上述只读入口，并把主仓库文件保存入口限定为不能写入 `.microcode/worktrees/`。
- `web/src/App.jsx`、`web/src/App.css` 实现左栏谱系树、右栏子 Agent 结果卡片、中栏只读队员 transcript、禁用的队员视图输入框、右栏只读 Worktree 面板及只读文件/Diff 展示，没有新增前端依赖。
- 普通子 Agent 的 `summary` 取结果或错误首行的短摘要，状态映射为 `Done` / `Failed` / `Stopped` / `Working`；队员按是否活动显示 `Working` / `Idle`。
- 规范证明要求中的空节点隐藏、三栏职责、只读边界、主仓库树不变、Web 保存失败和主仓库保存成功都有接口或源码断言。
- 未完成项：本任务未做浏览器鼠标 Demo；左栏选中、右栏结果/Worktree 只读展示、禁用输入框和窄屏布局由接口测试、源码断言、全量 pytest 与 `npm run build` 核对覆盖。

## 证据摘要

- 任务 4.0 证明命令：`pytest tests/test_ui_redesign.py tests/test_web_commands.py tests/test_web_tree.py tests/test_teams.py tests/test_agents.py tests/test_tui.py -q`：106 passed。
- 全量回归：`pytest -q`：879 passed。
- CLI 证明：临时 Git 仓库执行 `.\.venv\Scripts\microcode.exe --cwd <tmp> --once --mock --yes --no-tui "discover-team crew alice"`，退出码 0，生成 `config.json`（团队 `crew`，队员 `alice` 在独立 Worktree）并保持主仓库 `server.py` 不变。
- `web` 下 `npm run build` 成功，`web/package.json` 依赖仍只有 `react` 和 `react-dom`。
- 新增测试覆盖：空谱系返回空列表/null、普通子 Agent 按会话隔离且右栏可读摘要结果、团队与队员信息及 Worktree 脏状态、transcript 读取、Worktree 文件列表/只读文件/Diff、路径逃逸与未知队员失败关闭、主仓库树不切根、网页保存队员 Worktree 被拒绝且文件不变、主仓库保存仍成功、重置团队管理器后不恢复旧活动团队、CLI mock 团队调用。
- 历史规格 01-14 正文与验收记录未修改。
- 本任务不提交。

## 证据：任务 4.0 测试套件

**证明内容：** 代理谱系、只读团队/Worktree 查看、沙箱与保存边界、网页/CLI 团队语义、既有 TUI 和代理能力回归。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_ui_redesign.py tests/test_web_commands.py tests/test_web_tree.py tests/test_teams.py tests/test_agents.py tests/test_tui.py -q --tb=short
```

**结果摘要：** 106 个测试全部通过。测试使用临时目录、临时 Git 仓库、`--mock`、脚本模型和源码断言，不联网、不调用真实模型。

```text
........................................................................ [ 67%]
..................................                                       [100%]
106 passed in 53.34s
```

## 证据：全量回归

**证明内容：** 任务 4.0 改动没有破坏斜杠命令、plan-only、Session / Always / Edit、`read`、Hook、MCP、路径沙箱和其他既有能力。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

**结果摘要：** 全量 879 个测试全部通过。

```text
........................................................................ [  8%]
........................................................................ [ 16%]
........................................................................ [ 24%]
........................................................................ [ 32%]
........................................................................ [ 40%]
........................................................................ [ 49%]
........................................................................ [ 57%]
........................................................................ [ 65%]
........................................................................ [ 73%]
........................................................................ [ 81%]
........................................................................ [ 90%]
........................................................................ [ 98%]
...............                                                          [100%]
879 passed in 329.26s (0:05:29)
```

## 证据：CLI 团队证明

**证明内容：** 命令行 `--mock --once --yes "discover-team crew alice"` 仍能完成 `TeamCreate`、发现 `Agent`、spawn 队员和等待队员空闲，生成团队配置且不修改主仓库文件。

**命令：** 在临时 Git 仓库执行

```powershell
.\.venv\Scripts\microcode.exe --cwd <tmp> --once --mock --yes --no-tui "discover-team crew alice"
```

**结果摘要：** 退出码 0，过程输出包含 `TeamCreate [ok]`、`Agent [ok]`、`[stop] Done` 和 `Team teammate alice started`。生成的 `config.json` 包含 `crew` 团队和 `alice` 队员（`team-crew/alice` Worktree），主仓库 `server.py` 仍是 `print('main')`。

```text
→ tool TeamCreate {'team_name': 'crew'}
← TeamCreate [ok]
→ tool ToolSearch {'query': 'select:Agent'}
← ToolSearch [ok]
→ tool Agent {'description': 'work in your worktree', 'prompt': 'work in your worktree', 'subagent_type': 'general', 'name': 'alice', 'team_name': 'crew'}
← Agent [ok]
[stop] Done
Team teammate alice started
CLI_EXIT=0
```

同一组 `tests/test_ui_redesign.py` 用例使用 `--mock` 网页回合执行同一条 `discover-team crew alice`，`GET /api/sessions/{session_id}/agents` 返回同类 `crew` / `alice` 团队结果。

## 证据：关键测试用例

| 测试用例 | 证明点 |
| --- | --- |
| `tests/test_ui_redesign.py::test_agent_lineage_and_read_only_views_in_source` | 左栏谱系、子 Agent 与队员区分、空节点条件、右栏结果卡片、中栏只读 transcript、禁用输入框、只读 Worktree 面板与 Diff/文件样式；选区不触发取消或重开会话 |
| `tests/test_ui_redesign.py::test_web_subagents_are_listed_for_their_session_only` | 无子 Agent/团队时返回空列表和 `team: null`；启动普通子 Agent 后列表给出名称、类型、状态和摘要；详情可读结果；另一个会话看不到该任务 |
| `tests/test_ui_redesign.py::test_web_team_worktree_is_read_only_and_sandboxed` | 团队与队员出现在当前会话；Worktree 路径、分支和未合并改动可读；transcript、文件列表、只读文件与 Diff 可读；路径逃逸 400、未知队员 404；`/api/tree` 仍列主仓库；网页保存 Worktree 返回 400 且文件不变；主仓库保存成功；重置团队管理器后不恢复旧团队 |
| `tests/test_ui_redesign.py::test_cli_mock_team_call_keeps_same_semantics` | 命令行 `discover-team crew alice` 生成团队与队员配置，主仓库文件不变 |
| `tests/test_web_tree.py::test_tree_lists_one_level_and_skips_tool_dirs` | `/api/tree` 只列主仓库并跳过 `.microcode/` 等目录 |
| `tests/test_web_commands.py::test_web_team_create_spawn_and_send_message` | 网页 mock 团队创建、spawn 和 `SendMessage` 继续工作 |
| `tests/test_teams.py` | 团队生命周期、队员 Worktree、Coordinator Mode、进程重启不恢复旧团队等既有语义保持通过 |

## 证据：网页构建

**证明内容：** 左栏谱系树、右栏结果与只读 Worktree 面板样式可以构建出静态资源，前端依赖没有增加。

**命令：**

```powershell
cd web
npm run build
```

**结果摘要：** Vite 构建成功，生成 `dist/index.html`、CSS 和 JS 资源。`web/package.json` 的 `dependencies` 仍只有 `react` 和 `react-dom`。

```text
✓ 17 modules transformed.
dist/index.html                   0.45 kB │ gzip:  0.29 kB
dist/assets/index-BUMyTECQ.css   21.53 kB │ gzip:  4.36 kB
dist/assets/index-BgjlEosz.js   261.52 kB │ gzip: 79.22 kB
✓ built in 196ms
```
