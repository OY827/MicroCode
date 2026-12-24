# 任务 03 证明 - 四层规则、三种模式、plan-only、MCP 和三个运行面回归

## 任务摘要

本任务确认规格 05 只补了白名单、黑名单和禁写，没有推翻规格 04 的四层规则、`ask` / `yes` / `read`、三种放行，也没有改规格 02 的 plan-only。MCP 仍走同一套审批，白名单不会自动放行 MCP。`read` 拦截、禁写失败或 deny 之后，默认图路径仍把失败结果交回模型并继续本轮。CLI 上同一条白名单命令在 `read` 下失败，在 `ask` 下不再询问。

## 本任务证明了什么

- 规格 04 的本地优先、同层 deny、无效 YAML 失败关闭、`Bash(...)` 拒绝、始终允许写完整主体，以及 MCP deny 阻止替身调用，继续通过。
- plan-only 打开后 `write_file` 仍被拦截，批准计划也不会在 plan-only 期间真正写入。
- MCP 参数即使是 `git status` 或 `pwd`，`ask` 下仍询问；`read` 下不询问且替身不被调用。
- `/mode` 仍只接受 `ask`、`yes`、`read`。`/mode plan` 返回用法说明。
- `read` 拦截白名单、禁写失败、白名单 deny 之后，脚本模型都能继续回复。
- 默认图路径、CLI、TUI、网页都把 `on_approve` 交给同一套 `ToolContext.approve()`。`loop.py` 和网页 MCP 连接边界未改。网页仍是 `tree-pane`、`editor-pane`、`chat-pane` 三栏，且不自动连接 MCP。
- 全量 pytest 通过。网页命令审批用例改为非白名单命令 `python -c "print('approve-ok')"`，因为 `python --version` 现在会直接执行。

## 证据摘要

- 规格 04 / MCP / plan-only / git 回归 59 个测试通过。
- `continue_turn or modes` 4 个测试通过。
- CLI：`read` 下 `git status` 失败且无审批提示；`ask` 下同一条命令成功且无审批提示。
- 全量 pytest 605 个测试通过。

## 证据：规格 04、MCP、plan-only 和 git 回归

**证明内容：** 四层规则、三种模式、MCP deny、plan-only 拦截写入、`git` 工具动作保持不变。

**为何重要：** 任务 3.0 要证明这次对齐没有推翻已经验收的权限和计划行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_mcp.py tests/test_plan_only.py tests/test_git.py -q
```

**结果摘要：** 59 个测试全部通过。

```text
...........................................................              [100%]
59 passed in 6.94s
```

## 证据：拦截后本轮继续，模式名不变

**证明内容：** `read` 拦截白名单、禁写失败、白名单 deny 之后本轮继续；`/mode` 仍只接受三种现有模式。

**为何重要：** 失败必须回到模型，不能把会话卡死；也不能借这次改动引入新模式名。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_alignment.py -q -k "continue_turn or modes"
```

**结果摘要：** 4 个测试通过。

```text
....                                                                     [100%]
4 passed, 22 deselected in 1.04s
```

## 证据：CLI 上 read 与 ask 对同一条白名单命令的差别

**证明内容：** `/mode read` 后 `git status` 失败；新会话 `/mode ask` 后同一条命令不再询问并成功执行。`/mode plan` 不被接受。

**为何重要：** 这是任务 3.0 的 CLI 证明，确认只读模式不会被白名单打开，询问模式也不会再为白名单命令弹审批。

**命令：**

```powershell
$tmp = Join-Path $env:TEMP "microcode-spec05-modes2-de29bb54"
$env:MICROCODE_HOME = Join-Path $tmp "user-home"
git -C $tmp init
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui "/mode read"
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui --resume 20261224-035441 "/cmd git status"
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui "/mode ask"
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui --resume 20261224-035607 "/cmd git status"
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui --resume 20261224-035607 "/mode plan"
```

**结果摘要：** `read` 会话返回 `Read-only mode: command: git status blocked this session.`，没有 `Approve?`。`ask` 会话出现 `run_command [ok]` 和 `git status` 输出，也没有 `Approve?`。`/mode plan` 返回 `Usage: /mode  |  /mode ask  |  /mode yes  |  /mode read`。两次命令使用不同会话，避免 mock 模型在已有 tool_result 后直接复述旧结果。

```text
=== READ CMD ===
session: resumed 20261224-035441
permission mode: read
→ tool run_command {'command': 'git status'}
← run_command [error]
Read-only mode: command: git status blocked this session.
Tool result:

Read-only mode: command: git status blocked this session.
=== ASK CMD ===
session: resumed 20261224-035607
→ tool run_command {'command': 'git status'}
← run_command [ok]
exit_code: 0
Tool result:

exit_code: 0

stdout:
On branch master
=== MODE PLAN ===
Usage: /mode  |  /mode ask  |  /mode yes  |  /mode read
READ_APPROVAL_PROMPT=no
READ_BLOCKED=yes
ASK_APPROVAL_PROMPT=no
ASK_COMMAND_OK=yes
MODE_PLAN_REJECTED=yes
```

## 证据：三个运行面共用 approve，循环和网页边界未改

**证明内容：** CLI、TUI、网页都把审批回调传入默认图路径；工具执行时调用 `ToolContext.approve()`。`microcode/agent/loop.py` 和 `microcode/server/app.py` 相对仓库 HEAD 没有 diff。网页仍列出 MCP 为未连接，三栏布局仍在。

**为何重要：** 白名单、黑名单、禁写必须在三个运行面生效，同时不能改旧 loop 或让网页自动拉起 MCP。

**核对结果：**

- `microcode/app/main.py`、`microcode/tui/app.py`、`microcode/server/turns.py` 都传入 `on_approve`。
- `microcode/agent/graph.py` 把 `on_approve` 放进 `ToolContext`。
- `run_command`、写类工具和 MCP 包装都调用 `approve()`。
- `git diff -- microcode/agent/loop.py microcode/server/app.py` 为空。
- `web/src/App.jsx` 仍包含 `tree-pane`、`editor-pane`、`chat-pane`。工作区里该文件相对 HEAD 的 Session 按钮来自规格 04，规格 05 没有再改布局。
- `microcode/server/app.py` 的 `_mcp_status()` 只列出配置，注释写明 web does not auto-connect。

## 证据：全量回归

**证明内容：** 仓库约定的全量 pytest 通过。

**为何重要：** 任务 3.7 要求确认白名单、禁写和回归改动没有带偏其他测试。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 605 个测试全部通过。第一次全量运行时，`tests/test_web_decisions.py` 仍用白名单命令 `python --version` 等待网页审批，因此失败；改为非白名单命令后复跑通过。

```text
........................................................................ [ 11%]
........................................................................ [ 23%]
........................................................................ [ 35%]
........................................................................ [ 47%]
........................................................................ [ 59%]
........................................................................ [ 71%]
........................................................................ [ 83%]
........................................................................ [ 95%]
.............................                                            [100%]
605 passed in 110.27s (0:01:50)
```

## 审阅结论

任务 3.0 的回归表明：规格 04 规则和模式、规格 02 plan-only、MCP 审批和三个运行面都还在。白名单只减少 `ask` 下只读命令的询问，`read` 仍拦截同一条命令。规格 05 的实现任务已经全部完成，可以进入验证。
