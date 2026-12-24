# 任务 02 证明 - 命令分类、`/help`、`/status`、`/compact`

## 任务摘要

本任务把现有命令和工具快捷方式全部留在注册中心，并按规格标注 `LOCAL`、`LOCAL_UI`、`PROMPT`。`/help` 无参数时列出可见命令；`/help <cmd>` 或别名时显示名称、别名、说明和用法。隐藏命令不进列表，但仍可用 `/help <hidden>` 查看。`/status` 保留现有字段，并增加当前可用工具数。`/compact` 继续按规格 07 强制 Layer 2，估算 token 低于 5000 时也不跳过。`/ls` 等快捷方式仍本地执行。`/skills` 无参数继续列表，并增加 `/skills info <name>` 和 `/skills reload`。`/review` 已注册为 `PROMPT`，本任务先放行到模型回合；审查提示词构造留给任务 3.0。

## 本任务证明了什么

- 注册表中每个现有命令都有三类之一的类型。`/read` 为 `LOCAL`，`/plan` 为 `LOCAL_UI`，`/review` 为 `PROMPT`。
- `/help` 列出可见命令。`/help h` 显示 `/help` 的名称、别名、说明和用法。
- `/status` 文本包含当前可用工具数。
- `/compact` 在估算 token 低于 5000 时仍执行规格 07 的强制压缩。
- `/ls` 仍直接调用 `list_files`，不进入模型回合。
- `/skills info pytest` 显示名称、说明和路径。`/skills reload` 重新扫描目录。
- CLI `--mock --once /help` 列出命令。`--mock --once "/help status"` 显示 `/status` 详情。`--mock --once /status` 含工具数。
- 全量 pytest 通过，既有回归未被这次改动打断。

## 证据摘要

- `pytest tests/test_commands.py tests/test_repl.py tests/test_status.py tests/test_shortcuts.py tests/test_compact.py tests/test_skills.py tests/test_web_commands.py tests/test_tui.py tests/test_context_alignment.py -q`：106 passed。
- 全量 `pytest -q`：675 passed。
- 临时目录 CLI：`/help` 列出可见命令；`/help status` 显示 `/status`、别名 `/s`、说明和用法；`/status` 打印 `tools: 24`。

## 证据：命令类型、帮助和状态

**证明内容：** 更新 `tests/test_commands.py`、`tests/test_repl.py`、`tests/test_status.py`，覆盖三类标注、`/help` 列表、`/help h` 详情、隐藏命令，以及 `/status` 工具数。

**为何重要：** 这是任务 2.0 的主证明。现有命令进入三类体系后，帮助和状态按规格补齐。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_commands.py tests/test_repl.py tests/test_status.py tests/test_shortcuts.py tests/test_compact.py tests/test_skills.py tests/test_web_commands.py tests/test_tui.py tests/test_context_alignment.py -q
```

**结果摘要：** 106 个测试全部通过。

```text
........................................................................ [ 67%]
..................................                                       [100%]
106 passed in 7.28s
```

## 证据：`/compact`、`/ls` 和 `/skills`

**证明内容：** `/compact` 在估算 token 低于 5000 时仍走强制压缩。`/ls` 仍不调用模型。`/skills info` 和 `/skills reload` 可用。

**为何重要：** 规格明确不把 `/compact` 改成低于 5000 token 就跳过；快捷方式继续本地执行；Skill 列表命令先补查看和重扫。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_compact.py tests/test_shortcuts.py tests/test_skills.py -q
```

**结果摘要：** 上述文件已包含在 106 passed 的相关回归中。`test_slash_compact_still_runs_below_5000_tokens` 断言估算 token 低于 5000 且 `/compact` 仍处理。`test_repl_ls_does_not_call_the_model` 断言模型调用次数为 0。`test_skills_info_and_reload` 断言名称、说明、路径和重扫结果。

## 证据：全量回归

**证明内容：** 全量 pytest 确认权限、取消、超时、plan-only、MCP、压缩和网页命令回归仍通过。

**为何重要：** 任务 2.0 改了 `/help`、`/status`、`/skills` 和 `PROMPT` 放行路径，必须确认旧路径没有被打断。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 675 个测试全部通过。

```text
675 passed in 148.10s (0:02:28)
```

## 证据：CLI `/help`、`/help status`、`/status`

**证明内容：** 在临时工作区用 `--mock --once` 执行 `/help`、`/help status` 和 `/status`。

**为何重要：** 规格要求帮助能列出命令并查看单命令详情，状态能看到当前可用工具数。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui /help
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/help status"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui /status
```

**结果摘要：** `/help` 列出可见命令，含 `/help (/h, /?)` 和 `/review`。`/help status` 显示名称、别名、说明和用法。`/status` 打印 `tools: 24`。证明使用临时目录和 `--mock`，没有读取 `.env` 密钥。

```text
Local commands:
  /help (/h, /?)  Show local commands
  /status (/s)  Snapshot of this chat
  /review  Review the current git diff
  ...
Type /help <command> for details.

/status
aliases: /s
description: Snapshot of this chat
usage: /status

tools: 24
```

## 未纳入本任务的部分

- `/review` 的审查提示词构造、`/clear`、会话子命令、`/plan` 任务文本和 `/do` 留给任务 3.0。本任务只把 `/review` 标为 `PROMPT`，并让它进入模型回合。
- `/skills reload` 目前只重新扫描目录。Skill 命令注册和重建留给任务 4.0。
- 文件命令、Skill 的 `PROMPT` 命令和 README 说明留给任务 4.0。
- mock 模型仍把原文 `/review` 转成 `code_review`。这条特殊路径按任务 3.5 再改。

任务 2.0 已经可演示：现有命令有类型，`/help` 能看列表和详情，`/status` 含工具数，`/compact` 仍强制压缩。按 Task Mode，本次停在这里。下一步等继续实现任务 3.0。
