# 任务 04 证明 - `fork`、plan-only 限制和三端 / 双引擎接入

## 任务摘要

本任务让 `mode: fork` 的 `/<name>` 先写入用户原文，再在独立对话中执行。执行前按同一套规则替换 `$ARGUMENTS`，把替换后的 SOP 作为子对话用户消息。`context` 为 `none` 时不带主对话；`recent` 带最近 5 条有正文且不是工具结果的消息；`full` 把各条消息截到 200 字符后拼成摘要。子 Agent 使用主会话工具，排除 `task` 和 `explore`，使用当前主循环模型，步数上限 20。plan-only 下改为只读工具。子 Agent 最终文本作为主对话 assistant 消息，中间工具过程不写入主对话。记录激活后，压缩恢复能带回该 Skill。CLI、TUI、网页共用 `run_user_turn` / `arun_user_turn` 分发；图路径和 loop 路径都支持 `inline` 和 `fork`。

## 本任务证明了什么

- `mode: fork` 且 `context: none` 时，子对话看不到主对话旧消息；主对话最终出现用户原文和子 Agent 的助手回复。
- `context: recent` 只带最近有效消息。`context: full` 带入的是截断后的摘要，而不是完整原文。
- `fork` 不能调用 `task` 或 `explore`。plan-only 下 `fork` 不能写文件或跑命令。
- 图路径和 loop 路径对同一个 `inline` Skill 都会写入配对的工具结果；两条路径上的 `fork` 都会留下用户原文和助手回复。
- 网页执行同一条 `inline` 或 `fork` Skill 命令时，会话消息与 CLI 同类。
- 通过 `/<name>` 激活的 `fork` Skill 会出现在压缩恢复块中。
- CLI `--mock --once` 执行 `/audit` 后能看到助手回复，主对话只有一轮助手消息，没有再向主模型要一轮普通回答。证明使用临时目录和 `--mock`，没有读取真实密钥。
- 权限、取消、超时、plan-only、MCP 审批和规格 07 压缩回归仍通过。网页仍是左栏文件树、中间编辑区、右栏对话的三栏布局。

## 证据摘要

- `pytest tests/test_command_skills.py tests/test_web_commands.py -q`：30 passed。
- 相关回归 `pytest tests/test_permission_alignment.py tests/test_permissions.py tests/test_permission_rules.py tests/test_turn_cancel.py tests/test_external_cancel.py tests/test_tool_timeout.py tests/test_plan_only.py tests/test_mcp.py tests/test_mcp_alignment.py tests/test_context_alignment.py tests/test_compact.py -q`：158 passed。
- 全量 `pytest -q`：721 passed。
- CLI `--mock --once --no-tui "/audit"`：退出码 0，会话为用户原文 `/audit` 和一条助手回复。

## 证据：`fork` 上下文、工具限制和双引擎

**证明内容：** 扩展 `tests/test_command_skills.py`，覆盖 `context: none` / `recent` / `full`、禁止 `task` / `explore`、图路径与 loop 路径的 `inline` 配对和 `fork` 回写，以及 `fork` 激活后的压缩恢复。

**为何重要：** 这是任务 4.0 的主证明。`fork` 必须隔离主对话，只把最终文本交回，并且两条执行引擎行为一致。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_skills.py tests/test_web_commands.py -q
```

**结果摘要：** 30 个测试全部通过。

```text
..............................                                           [100%]
30 passed in 6.43s
```

## 证据：网页同类结果和 plan-only 只读

**证明内容：** `tests/test_web_commands.py` 用 `--mock` 网页客户端执行 `/pytest focus on cli` 和 `/audit`。`inline` 会话依次出现用户原文、`load_skill` 调用和配对工具结果；`fork` 会话出现用户原文和助手回复，没有把 `load_skill` 写入主对话。`tests/test_plan_only.py` 在 plan-only 下执行 `fork`，`write_file` 和 `run_command` 不能改工作区。

**为何重要：** 规格要求网页与 CLI 同类，且 plan-only 下 `fork` 保持只读。

**结果摘要：** 上述 30 个测试包含网页用例；plan-only 回归包含在 158 个相关测试中。

## 证据：CLI `--mock --once`

**证明内容：** 在临时工作区放入带 frontmatter 的 `fork` Skill 后，用 `--mock --once --no-tui` 执行 `/audit`。

**为何重要：** 规格要求 CLI 可演示：能看到助手回复，且不会再为这次命令向主模型要一轮普通回答。

**命令：**

```powershell
$env:MICROCODE_HOME = "<temp>/user-home"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/audit"
```

**结果摘要：** 退出码 0。子对话里 mock 模型调用了 `list_files`，主对话只写入用户原文和一条助手回复。会话没有 `load_skill` 调用，也没有第二条助手消息。证明使用临时目录和 `--mock`，没有读取 `.env` 密钥。

```text
Workspace contents:

dir  user-home
```

会话角色：

```text
user        /audit
assistant   Workspace contents:

            dir  user-home
```

子对话工具过程只出现在 CLI 标准错误，没有写入主会话：

```text
→ tool list_files {}
← list_files [ok]
dir  user-home
```

## 证据：权限、取消、超时、MCP 和压缩回归

**证明内容：** 运行权限、取消、超时、plan-only、MCP 和压缩相关测试。

**为何重要：** 规格要求技能系统改造不放宽或收紧这些现有语义。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_alignment.py tests/test_permissions.py tests/test_permission_rules.py tests/test_turn_cancel.py tests/test_external_cancel.py tests/test_tool_timeout.py tests/test_plan_only.py tests/test_mcp.py tests/test_mcp_alignment.py tests/test_context_alignment.py tests/test_compact.py -q
```

**结果摘要：** 158 个测试全部通过。

```text
........................................................................ [ 45%]
........................................................................ [ 91%]
..............                                                           [100%]
158 passed in 30.46s
```

## 证据：全量回归和网页三栏布局

**证明内容：** 全量 pytest 确认 `fork` 接入没有打断现有回归。网页源码仍使用 `tree-pane`、`editor-pane`、`chat-pane` 三栏，本任务没有改 `web/`。

**为何重要：** CLI、TUI、网页都会走到共用分发；网页布局必须保持三栏。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 721 个测试全部通过。

```text
721 passed in 161.01s (0:02:41)
```

## 未纳入本任务的部分

- 未提交 git。无关未跟踪文件保持不动。
- 未重启网页服务。网页三栏布局以现有 `web/src/App.jsx` 和 `web/src/App.css` 为准，本任务未改前端。

任务 4.0 已经可演示：执行 `fork` Skill 会留下用户原文，并只把子 Agent 的最终文本写回主对话。规格 09 的父任务到此完成。按 Task Mode，本次停在这里。
