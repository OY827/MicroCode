# 任务 04 证明 - 状态展示与三端共用压缩模块

## 任务摘要

本任务把 CLI `/status`、`/cost` 和网页会话状态改成同时显示字符数、Token 估算、上下文窗口和自动触发线，不再把 80000 显示成压缩上限。图路径和 loop 路径每轮都调用同一压缩入口，并传入当前模型，因此自动获得 Layer 1 溢写、Layer 2 摘要、紧急压缩和连续 user 合并。网页回合继续走图路径；网页 `/status` 和 `/compact` 走同一本地命令入口。子代理使用独立的替换状态、恢复状态和熔断计数，父会话仍只收回摘要。README 已改成两层压缩说明。网页前端没有写死 80000，三栏布局未改。

## 本任务证明了什么

- `/status` 文本包含 Token 估算、窗口 `200000` 和自动触发线 `167000`，不再出现以 80000 为上限的压缩提示。
- 图路径和 loop 路径在相同超长工具结果下都会写出 `.microcode/tool-results/{toolUseId}.txt`。
- 网页 `/status` 能看到 Token 字段；网页 `/compact` 能更新会话 messages，并返回可见结果。
- 记忆注入、`/init`、技能目录、MCP 提示和子代理隔离仍在。
- 权限、取消、超时、plan-only 和 MCP 审批回归仍然通过。
- 临时工作区里 `--mock` 执行 `/status` 能看到 Token 估算、窗口和自动触发线；执行 `/compact` 能看到结果说明。证明不含真实密钥。

## 证据摘要

- `pytest tests/test_status.py tests/test_usage.py -q`：10 passed。
- `pytest tests/test_compact.py tests/test_context_alignment.py tests/test_status.py -q`：38 passed。
- 全量 `pytest -q`：663 passed。
- 权限、取消、超时、plan-only 和 MCP 回归：117 passed。
- CLI `--mock` `/status` 打印 `tokens: 476 / 200000 (auto compact at 167000)`；`/compact` 打印本地退路说明。

## 证据：状态文本包含 Token、窗口和自动线

**证明内容：** `/status` 和用量展示同时给出字符数、Token 估算、窗口和自动触发线，并且不再把 80000 当作压缩上限。

**为何重要：** 这是任务 4.0 的主证明。用户要按真正的 Token 条件判断何时会压缩。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_status.py tests/test_usage.py -q
```

**结果摘要：** 10 个测试全部通过。`test_status_lists_live_chat_facts` 断言文本含 `tokens:`、`200000`、`auto compact at 167000`，且不含 `80000`。

```text
..........                                                               [100%]
10 passed in 3.14s
```

## 证据：图路径和 loop 路径都会溢写超长工具结果

**证明内容：** 同一条超过 50_000 字符的工具结果，在默认图路径和 loop 路径上都会写成溢写文件，消息变成 `[compacted]` 预览。

**为何重要：** 切换引擎后压缩语义必须一致。网页回合走图路径，因此也会得到同一套 Layer 1。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_commands.py tests/test_context_alignment.py::test_graph_and_loop_spill_oversized_tool_results tests/test_task.py::test_subagent_uses_independent_compact_state -q
```

**结果摘要：** 图路径和 loop 路径都写出 `spill-turn.txt`。该命令与网页 `/compact`、子代理隔离用例一起 13 passed。

覆盖的关键用例：

- `test_graph_and_loop_spill_oversized_tool_results`
- `test_graph_overflow_compacts_and_retries`
- `test_loop_overflow_compacts_and_retries`
- `test_prompt_still_injects_memory_init_skills_and_mcp`
- `test_subagent_uses_independent_compact_state`

## 证据：网页 `/status` 和 `/compact`

**证明内容：** 网页 `/status` 输出 Token 字段；网页 `/compact` 在超长工具结果上更新 session messages，写出溢写文件，并返回可见结果。会话 JSON 接口同时返回 `context_chars`、`context_tokens`、`context_window` 和 `auto_compact_at`。

**为何重要：** 规格要求网页也能看到压缩条件和压缩结果。网页前端没有写死 80000，因此只改了服务端字段和 `/status` 文本。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_commands.py -q
```

**结果摘要：** 网页命令测试通过。`test_status_readiness_compact_run_without_model` 断言 `/status` 含 Token、窗口和自动线。`test_web_compact_spills_oversized_tool_result` 断言 `/compact` 后工具结果变成 `[compacted]`，并写出 `spill-web.txt`。与图/loop 溢写、子代理隔离用例一起的结果如下。

```text
.............                                                            [100%]
13 passed in 4.18s
```

## 证据：对齐测试和全量回归

**证明内容：** 压缩、对齐和状态测试一起通过；全量 pytest 也通过。权限、取消、超时、plan-only 和 MCP 审批没有被这次接线放宽或收紧。

**为何重要：** 图路径和 loop 路径现在每轮都会把模型传进压缩模块。既有回归必须继续成立。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_compact.py tests/test_context_alignment.py tests/test_status.py -q
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest tests/test_permissions.py tests/test_permission_rules.py tests/test_permission_alignment.py tests/test_turn_cancel.py tests/test_external_cancel.py tests/test_tool_timeout.py tests/test_plan_only.py tests/test_mcp.py tests/test_mcp_alignment.py -q
```

**结果摘要：** 对齐套件 38 passed，全量 663 passed，指定回归 117 passed。

```text
......................................                                   [100%]
38 passed in 3.34s
```

```text
........................................................................ [ 10%]
........................................................................ [ 21%]
........................................................................ [ 32%]
........................................................................ [ 43%]
........................................................................ [ 54%]
........................................................................ [ 65%]
........................................................................ [ 76%]
........................................................................ [ 86%]
........................................................................ [ 97%]
...............                                                          [100%]
663 passed in 127.42s (0:02:07)
```

```text
........................................................................ [ 61%]
.............................................                            [100%]
117 passed in 36.06s
```

## 证据：CLI `--mock` `/status` 与 `/compact`

**证明内容：** 临时工作区用 `--mock` 执行 `/status` 能看到 Token 估算、窗口和自动触发线；放入超长工具结果后再执行 `/compact`，能看到压缩结果说明。

**为何重要：** 规格要求 CLI 用户能直接看到这些数字和压缩结果。证明使用临时目录和 `--mock`，不读取 `.env` 密钥。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui "/status"
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui --resume 20261224-131840 "/compact"
```

**结果摘要：** 两条命令退出码都是 0。`/status` 打印 `tokens: 476 / 200000 (auto compact at 167000)`，没有 `80000`。`/compact` 因 mock 给不出 `<summary>` 走本地退路。输出不含 API 密钥。启动时出现了 Hugging Face 权重加载提示，这是现有 mock 启动路径，不是本次压缩逻辑写入的密钥。

```text
workspace: C:\Users\83596\AppData\Local\Temp\microcode-sdd-07-t4-3103f37b
session: 20261224-131838
model: offline mock (not a live network model)
you spoke: 0 time(s)
conversation: 1905 characters
tokens: 476 / 200000 (auto compact at 167000)
STATUS_EXIT=0
```

```text
session: resumed 20261224-131840
context: compacted 1 messages, saved 1 tool result(s) (51964 → 2414 chars). summary unavailable; used local trim
COMPACT_EXIT=0
[compacted] read_file (50028 chars): saved .microcode/tool-results/1.txt | HEADa
spill True
```

## 证据：旧能力和网页三栏仍在

**证明内容：** `build_system_prompt` 仍注入记忆、`/init`、技能目录和未发现 MCP 工具名。子代理调用图路径时传入独立的替换状态、恢复状态和熔断器，且不传入父会话 usage。网页仍是 `tree-pane`、`editor-pane`、`chat-pane` 三栏，前端没有 `80000`。

**为何重要：** 规格把这次范围限制在压缩和状态展示，不重做记忆、MCP、子代理隔离或网页布局。

**检查结果：**

- `tests/test_context_alignment.py::test_prompt_still_injects_memory_init_skills_and_mcp` 通过。
- `tests/test_task.py::test_subagent_uses_independent_compact_state` 通过，并确认父会话仍只收回摘要。
- `web/src/App.jsx` 仍包含 `tree-pane`、`editor-pane`、`chat-pane`；仓库网页源码中没有 `80000`。

## 审阅结论

任务 4.0 已经可演示：三端状态都能看到 Token 估算、窗口和自动触发线；图路径、loop 路径和网页共用同一套压缩；`/compact` 在 CLI 和网页都能给出结果说明。按用户要求，本次没有提交 git；无关改动没有动。规格 07 的实现任务到此完成，下一步等验证指令。
