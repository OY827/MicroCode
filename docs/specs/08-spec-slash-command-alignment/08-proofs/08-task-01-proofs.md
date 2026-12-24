# 任务 01 证明 - 注册中心、解析、别名和补全

## 任务摘要

本任务新增 `microcode/commands/`，提供命令类型、注册中心、解析、补全和未知命令处理。CLI、TUI、网页改为通过注册中心识别命令。单独输入 `/` 列出可见命令。未知 `/xxx` 提示 `/help`，不再交给模型。别名 `/h`、`/?`、`/s`、`/c`、`/p` 已注册，`/quit` 成为 `/exit` 的别名。补全同时匹配主名称和别名，最多 8 条。

`/help <cmd>` 的单命令详情、`/status` 工具数、会话子命令、文件命令和 Skill 命令留给后续父任务。工具快捷方式仍走原来的本地执行路径。`/help` 无参数时仍打印现有帮助全文。

## 本任务证明了什么

- 解析 `/Help Foo Bar` 得到命令名 `help`、参数 `Foo Bar`。只输入 `/` 时判定为命令且没有命令名。
- 命令名与已有别名冲突时注册失败。`/h`、`/?` 能找到 `/help`，`/quit` 能找到 `/exit`。
- 未知 `/no-such-cmd` 在本地命令入口提示 `/help`，不调用模型。网页未知命令返回 400，错误文本含 `/help`。
- 补全 `/h` 命中 `/help`，结果不超过 8 条，同一命令不重复。
- `/api/commands` 返回别名。网页补全最多 8 条，选择后填入主命令。
- CLI `--mock --once /` 列出可见命令。`--mock --once /no-such-cmd` 提示 `/help`。
- 全量 pytest 通过，既有回归未被这次改动打断。

## 证据摘要

- `pytest tests/test_commands.py tests/test_tui.py tests/test_web_commands.py tests/test_repl.py tests/test_shortcuts.py -q`：56 passed。
- 全量 `pytest -q`：668 passed。
- 临时目录 CLI：`/` 列出可见命令；`/no-such-cmd` 输出 `Unknown command. Type /help.`；`/h` 进入 `/help`。

## 证据：解析、别名、冲突和补全

**证明内容：** 新建 `tests/test_commands.py`，覆盖解析、注册冲突、别名查找、补全去重和 8 条上限，以及 `/`、`/h`、未知命令不调用模型。

**为何重要：** 这是任务 1.0 的主证明。命令识别不再依赖 `repl.py` 里的逐条字符串分支。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_commands.py tests/test_tui.py tests/test_web_commands.py tests/test_repl.py tests/test_shortcuts.py -q
```

**结果摘要：** 56 个测试全部通过。

```text
........................................................                 [100%]
56 passed in 6.48s
```

## 证据：全量回归

**证明内容：** 全量 pytest 确认权限、取消、超时、plan-only、MCP、压缩和网页命令回归仍通过。

**为何重要：** 任务 1.0 改了 CLI、TUI、网页的命令识别入口，必须确认旧路径没有被打断。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 668 个测试全部通过。

```text
668 passed in 144.37s (0:02:24)
```

## 证据：CLI 列出命令和未知命令

**证明内容：** 在临时工作区用 `--mock --once` 执行 `/` 和 `/no-such-cmd`。

**为何重要：** 规格要求单独 `/` 列出命令，未知命令提示 `/help`，且不调用模型。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once "/"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once "/no-such-cmd"
```

**结果摘要：** `/` 列出可见命令，含 `/help (/h, /?)`。未知命令输出 `Unknown command. Type /help.`。证明使用临时目录和 `--mock`，没有读取 `.env` 密钥。

```text
Local commands:
  /help (/h, /?)  Show local commands
  /status (/s)  Snapshot of this chat
  ...
Type /help for usage.
Unknown command. Type /help.
```

## 未纳入本任务的部分

- `/help <cmd>` 显示单个命令详情，留给任务 2.0。
- `/status` 工具数、`/clear`、会话子命令、`/review`、文件命令和 Skill 命令，留给后续父任务。
- 缺必填参数时，工具快捷方式仍由现有 `parse_tool_shortcut()` 返回用法。

任务 1.0 已经可演示：命令进入注册中心，别名可用，单独 `/` 能列出命令，未知斜杠命令提示 `/help`。按 Task Mode，本次停在这里。下一步等继续实现任务 2.0。
