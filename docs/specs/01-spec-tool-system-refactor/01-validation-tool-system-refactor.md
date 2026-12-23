# 01-validation-tool-system-refactor.md

## 1) Executive Summary

- **Overall:** PASS
- **Gates tripped:** 无
- **Implementation Ready:** Yes。功能需求全部复核通过，证明命令可复跑，当前分支相对规格基线不再包含 SWE-bench 源码或本地工具文件。
- **Key metrics:**
  - Functional Requirements Verified: 27/27（100%）
  - Proof Artifacts Working: 任务清单中的证明命令本次全部复跑通过
  - Files Changed vs Expected: 核心实现文件均能映射到任务；仍保留的范围外支持文件只有 `Plan.md` → `docs/Plan.md`

本次验证在提交 `4991db2` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI 和全量 `pytest`。功能行为与规格一致。上次失败的文件完整性门已经解除：`evaluation/swebench.py`、本地 skill/编辑器文件和相关忽略规则都已从当前分支顶端拆出。

## 2) Coverage Matrix

### Functional Requirements

| Requirement ID/Name | Status | Evidence |
| --- | --- | --- |
| FR-1 统一 Tool 契约提供 name、说明、schema，并返回 ToolResult | Verified | `pytest tests/test_tool_contract.py`：7 passed；`microcode/tools/registry.py` 定义 `Tool` |
| FR-2 全部内置工具实现 Tool 契约 | Verified | `pytest tests/test_tool_contract.py -k builtin`：1 passed；CLI 列出 24 个内置工具名 |
| FR-3 测试替身和 MCP 工具实现同一契约 | Verified | `tests/test_mcp.py`：5 passed；替身继续使用 `ToolDefinition` |
| FR-4 registry 只接受契约对象，并按名注册/查找/列出 | Verified | `pytest tests/test_tool_contract.py -k registry`：4 passed |
| FR-5 三个 registry 工厂的工具集合不变 | Verified | `pytest tests/test_task.py tests/test_explore.py`：11 passed |
| FR-6 CLI 启动后把 MCP 工具加入 registry | Verified | `pytest tests/test_tool_contract.py -k mcp_cli`：1 passed；`microcode/app/main.py` 仍执行 `tools.add(tool)` |
| FR-7 网页只加载内置工具且不自动连接 MCP | Verified | `tests/test_web_commands.py -k mcp`：1 passed；`tests/test_web_turns.py tests/test_web_server.py`：7 passed；`turns.py` 只调用 `create_default_tool_registry()` |
| FR-8 未注册工具名返回 `Unknown tool: <name>` | Verified | `pytest tests/test_agent_loop.py tests/test_lc_graph.py tests/test_tool_contract.py -k unknown`：3 passed |
| FR-9 执行层为每次工具调用施加超时 | Verified | `pytest tests/test_tool_timeout.py` 相关用例通过；超时加在执行层 |
| FR-10 无内部超时的普通工具默认 30 秒 | Verified | `pytest tests/test_tool_timeout.py -k default_timeout`：3 passed；`DEFAULT_TOOL_TIMEOUT_SECONDS = 30.0` |
| FR-11 已有内部超时的工具保留原时限和参数 | Verified | `pytest tests/test_tools.py -k test_run_command_times_out`：1 passed；`tests/test_command_guard.py`：5 passed |
| FR-12 内部超时工具增加更宽兜底，较早者生效 | Verified | `pytest tests/test_tool_timeout.py -k fallback`：2 passed；宽限 `TIMEOUT_GRACE_SECONDS = 5.0` |
| FR-13 `ask_user` 等待不计入超时 | Verified | `pytest tests/test_tool_timeout.py -k ask_or_approval`：2 passed |
| FR-14 审批等待不计入超时 | Verified | 同上 |
| FR-15 `task` / `explore` 使用 120 秒执行超时 | Verified | `pytest tests/test_tool_timeout.py -k subagent`：3 passed；`SUBAGENT_TIMEOUT_SECONDS = 120.0` |
| FR-16 子代理内部长调用仍可能先撞上 120 秒上限 | Verified | `pytest tests/test_tool_timeout.py -k nested_cap`：1 passed |
| FR-17 超时结果含工具名和秒数的稳定文案 | Verified | `timeout_message()` 使用 `{name} timed out after {shown} seconds.` |
| FR-18 用户能在工具结果中看到超时 | Verified | graph / loop 超时测试断言工具结果文案 |
| FR-19 `ToolResult` 仍只有 ok 和 output | Verified | `tests/test_tool_contract.py` 与 `tests/test_tool_errors.py` 断言字段集合 |
| FR-20 校验失败交回工具错误，本轮继续 | Verified | `tests/test_tool_errors.py` 覆盖校验失败文案 |
| FR-21 `ok=false` 的 output 交回模型和用户 | Verified | `tests/test_tools.py` 与 `tests/test_tool_errors.py` 通过 |
| FR-22 未捕获异常在 execute 和图路径收口 | Verified | `pytest tests/test_tool_errors.py`：7 passed |
| FR-23 执行层超时交回失败结果，本轮继续 | Verified | `tests/test_tool_errors.py` 覆盖超时后回合继续 |
| FR-24 用户中断仍结束本轮 | Verified | `pytest tests/test_tool_errors.py -k interrupt`：2 passed |
| FR-25 名称、参数、文案、审批、路径限制、只读并行保持不变 | Verified | `pytest tests/test_tools.py tests/test_permissions.py tests/test_command_guard.py tests/test_shortcuts.py tests/test_lc_graph.py`：68 passed |
| FR-26 `edit_file` 单段、`patch_file` 多段 | Verified | `pytest tests/test_tools.py -k "edit_file or patch_file"`：8 passed |
| FR-27 现有文案测试不改断言语义 | Verified | 上述回归套件通过；CLI 缺失文件仍返回原来的 `No such file or directory` 文案 |

### Repository Standards

| Standard Area | Status | Evidence & Compliance Notes |
| --- | --- | --- |
| Coding Standards | Verified | 继续使用 `microcode/` 包结构、`ToolRegistry` / `ToolContext` / `ToolResult` |
| Testing Patterns | Verified | 新测试位于 `tests/test_*.py`，用仓库 `.venv` 运行 pytest |
| Quality Gates | Verified | 全量 `pytest`：501 passed |
| Documentation | Verified | 规格、任务、审计、四份证明和本验证报告都在 `docs/specs/01-spec-tool-system-refactor/` |
| Dependencies | Verified | `git diff a617150 -- pyproject.toml` 无输出；未新增第三方依赖 |

### Proof Artifacts

| Unit/Task | Proof Artifact | Status | Verification Result |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_tool_contract.py` | Verified | 7 passed。证明文件仍写 5 个测试，因为 2.0 后又追加了 builtin / mcp_cli 用例 |
| 1.0 | `pytest tests/test_tool_contract.py -k registry` | Verified | 4 passed。后续新增测试名也含 registry，选出数量多于 1.0 当时的 2 个 |
| 1.0 | unknown tool 证明命令 | Verified | 3 passed |
| 2.0 | `pytest tests/test_tool_contract.py -k builtin` | Verified | 1 passed |
| 2.0 | `pytest tests/test_mcp.py` | Verified | 5 passed |
| 2.0 | `pytest tests/test_task.py tests/test_explore.py` | Verified | 11 passed |
| 2.0 | CLI 列出内置工具名 | Verified | 输出包含规格中的 24 个工具名 |
| 2.0 | 网页 MCP / turns / server 证明 | Verified | 拆开复跑后，mcp 1 passed，web turns/server 7 passed |
| 2.0 | `pytest tests/test_tool_contract.py -k mcp_cli` | Verified | 1 passed |
| 3.0 | `pytest tests/test_tool_timeout.py -k default_timeout` | Verified | 3 passed |
| 3.0 | `run_command` 超时与命令防护 | Verified | 1 passed；command_guard 5 passed |
| 3.0 | `pytest tests/test_tool_timeout.py -k ask_or_approval` | Verified | 2 passed |
| 3.0 | `pytest tests/test_tool_timeout.py -k subagent` | Verified | 3 passed |
| 3.0 | `pytest tests/test_tool_timeout.py -k fallback` | Verified | 2 passed |
| 3.0 | `pytest tests/test_tool_timeout.py -k nested_cap` | Verified | 1 passed |
| 4.0 | `pytest tests/test_tool_errors.py` | Verified | 7 passed |
| 4.0 | `pytest tests/test_tool_errors.py -k interrupt` | Verified | 2 passed |
| 4.0 | 现有工具/审批/防护/快捷命令/图路径回归 | Verified | 68 passed |
| 4.0 | `edit_file` / `patch_file` 回归 | Verified | 8 passed |
| 4.0 | CLI 缺失文件失败文案 | Verified | 第一行 `False`，第二行含 `No such file or directory` |
| 4.0 | 全量 `pytest` 与依赖不变 | Verified | 501 passed；`pyproject.toml` 相对重构前无 diff |

## 3) Validation Issues

| Severity | Issue | Impact | Recommendation |
| --- | --- | --- | --- |
| MEDIUM | `8f0b488` 把已暂存的文档重命名一并提交：`Plan.md` → `docs/Plan.md`。当前分支相对 `a617150` 仍保留这次重命名。该文件是支持文档，不是运行时代码。 | 提交历史与本规格的对应关系变混，但不妨碍功能复核。 | 若需要干净历史，可在合并前把这次重命名拆出，或单独说明它不属于工具系统重构。 |
| MEDIUM | 历史提交 `e963301` 曾带入 SWE-bench 和本地工具文件。`4991db2` 已把这些文件从当前分支顶端拆出，原改动保存在 `split/swebench-and-local-tools`。 | 审阅完整提交历史时仍会看到中间的无关改动。 | 合并时以当前分支顶端的文件树为准。 |
| MEDIUM | `01-task-01-proofs.md` 仍记录 1.0 当时的测试数量：契约测试 5 个、registry 测试 2 个。当前 `tests/test_tool_contract.py` 已增至 7 个测试，`-k registry` 会选出 4 个。本次复跑这些命令仍然通过。 | 审阅者若只看旧数字，会和当前套件对不上。 | 如需证明材料与当前套件完全一致，可补一句“2.0 后契约测试增至 7 个”。 |
| LOW | 实现提交说明能对应到任务，但没有全部使用 `Related to T[task-number] in Spec [spec-number]` 这种固定句式。 | 不影响功能验证。 | 后续提交如需更整齐，可补任务编号。 |
| LOW | 本地未跟踪目录 `evaluation/reports/` 仍在工作区。它不是本规格实现文件。 | 不影响本次功能复核。 | 不要把该本地评测产物提交进本规格。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。`Plan.md` 重命名属于支持文件，缺少任务映射记为 GATE D3，不单独判定失败。

## 4) Evidence Appendix

### Git commits analyzed

| Commit | Summary | Mapping |
| --- | --- | --- |
| `8f0b488` | feat: add unified Tool contract and registry gate | Task 1.0；同时带入无关文档重命名 |
| `8d541c9` | docs: mark spec 01 task 1.0 complete | Task 1.0 |
| `3b9a37c` | feat: convert built-in tools to the unified Tool contract | Task 2.0 |
| `4ba4381` | docs: mark spec 01 task 2.0 complete | Task 2.0 |
| `cc6c09b` | feat: add execution-layer tool timeouts that exclude wait time | Task 3.0 |
| `5328448` | docs: mark spec 01 task 3.0 complete | Task 3.0 |
| `f0a6428` | feat: contain uncaught tool errors so the turn can continue | Task 4.0 |
| `e9d09c8` | docs: mark spec 01 task 4.0 complete | Task 4.0 |
| `e963301` | docs: rewrite task 1.0 proofs in Chinese | 含本规格 1.0 证明中文化，也含后来被拆出的无关文件 |
| `4991db2` | chore: split unrelated SWE-bench and local tool files out of spec 01 | 把 SWE-bench 和本地工具文件从本规格分支顶端拆出 |

当前分支：`cursor/langgraph-web-ui`  
HEAD：`4991db2`  
保留分支：`split/swebench-and-local-tools` 指向 `e963301`，保存被拆出的 SWE-bench 和本地工具改动。  
工作区：拆分已提交。验证报告尚未提交。本地仍有未跟踪的 `evaluation/reports/`。

### Current branch diff vs `a617150`

核心实现与本规格测试：

```text
microcode/agent/graph.py
microcode/tools/*.py
tests/test_tool_contract.py
tests/test_tool_errors.py
tests/test_tool_timeout.py
```

本规格支持文件：

```text
docs/specs/01-spec-tool-system-refactor/**
```

仍保留的范围外支持文件：

```text
Plan.md -> docs/Plan.md
```

以下文件相对 `a617150` 已无差异：

```text
evaluation/swebench.py
evaluation/README.md
tests/test_swebench_eval.py
.gitignore
.agents/
.vscode/settings.json
skills-lock.json
```

### Independent proof reruns

```text
pytest tests/test_tool_contract.py -q
7 passed in 1.41s

pytest tests/test_tool_contract.py -k registry -q
4 passed, 3 deselected in 1.16s

pytest tests/test_agent_loop.py tests/test_lc_graph.py tests/test_tool_contract.py -k unknown -q
3 passed, 23 deselected in 1.71s

pytest tests/test_tool_contract.py -k builtin -q
1 passed, 6 deselected in 1.16s

pytest tests/test_mcp.py -q
5 passed in 2.39s

pytest tests/test_task.py tests/test_explore.py -q
11 passed in 1.21s

CLI builtin names:
list_files
file_tree
read_file
grep_files
find_symbols
find_references
code_review
edit_file
patch_file
write_file
batch_copy
batch_move
batch_delete
git
run_command
test_runner
await_job
todo_write
ask_user
web_fetch
web_search
load_skill
explore
task

pytest tests/test_web_commands.py -k mcp -q
1 passed, 8 deselected in 1.36s

pytest tests/test_web_turns.py tests/test_web_server.py -q
7 passed in 2.52s

pytest tests/test_tool_contract.py -k mcp_cli -q
1 passed, 6 deselected in 1.60s

pytest tests/test_tool_timeout.py -k default_timeout -q
3 passed, 7 deselected in 1.97s

pytest tests/test_tools.py -k test_run_command_times_out -q
1 passed, 26 deselected in 2.03s

pytest tests/test_command_guard.py -q
5 passed in 1.31s

pytest tests/test_tool_timeout.py -k ask_or_approval -q
2 passed, 8 deselected in 2.32s

pytest tests/test_tool_timeout.py -k subagent -q
3 passed, 7 deselected in 1.93s

pytest tests/test_tool_timeout.py -k fallback -q
2 passed, 8 deselected in 1.22s

pytest tests/test_tool_timeout.py -k nested_cap -q
1 passed, 9 deselected in 1.23s

pytest tests/test_tool_timeout.py tests/test_tools.py tests/test_command_guard.py tests/test_ask_user.py tests/test_jobs.py tests/test_git.py tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py -q
84 passed in 14.27s

pytest tests/test_tool_errors.py -q
7 passed in 1.39s

pytest tests/test_tool_errors.py -k interrupt -q
2 passed, 5 deselected in 0.94s

pytest tests/test_tools.py tests/test_permissions.py tests/test_command_guard.py tests/test_shortcuts.py tests/test_lc_graph.py -q
68 passed in 4.17s

pytest tests/test_tools.py -k "edit_file or patch_file" -q
8 passed, 19 deselected in 1.05s

CLI missing read_file:
False
[Errno 2] No such file or directory: 'D:\Projects\MicroCode\missing-no-such.txt'

pytest -q
501 passed in 102.19s (0:01:42)
```

### File checks

- 任务清单 Relevant Files 均存在。
- `microcode/` 中已无 `@tool`。
- `microcode/app/main.py` 仍在 CLI 启动后把 MCP 工具加入 registry。
- `microcode/server/turns.py` 仍只调用 `create_default_tool_registry()`。
- `microcode/server/app.py` 仍只通过 `load_mcp_servers()` 列出配置。
- 证明文件中未发现 API key、token、password。
- `git diff a617150 -- evaluation/swebench.py tests/test_swebench_eval.py .agents .vscode skills-lock.json .gitignore evaluation/README.md` 无输出。

**Validation Completed:** 2026-12-23 12:52 PM UTC+8  
**Validation Performed By:** Grok 4.7
