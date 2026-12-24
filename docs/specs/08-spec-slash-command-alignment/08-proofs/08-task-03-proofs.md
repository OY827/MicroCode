# 任务 03 证明 - `/clear`、会话子命令、`/plan`、`/do`、`/review`

## 任务摘要

本任务补上会话切换、Plan 任务下达和代码审查入口。`/clear` 与 `/session new` 先保存当前会话，再创建新会话并切过去，旧会话文件保留。`/session list`、`/session resume`、`/session delete` 可用；`resume` 无参数列出最近 10 个候选，之后可用序号或会话 id 恢复。`/session delete` 无参数只显示用法。删除当前会话后自动新建并切换。删除和恢复都拒绝路径穿越。`/plan` 无参数继续显示状态；`/plan <任务文本>` 先打开 plan-only，再把任务文本发给模型。`/do` 关闭 plan-only。`/review` 构造含逻辑、安全、性能、风格的提示词，写入会话后发给模型。mock 模型不再把原文 `/review` 直接转成 `code_review`。

## 本任务证明了什么

- `/clear` 后当前会话 id 变化，旧会话文件仍在，新会话没有用户消息。
- `/session resume` 无参数列出候选；再按序号恢复后，当前消息等于目标会话消息。
- `/session delete` 无参数不删除。删除当前会话后进入新会话。
- `/plan` 无参数只显示状态。`/plan 分析目录` 打开 plan-only，并把「分析目录」发给模型。`/do` 关闭 plan-only。
- `/review 注意并发` 写入会话的 user 消息包含预设审查要点和「注意并发」，并调用模型。
- 网页 `/clear` 的 done 事件返回新的 `session_id`，旧会话仍可读取。
- CLI `--mock --once` 下 `/clear`、`/session list`、`/plan`、`/do` 能看到对应结果。
- 全量 pytest 通过，既有回归未被这次改动打断。

## 证据摘要

- `pytest tests/test_session.py tests/test_plan_only.py tests/test_repl.py tests/test_review_and_fixture.py tests/test_web_commands.py tests/test_code_review.py tests/test_commands.py tests/test_tui.py -q`：83 passed。
- 全量 `pytest -q`：681 passed。
- 临时目录 CLI：`/clear` 打印新会话 id 和 previous；`/session list` 列出带序号的最近会话；`/plan` 显示 `plan-only: off`；`/do` 显示 `plan-only: off`。

## 证据：会话切换、Plan 和 `/review`

**证明内容：** 更新 `tests/test_session.py`、`tests/test_plan_only.py`、`tests/test_repl.py`、`tests/test_review_and_fixture.py` 和 `tests/test_web_commands.py`，覆盖任务 3.0 的证明。

**为何重要：** 这是任务 3.0 的主证明。会话命令、Plan 任务文本和 `/review` 提示词都要能在本地测试里核对。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_session.py tests/test_plan_only.py tests/test_repl.py tests/test_review_and_fixture.py tests/test_web_commands.py tests/test_code_review.py tests/test_commands.py tests/test_tui.py -q
```

**结果摘要：** 83 个测试全部通过。

```text
........................................................................ [ 86%]
...........                                                              [100%]
83 passed in 7.07s
```

## 证据：全量回归

**证明内容：** 全量 pytest 确认权限、取消、超时、plan-only、MCP、压缩和网页命令回归仍通过。

**为何重要：** 任务 3.0 改了会话切换、`/plan` 分发、mock `/review` 路径和网页 done 事件，必须确认旧路径没有被打断。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 681 个测试全部通过。

```text
681 passed in 153.78s (0:02:33)
```

## 证据：CLI `/clear`、`/session list`、`/plan`、`/do`

**证明内容：** 在临时工作区用 `--mock --once` 执行 `/clear`、`/session list`、`/plan` 和 `/do`。

**为何重要：** 规格要求这四条命令在 CLI 可演示。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui /clear
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/session list"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui /plan
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui /do
```

**结果摘要：** `/clear` 保存旧会话并切到新 id。`/session list` 列出带序号的最近会话。`/plan` 显示当前 plan-only 状态。`/do` 关闭 plan-only。证明使用临时目录和 `--mock`，没有读取 `.env` 密钥。

```text
session: 20261224-152458-2
previous: 20261224-152458

1. 20261224-152529  turns=0  messages=1  2026-12-24T15:25:29Z
2. 20261224-152458-2  turns=0  messages=1  2026-12-24T15:24:58Z
3. 20261224-152458  turns=0  messages=1  2026-12-24T15:24:58Z

plan-only: off
decision: none

plan-only: off
```

## 未纳入本任务的部分

- 文件命令、Skill 的 `PROMPT` 命令、`/skills reload` 重建 Skill 命令留给任务 4.0。
- README 中的 `/help <cmd>`、文件命令目录和 Skill 命令说明留给任务 4.0。
- 网页三栏布局未改。网页 `/clear` 后会按 done 事件里的新 `session_id` 打开目标会话。

任务 3.0 已经可演示：可以 `/clear`、列出并恢复会话，`/plan <任务>` 会打开 plan-only 再发给模型，`/do` 能退出计划，`/review` 会把审查提示词写入会话。按 Task Mode，本次停在这里。下一步等继续实现任务 4.0。
