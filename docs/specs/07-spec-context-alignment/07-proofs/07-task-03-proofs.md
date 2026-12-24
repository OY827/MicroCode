# 任务 03 证明 - `/compact`、紧急压缩、本地退路和 session 快照

## 任务摘要

本任务把 `/compact` 改成强制 Layer 2：跳过 Token 阈值和熔断。CLI、TUI、网页都走 `apply_local_command` 这一入口。脚本模型返回 `<summary>` 时，对话重建为摘要 user 加 keep tail，并覆盖写入 session JSON。mock 或脚本模型给不出 `<summary>` 时，走本地裁剪退路，命令仍给出结果说明。图路径和 loop 路径在模型报上下文超长时强制压缩，再用压缩后的 messages 重试本轮。Resume 继续读现有 session 快照，不写 JSONL `compact_boundary`。

## 本任务证明了什么

- `/compact` 在 Token 未到自动线时仍会尝试 Layer 2。
- 脚本模型返回 `<summary>` 后，messages 变成摘要加 keep tail，并写回 session 快照。
- 脚本模型给不出 `<summary>` 时，`/compact` 走本地裁剪，命令有结果说明，随后 `/status` 仍可执行。
- 模型错误表示上下文超长时，图路径和 loop 路径都会强制压缩并重试；重试使用压缩后的 messages。
- Resume 读到的是压缩后的 messages 快照，不再保留压缩前的旧前缀。
- 临时工作区里 `--mock` 执行 `/compact` 能打印结果说明，输出不含真实密钥。

## 证据摘要

- `pytest tests/test_context_alignment.py tests/test_session.py -q`：30 passed。
- 全量 `pytest -q`：660 passed。
- CLI `--mock --resume ... /compact` 退出码 0，输出含 `summary unavailable; used local trim`，session 快照里的工具结果已变成 `[compacted]` stub。

## 证据：强制压缩、退路、超长重试和 Resume

**证明内容：** `/compact`、mock 退路、图路径和 loop 路径的超长重试，以及 Resume 读取压缩后快照，都有自动化覆盖。

**为何重要：** 这是任务 3.0 的主证明。测试使用脚本模型，不联网。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_context_alignment.py tests/test_session.py -q
```

**结果摘要：** 30 个测试全部通过。

```text
..............................                                           [100%]
30 passed in 1.29s
```

覆盖的关键用例：

- `test_slash_compact_tries_layer2_below_auto_line`
- `test_slash_compact_summary_writes_session_snapshot`
- `test_slash_compact_falls_back_without_summary_tags`
- `test_graph_overflow_compacts_and_retries`
- `test_loop_overflow_compacts_and_retries`
- `test_resume_reads_compacted_messages_snapshot`

## 证据：CLI `--mock` `/compact`

**证明内容：** 临时工作区放入带超长工具结果的 session 后，`--mock` 执行 `/compact` 会打印压缩结果。mock 给不出 `<summary>`，因此走本地退路。

**为何重要：** 规格要求 CLI 能看到压缩结果说明。证明使用临时目录和 `--mock`，不读取 `.env` 密钥。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui --resume 20261224-130015 "/compact"
```

**结果摘要：** 退出码 0。输出说明本地退路已执行。session 快照中的工具结果变成 `[compacted]`，并写出 `1.txt`。输出不含 API 密钥。启动时出现了 Hugging Face 权重加载提示，这是现有 mock 启动路径，不是本次压缩逻辑写入的密钥。

```text
config: using mock model
approval: prompt for writes and commands
ask_user: disabled (--once)
session: resumed 20261224-130015
context: compacted 1 messages, saved 1 tool result(s) (51966 → 2418 chars). summary unavailable; used local trim
EXIT=0
```

压缩后快照摘录：

```text
[compacted] read_file (50026 chars): saved .microcode/tool-results/1.txt | HEADM
spill True
```

## 证据：全量回归

**证明内容：** 任务 3.0 落地后，仓库全量 pytest 仍然通过。

**为何重要：** `/compact` 现在会尝试调用当前模型。网页命令测试里禁止普通 slash 命令调模型，退路必须保证这些用例仍能完成。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 660 个测试全部通过。

```text
........................................................................ [ 10%]
........................................................................ [ 21%]
........................................................................ [ 32%]
........................................................................ [ 43%]
........................................................................ [ 54%]
........................................................................ [ 65%]
........................................................................ [ 76%]
........................................................................ [ 87%]
........................................................................ [ 98%]
............                                                             [100%]
660 passed in 127.25s (0:02:07)
```

## 审阅结论

任务 3.0 已经可演示：`/compact` 能强制摘要，失败时退回本地裁剪；上下文超长后能压缩并重试；Resume 读到压缩后的 session 快照。按用户要求，本次没有提交 git；无关改动没有动。状态栏 Token 展示和图路径每轮自动 Layer 2 留给任务 4.0。
