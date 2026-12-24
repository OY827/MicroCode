# 任务 02 证明 - Layer 2 Token 自动线、摘要重建和恢复块

## 任务摘要

本任务在 Layer 1 之后加上 Layer 2。默认上下文窗口是 200_000，自动线 167_000，手动线 177_000。`MICROCODE_MAX_TOKENS` 仍只表示单次生成上限。有最近一次真实 `input_tokens` 时，估算用锚点加增量；否则用字符数除以 4。达到自动线且待摘要前缀不少于 2000 tokens 时，用当前模型生成 9 段摘要，对话重建为一条 user 消息加 keep tail。摘要请求不传 tools。找不到 `<summary>` 时使用整段输出。连续失败 3 次后熔断，并提示使用 `/compact`。发给模型前会合并连续纯文本 user，不合并 tool result。

图路径和 loop 路径目前仍通过兼容入口做 Layer 1；把模型传进压缩模块、让每轮自动跑 Layer 2，留给任务 4.2。本任务的证明直接调用 `compact_context(..., model=脚本模型)`。

## 本任务证明了什么

- 默认窗口下，估算 Token 低于 167_000 时不调用摘要模型。
- 有 `input_tokens` 时使用锚点加增量；无锚点时使用字符数除以 4；Layer 2 成功后清零锚点。
- 达到自动线且脚本模型返回 `<summary>` 时，对话变成摘要 user 加 keep tail，keep tail 中的工具调用和工具结果成对。
- 摘要请求走 `next_without_tools`，提示含 9 段标题和禁止调用工具。
- 找不到 `<summary>` 时使用整段输出。前缀过短时跳过摘要，不记为失败。
- 恢复块含中文标题，以及最近文件、已激活技能和可用工具。
- 连续纯文本 user 被合并；tool result 不被合并。
- 连续 3 次摘要失败后，再次达到自动线时不再调用摘要模型，并提示 `/compact`。
- 记忆、`/init`、技能目录和未发现 MCP 工具名仍写入 system prompt。

## 证据摘要

- 默认窗口计算结果：`window 200000`，`auto 167000`，`manual 177000`。
- `pytest tests/test_context_alignment.py tests/test_lc_messages.py -q`：29 passed。
- 全量 `pytest -q`：654 passed。

## 证据：默认窗口和触发线

**证明内容：** 未设置 `MICROCODE_CONTEXT_WINDOW` 时，窗口是 200_000，自动线 167_000，手动线 177_000。

**为何重要：** Layer 2 自动路径只使用自动线。手动线留给后续 `/compact` 和紧急压缩。

**命令：**

```powershell
.\.venv\Scripts\python.exe -c "from microcode.model.config import auto_compact_threshold, manual_compact_threshold, context_window; print('window', context_window()); print('auto', auto_compact_threshold()); print('manual', manual_compact_threshold())"
```

**结果摘要：** 三个数字与规格一致。命令没有读取 `.env` 里的密钥。

```text
window 200000
auto 167000
manual 177000
```

## 证据：Layer 2 对齐测试

**证明内容：** 自动线、锚点、摘要重建、空工具列表、9 段标题、标签回退、超长重试、短前缀跳过、恢复块、user 合并和熔断都有自动化覆盖。

**为何重要：** 这是任务 2.0 的主证明。测试使用脚本模型，不联网。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_context_alignment.py tests/test_lc_messages.py -q
```

**结果摘要：** 29 个测试全部通过。

```text
.............................                                            [100%]
29 passed in 0.90s
```

覆盖的关键用例：

- `test_below_auto_line_does_not_call_summary_model`
- `test_token_estimate_uses_anchor_increment_or_chars`
- `test_layer2_rebuilds_summary_and_keeps_tool_pairs`
- `test_missing_summary_tag_uses_whole_output`
- `test_short_prefix_skips_summary_without_failure`
- `test_successful_layer2_clears_token_anchor`
- `test_summary_overflow_drops_oldest_groups_and_retries`
- `test_circuit_breaker_stops_after_three_failures`
- `test_consecutive_plain_user_messages_are_merged`
- `test_tool_result_is_not_merged_into_user_text`
- `test_prompt_still_injects_memory_init_skills_and_mcp`

短前缀用例使用了较小窗口。默认 200_000 窗口下，keep tail 最多约 40_000 tokens，总长若已超过 167_000，前缀不可能短于 2000 tokens。

## 证据：全量回归

**证明内容：** Layer 2 落地后，仓库全量 pytest 仍然通过。

**为何重要：** 连续 user 合并改在 `to_langchain_messages`，需要确认既有工具回环和会话测试没有被打断。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 654 个测试全部通过。

```text
........................................................................ [ 11%]
........................................................................ [ 22%]
........................................................................ [ 33%]
........................................................................ [ 44%]
........................................................................ [ 55%]
........................................................................ [ 66%]
........................................................................ [ 77%]
........................................................................ [ 88%]
........................................................................ [ 99%]
......                                                                   [100%]
654 passed in 132.07s (0:02:12)
```

## 审阅结论

任务 2.0 的 Layer 2 已经可演示：达到自动线后能摘要旧消息，重建为摘要 user 加近期原文，并补回中文恢复块。按用户要求，本次没有提交 git；无关改动没有动。图路径和 loop 路径接入模型、以及 `/compact` 强制 Layer 2，分别留给任务 4.2 和 3.0。
