# 任务 04 证明 - 其余事件、`agent` 动作和三端接入

## 任务摘要

本任务把 `turn_start`、`turn_end`、`pre_send`、`post_receive`、`compact`、`error`、`command_execute`、`session_end` 和 `shutdown` 接到现有入口。本地 `/hooks` 触发 `command_execute`，不触发 `turn_start`。`/compact` 实际改写消息后触发 `compact`。`agent` 动作复用已有嵌套子 Agent，不能再调用 `task` 或 `explore`，plan-only 下只给只读工具，步数上限 15。CLI、TUI、网页共用同一套加载和触发。`README.md` 说明三份 Hook 文件、`/hooks` 和拒绝能力。`docs/design.md` 补上 Hook 只能追加拒绝，不能代替审批。

## 本任务证明了什么

- 模型回合会触发 `turn_start`、`pre_send`、`post_receive`、`turn_end`。本地 `/hooks` 触发 `command_execute`。
- `/compact` 实际改写消息后触发 `compact`。
- `agent` 动作启动的子 Agent 不能调用 `task`。plan-only 下该子 Agent 不能写文件。`AGENT_MAX_STEPS` 为 15。
- 网页执行 `/hooks` 能列出与 CLI 相同的规则 `id`。网页会话的 `session_start` 提示能进入随后模型调用的 system prompt，且不写入会话消息。
- 打开 tape 后，一次被 Hook 拒绝的工具调用会在 `.microcode/turns.jsonl` 留下带该 hook `id` 的记录；同一原因也出现在工具结果中。
- 权限、取消、超时、plan-only、MCP 审批和规格 07 压缩的现有测试继续通过。
- CLI `--mock --once` 在带 `session_start` prompt Hook 的临时工作区启动后，发给模型的 system prompt 含 `<hook-notification>`。

## 证据摘要

- `pytest tests/test_hooks.py tests/test_web_commands.py -q`：38 passed。
- 相关回归合计：217 passed。
- 全量 `pytest -q`：749 passed。
- CLI `--mock --once`：捕获到的 system prompt 含 `<hook-notification>` 和 `read README first`。

## 证据：生命周期事件、`agent` 限制和网页接入

**证明内容：** `tests/test_hooks.py` 覆盖回合事件、`/hooks` 的 `command_execute`、`/compact`、`agent` 不能套娃、plan-only 只读和 tape 拒绝记录。`tests/test_web_commands.py` 覆盖网页 `/hooks` 列表和 `session_start` 注入。

**为何重要：** 三端和双引擎必须接到同一套 Hook。子 Agent 不能绕过项目规则，也不能再开嵌套 `task` / `explore`。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_hooks.py tests/test_web_commands.py -q
```

**结果摘要：** 38 个测试全部通过。

```text
......................................                                   [100%]
38 passed in 7.84s
```

## 证据：CLI `--mock --once` 注入 `session_start` 提示

**证明内容：** 临时工作区写入 `session_start` prompt Hook，拦截 mock 模型收到的 messages，再以 `--mock --once --yes --no-tui` 启动。

**为何重要：** 规格要求启动后发给模型的 system prompt 含 `<hook-notification>`。

**命令：**

```powershell
.\.venv\Scripts\python.exe -c "..."
```

实际证明在临时目录执行 `main(['--cwd', <temp>, '--mock', '--once', '--yes', '--no-tui', 'list the workspace'])`，并捕获 `MockModelAdapter.next` 的 messages。

**结果摘要：** 退出码 0。system prompt 含 `<hook-notification>` 和 `read README first`。stderr 可见 `hook boot session_start [ok] read README first`。

## 证据：全量回归

**证明内容：** 全量 pytest 确认 Hook 接入没有打断现有权限、取消、超时、plan-only、MCP 审批和压缩回归。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 749 passed。
