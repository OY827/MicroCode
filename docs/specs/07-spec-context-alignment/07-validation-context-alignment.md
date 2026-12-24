# 07-validation-context-alignment.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。四个演示单元的功能需求本次全部复核通过。任务清单中的证明命令可复跑。规格 07 新增的核心实现都能映射到 Layer 1 溢写、Layer 2 摘要、手动 / 紧急压缩或三端状态展示。
- **关键指标：**
  - 功能需求已验证：36/36（100%）
  - 证明材料可用：任务清单中的证明命令本次全部复跑通过；部分计数因后续任务追加用例而高于旧证明
  - 变更文件与预期：规格 07 的核心改动在 `microcode/context/`、`compact.py`、`graph.py`、`loop.py`、`usage.py`、`status.py`、`repl.py`、`sessions.py`、`turns.py`、`task.py`；工作区里同时还有规格 04 / 05 / 06 的未提交改动

本次验证在提交 `c4448f8` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI `/status` 与 `/compact`、网页 `/status` 与 `/compact`，以及全量 `pytest`。Layer 1 按 50_000 / 200_000 溢写。默认窗口 200_000 时自动线为 167_000。80000 字符不再触发压缩，也不再作为状态上限。`/compact` 和超长重试强制做 Layer 2；mock 给不出 `<summary>` 时走本地退路。Resume 继续读 messages 快照。

技能目录里没有 Phase 4 参考文件。本次按本仓库规格 01 至 06 的验证报告格式执行：独立复跑证明、按功能需求建覆盖矩阵、记录 git 状态，并写出通过或失败结论。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 压缩逻辑在独立模块；图路径、loop 路径、`/compact` 和紧急压缩都调用该模块；模块不写 session 文件 | Verified | `microcode/context/manager.py` 提供 `compact_context` / `compact_turn_messages`；`graph.py`、`loop.py`、`repl.py` 调用该入口；独立检查压缩后临时目录没有写出 session JSON |
| FR-2 每轮先做 Layer 1，再决定 Layer 2；Layer 1 不看 Token 自动线，也不再用 80000 | Verified | `compact_context` 先 `apply_tool_result_budget`，再 `_maybe_layer2`；`del max_chars`；`test_char_threshold_80000_no_longer_triggers`；`test_single_result_over_50k_spills_even_when_tokens_are_low` |
| FR-3 单条工具结果超过 50_000 时溢写并换成预览 | Verified | `SINGLE_RESULT_CHAR_LIMIT = 50_000`；`test_layer1_spills_single_result_over_limit`；独立检查写出 `demo-1.txt` |
| FR-4 未替换结果合计超过 200_000 时按大小降序溢写 | Verified | `AGGREGATE_CHAR_LIMIT = 200_000`；`test_aggregate_over_200k_spills_largest_first` |
| FR-5 溢写文件名为 `{toolUseId}.txt`；独占创建；已存在则复用 | Verified | `persist_tool_result` 使用 `O_EXCL`；`test_exclusive_create_does_not_overwrite`；独立检查已存在的 `keep-id.txt` 仍是 `original-bytes` |
| FR-6 预览以 `[compacted]` 开头，保留头尾并写明路径；prompt 要求 `read_file`；不改成 2KB 或 `<persisted-output>` | Verified | `_replace_tool_result`；`COMPACT_HINT`；`microcode/` 中无 `<persisted-output>`；`test_system_prompt_tells_model_to_reread_compacted_files` |
| FR-7 按 `toolUseId` 记住预览并在后续轮次原样重放；未决定替换的保留原文 | Verified | `ContentReplacementState`；`test_replaced_preview_is_stable_across_turns`；`test_undecided_small_result_keeps_original` |
| FR-8 以 `[compacted]` 开头的旧 stub 视为已压缩；旧路径仍可读 | Verified | `_seed_state_from_messages`；`test_old_compacted_stub_is_not_rewrapped`；`test_already_compacted_is_not_double_wrapped` |
| FR-9 清理只删除当前上下文不再引用的溢写文件；不再按 7 天或最多 40 个文件清理 | Verified | `cleanup_tool_results` 忽略 `keep_days` / `keep_latest`；`test_cleanup_keeps_files_mentioned_in_messages`；`test_compact_messages_cleans_unreferenced_spills` |
| FR-10 过大的 `assistant_tool_call` 参数继续裁剪；子代理独立上下文，父会话只收回摘要 | Verified | `_trim_oversized_tool_calls`；`test_large_tool_call_input_is_compacted`；`task.py` 传入独立替换 / 恢复 / 熔断状态；`test_task_general_can_write_without_polluting_parent`；`test_subagent_uses_independent_compact_state` |
| FR-11 窗口默认 200_000，可用环境变量覆盖；`MICROCODE_MAX_TOKENS` 仍只表示生成上限 | Verified | `context_window()` 读 `MICROCODE_CONTEXT_WINDOW`；独立检查 `window 200000`；`load_model_config()` 仍读 `MICROCODE_MAX_TOKENS`；`.env.example` 分别列出两项 |
| FR-12 自动线 = 窗口 − 20_000 − 13_000；手动线 = 窗口 − 20_000 − 3_000；自动路径只用自动线 | Verified | `auto_compact_threshold` / `manual_compact_threshold`；独立检查 `auto 167000`、`manual 177000`；`_maybe_layer2` 非手动路径比较自动线 |
| FR-13 有锚点时用锚点加增量；否则字符数除以 4；状态和压缩使用同一估算 | Verified | `estimate_context_tokens`；`format_context_status` 与 `_maybe_layer2` 都走该估算；`test_token_estimate_uses_anchor_increment_or_chars` |
| FR-14 Layer 1 之后低于自动线则直接调用模型，不做 Layer 2 | Verified | `test_below_auto_line_does_not_call_summary_model` |
| FR-15 达到自动线时尝试 Layer 2；前缀不到 2000 tokens 则跳过且不记失败 | Verified | `MIN_SUMMARIZE_PREFIX_TOKENS = 2_000`；`test_short_prefix_skips_summary_without_failure` |
| FR-16 保留约 10_000 tokens、至少 5 条、最多 40_000 tokens；工具调用和结果成对 | Verified | `compute_keep_start_index`；`test_layer2_rebuilds_summary_and_keeps_tool_pairs` |
| FR-17 摘要只发送前缀、不传 tools；提示禁止调用工具；正文含 9 段且 All user messages 保留用户原话 | Verified | `_call_summary_model` 走 `next_without_tools`；`SUMMARY_PROMPT` 与 `SUMMARY_HEADINGS`；`test_layer2_rebuilds_summary_and_keeps_tool_pairs` |
| FR-18 提取 `<summary>`；找不到标签时用整段输出；摘要过长则丢掉最旧约 1/5 分组后重试 | Verified | `extract_summary`；自动路径 `require_tags=False`；`test_missing_summary_tag_uses_whole_output`；`test_summary_overflow_drops_oldest_groups_and_retries` |
| FR-19 成功后重建为一条 user 加 keep tail；含摘要、近期提示、会话路径和恢复块；不追加 assistant 确认；成功后不再裁剪正文 | Verified | `_build_compact_user_content`；Layer 2 成功后不走 `_force_local_trim`；`test_layer2_rebuilds_summary_and_keeps_tool_pairs`；`test_slash_compact_summary_writes_session_snapshot` |
| FR-20 恢复块含最多 5 个最近文件、已激活技能和可用工具；中文标题和截断提示；不去根据摘要猜测代码 | Verified | `build_recovery_attachment`；`test_recovery_marks_truncated_file_content`；重建消息含「最近读过的文件」「已激活的技能」「可用工具」 |
| FR-21 压缩成功后清零 Token 锚点 | Verified | Layer 2 成功时 `usage.clear_anchor()`；`test_successful_layer2_clears_token_anchor` |
| FR-22 发给模型前合并连续纯文本 user；不合并 tool result | Verified | `to_langchain_messages`；真实模型走 `LangChainModelAdapter`；`test_consecutive_plain_user_messages_are_merged`；`test_tool_result_is_not_merged_into_user_text` |
| FR-23 连续失败 3 次后自动 Layer 2 熔断，并提示 `/compact` | Verified | `BREAKER_LIMIT = 3`；`test_circuit_breaker_stops_after_three_failures` |
| FR-24 记忆、`/init`、技能目录和未发现 MCP 工具名继续写入 system prompt | Verified | `build_system_prompt`；`test_prompt_still_injects_memory_init_skills_and_mcp` |
| FR-25 `/compact` 强制 Layer 2，跳过阈值和熔断；CLI、TUI、网页走同一入口 | Verified | `apply_local_command` 使用 `force=True`；TUI 与网页都调用该入口；`test_slash_compact_tries_layer2_below_auto_line` |
| FR-26 上下文超长时紧急压缩并重试本轮 | Verified | `is_context_overflow_error`；`graph.py` / `loop.py` 捕获后 `force=True` 再调用模型；`test_graph_overflow_compacts_and_retries`；`test_loop_overflow_compacts_and_retries` |
| FR-27 摘要失败、mock 给不出 `<summary>` 或模型不可用时走本地裁剪，本轮不因此失败 | Verified | `_force_local_trim`；`test_slash_compact_falls_back_without_summary_tags`；CLI `/compact` 打印 `summary unavailable; used local trim` |
| FR-28 mock / 脚本模型若返回 `<summary>`，走完整 Layer 2 | Verified | `test_slash_compact_summary_writes_session_snapshot`；独立检查图路径和 loop 路径在超长历史上都能重建出 compacted 摘要 |
| FR-29 `/compact` 失败时走本地退路，并给出结果说明 | Verified | `CompactReport.summary()`；`test_slash_compact_falls_back_without_summary_tags`；CLI 与网页都能看到压缩结果文本 |
| FR-30 压缩后覆盖保存 messages 快照；Resume 读 session JSON；不写 `compact_boundary` | Verified | `save_snapshot`；`test_resume_reads_compacted_messages_snapshot`；CLI 压缩后快照无 `compact_boundary` |
| FR-31 tape 可记一行 compact 摘要，但不作为恢复来源 | Verified | `tape.record_compact`；Resume 读 session JSON，不读 tape |
| FR-32 CLI `/status`、TUI 状态和网页会话状态同时显示字符数、Token 估算、窗口和自动触发线；不再把 80000 显示成上限 | Verified | `format_status` / `format_context_status` / `public_session`；CLI `/status` 打印 `tokens: 476 / 200000 (auto compact at 167000)`；TUI 共用 `apply_local_command`；网页 `/status` 与 session JSON 含同样字段；文本不含 `80000` |
| FR-33 `/compact` 结果在 CLI、TUI、网页都能看到 | Verified | 三端都走 `apply_local_command` 并输出 `report.summary()`；CLI 与网页独立检查都能看到结果说明 |
| FR-34 网页回合走默认图路径，因此获得同一套 Layer 1、Layer 2、紧急压缩和 user 合并 | Verified | `server/turns.py` 调用 `arun_user_turn`，默认引擎为 graph；网页回合传入 usage |
| FR-35 loop 路径与图路径使用同一压缩模块 | Verified | 两处都调用 `compact_turn_messages(..., model=model)`；`test_graph_and_loop_spill_oversized_tool_results` |
| FR-36 权限、取消、超时、plan-only、MCP 审批不因压缩改造而放宽或收紧 | Verified | 指定回归 117 passed；全量 663 passed |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、默认 LangGraph 路径和现有 session JSON。压缩实现集中在 `microcode/context/` |
| 测试模式 | Verified | 新测试在 `tests/test_context_alignment.py`；Layer 2 使用脚本模型；用户级目录用 `MICROCODE_HOME`；不访问外网、不调用真实模型 |
| 质量门 | Verified | 全量 `pytest`：663 passed。任务写明本次不改网页三栏布局，不要求 `npm run build` |
| 文档 | Verified | 规格、任务、审计、四份证明和本验证报告都在 `docs/specs/07-spec-context-alignment/`。`README.md` 已改成两层压缩说明 |
| 依赖 | Verified | 本次没有新增第三方依赖 |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_compact.py tests/test_context_alignment.py -q` | Verified | 37 passed。任务 1.0 当时是 20 passed；后续任务追加了用例 |
| 1.0 | 50_000 溢写、200_000 聚合、预览稳定、旧 stub、按引用清理、独占创建 | Verified | 上述套件覆盖对应测试名 |
| 1.0 | 全量 pytest（任务 1.0 当时） | Verified | 本次以最终全量 663 passed 为准 |
| 2.0 | 默认窗口与触发线 | Verified | `window 200000`，`auto 167000`，`manual 177000` |
| 2.0 | `pytest tests/test_context_alignment.py tests/test_lc_messages.py -q` | Verified | 35 passed。任务 2.0 当时是 29 passed |
| 2.0 | 全量 pytest（任务 2.0 当时） | Verified | 本次以最终全量 663 passed 为准 |
| 3.0 | `pytest tests/test_context_alignment.py tests/test_session.py -q` | Verified | 31 passed。任务 3.0 当时是 30 passed |
| 3.0 | CLI `--mock` `/compact` | Verified | 会话 `20261224-132735`，退出码 0，输出含 `summary unavailable; used local trim` |
| 3.0 | 全量 pytest（任务 3.0 当时） | Verified | 本次以最终全量 663 passed 为准 |
| 4.0 | `pytest tests/test_status.py tests/test_usage.py -q` | Verified | 10 passed |
| 4.0 | 图路径和 loop 路径溢写超长工具结果 | Verified | `test_graph_and_loop_spill_oversized_tool_results` 通过 |
| 4.0 | 网页 `/compact` 更新 messages 并返回可见结果 | Verified | 独立检查 stub 以 `[compacted]` 开头，并写出 `spill-web.txt` |
| 4.0 | `pytest tests/test_compact.py tests/test_context_alignment.py tests/test_status.py -q` | Verified | 38 passed |
| 4.0 | CLI `--mock` `/status` 与 `/compact` | Verified | 压缩前 `tokens: 12991 / 200000 (auto compact at 167000)`；压缩后 `tokens: 603 / 200000 (auto compact at 167000)` |
| 4.0 | 记忆、`/init`、技能、MCP、子代理隔离、网页三栏 | Verified | prompt 测试和子代理测试通过；`App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane` |
| 4.0 | 全量 pytest | Verified | 663 passed in 133.81s |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| MEDIUM | 规格 07 的实现、证明和本验证报告都还在工作区，没有对应的实现提交。HEAD 仍是 `c4448f8`。 | 提交历史暂时对不上四个父任务。 | 需要入库时再按任务提交；本次功能复核不受影响。 |
| MEDIUM | 任务 1.0、2.0、3.0 的部分证明计数小于本次复跑。原因是后续任务向同一测试文件追加了用例。这些命令本次仍然通过。 | 旧证明数字和当前套件对不上。 | 审阅时以本次验证报告的计数为准。 |
| LOW | 工作区同时包含规格 04 / 05 / 06 的未提交源码和文档，以及 HF 代理相关改动。它们不是规格 07 新引入的无关功能。 | 多个规格的 diff 叠在同一工作区。 | 入库时分开提交各规格。 |
| LOW | 网页三栏界面本身不渲染 `context_tokens` 字段。网页 `/status` 和 session JSON 已经返回 Token、窗口和自动线。任务说明允许前端不改布局。 | 打开网页时要执行 `/status` 才能在对话区看到这些数字。 | 如需常驻展示，可另开界面任务。 |
| LOW | `manual_compact_threshold()` 已实现，但 `/compact` 按规格跳过阈值，状态栏展示的是自动线。 | 手动线目前只作为配置计算结果存在。 | 与规格“`/compact` 跳过阈值”一致，不必为本次补调用点。 |
| LOW | 工作区仍有未跟踪的 `.cursor/`、`evaluation/reports/` 和 `mcp-server.pid`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 07。 |
| LOW | 本机技能目录缺少 Phase 4 参考文件。本次改按仓库既有验证报告格式执行。 | 验证步骤没有对照那份缺失模板逐条勾选。 | 不影响本次对规格 07 的功能复核结论。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 07 的核心改动都能映射到本规格任务，不构成 GATE D1。覆盖矩阵没有 Unknown。证明文件中没有发现真实密钥、令牌或密码。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`c4448f8`  
对照基线：`c4448f8`  
工作区：规格 04、05、06、07 的实现、证明和本验证报告尚未提交。

规格 07 没有新的实现提交。本次按工作区相对 `c4448f8` 的改动做映射，并把先前规格已验证的文件和规格 07 新增文件分开记录。

### 规格 07 直接改动的文件

核心实现：

```text
microcode/context/__init__.py
microcode/context/manager.py
microcode/agent/compact.py
microcode/agent/graph.py
microcode/agent/loop.py
microcode/model/config.py
microcode/model/usage.py
microcode/model/messages.py
microcode/model/langchain.py
microcode/model/mock.py
microcode/app/status.py
microcode/app/repl.py
microcode/session/store.py
microcode/server/sessions.py
microcode/server/turns.py
microcode/tools/task.py
.env.example
README.md
```

`graph.py`、`loop.py`、`repl.py`、`turns.py`、`task.py`、`messages.py` 和 `.env.example` 里同时有先前规格或本地代理相关改动。规格 07 在这些文件上增加了压缩接线、状态字段和窗口配置。

本规格测试与支持文件：

```text
tests/test_compact.py
tests/test_context_alignment.py
tests/test_status.py
tests/test_usage.py
tests/test_session.py
tests/test_web_commands.py
tests/test_lc_messages.py
tests/test_task.py
docs/context-alignment-checklist.md
docs/specs/07-spec-context-alignment/**
```

Relevant Files 中保持规格 07 语义、且本次回归仍通过的文件：

```text
microcode/agent/prompt.py
microcode/tui/commands.py
microcode/tui/app.py
web/src/App.jsx
```

`prompt.py` 继续注入记忆、`/init`、技能、MCP 名单和 `[compacted]` 恢复说明。TUI 继续通过 `apply_local_command` 提供 `/status` 和 `/compact`。`web/src/App.jsx` 相对 HEAD 的已有 diff 来自先前规格，规格 07 没有改三栏布局。

### 独立复跑的证明命令

```text
pytest tests/test_compact.py tests/test_context_alignment.py -q
37 passed in 1.75s

python -c "from microcode.model.config import auto_compact_threshold, manual_compact_threshold, context_window; print('window', context_window()); print('auto', auto_compact_threshold()); print('manual', manual_compact_threshold())"
window 200000
auto 167000
manual 177000

pytest tests/test_context_alignment.py tests/test_lc_messages.py -q
35 passed in 1.93s

pytest tests/test_context_alignment.py tests/test_session.py -q
31 passed in 2.03s

pytest tests/test_status.py tests/test_usage.py -q
10 passed in 3.19s

pytest tests/test_compact.py tests/test_context_alignment.py tests/test_status.py -q
38 passed in 3.47s

pytest tests/test_web_commands.py tests/test_task.py tests/test_web_sessions.py -q
24 passed in 3.68s

pytest tests/test_permissions.py tests/test_permission_rules.py tests/test_permission_alignment.py tests/test_turn_cancel.py tests/test_external_cancel.py tests/test_tool_timeout.py tests/test_plan_only.py tests/test_mcp.py tests/test_mcp_alignment.py -q
117 passed in 28.88s

pytest -q
663 passed in 133.81s (0:02:13)
```

独立检查：

```text
SPILL True
STUB [compacted] read_file (50008 chars): sav
SESSION_WRITTEN False
KEEP original-bytes
TUI_STATUS_TOKENS True
GRAPH_LAYER2 True
LOOP_LAYER2 True
WEB_FIELDS 0 0 200000 167000
WEB_STATUS_TOKENS True
WEB_COMPACT_VISIBLE True
WEB_COMPACT_STUB True
WEB_SPILL True
```

CLI：

```text
$env:MICROCODE_HOME = "<temp>\user-home"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/status"
conversation: 1905 characters
tokens: 476 / 200000 (auto compact at 167000)
STATUS1_EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --resume 20261224-132735 "/status"
conversation: 51964 characters
tokens: 12991 / 200000 (auto compact at 167000)
STATUS2_EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --resume 20261224-132735 "/compact"
context: compacted 1 messages, saved 1 tool result(s) (51964 → 2414 chars). summary unavailable; used local trim
COMPACT_EXIT=0

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --resume 20261224-132735 "/status"
conversation: 2414 characters
tokens: 603 / 200000 (auto compact at 167000)
STATUS3_EXIT=0
STUB [compacted] read_file (50028 chars): saved .microcode/tool-results/1.txt | HEADaaaaaaaaaaa
SPILL True
BOUNDARY False
HAS_SECRET False
```

启动时出现了 Hugging Face 权重加载提示，这是现有 mock 启动路径，不是本次压缩逻辑写入的密钥。

### 文件检查

- 四个父任务均为 `[x]`。
- 四份证明文件都存在，并且先写结论再给命令输出。
- 运行时代码不再用 80000 触发压缩，状态文本也不再显示该上限。
- 证明文件中未发现 API key、token 或 password。
- 临时目录和 `MICROCODE_HOME` 都指向系统临时路径。
- 压缩模块不写 session 文件；session 层用 `save_snapshot` 覆盖 messages。

**验证完成时间：** 2026-12-24 9:30 PM UTC+8  
**验证执行者：** Grok 4.7
