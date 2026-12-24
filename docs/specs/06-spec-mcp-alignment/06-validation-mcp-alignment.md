# 06-validation-mcp-alignment.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。三个演示单元的功能需求本次全部复核通过。任务清单中的证明命令可复跑。规格 06 新增的核心实现都能映射到官方 SDK 连接、工具适配或延迟加载。
- **关键指标：**
  - 功能需求已验证：34/34（100%）
  - 证明材料可用：任务清单中的证明命令本次全部复跑通过；部分计数因后续任务追加用例而高于旧证明
  - 变更文件与预期：规格 06 的核心改动在 `mcp.py`、`mcp_client.py`、`mcp_manager.py`、`mcp_wrapper.py`、`mcp_catalog.py`、`tool_search.py`、`registry.py`、`prompt.py`、`main.py`、`server/app.py` 和 `server/turns.py`；工作区里同时还有规格 04 / 05 的未提交改动

本次验证在提交 `c4448f8` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI `/mcp`、网页启动后的搜索与调用，以及全量 `pytest`。连接改由官方 `mcp` SDK 2.4.1 完成。工具注册名为 `mcp_<server>_<tool>`。未搜索前模型看不到 MCP schema。网页服务启动时连接 MCP。规格 04 / 05 的 deny、`read`、审批和 plan-only 继续生效。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 官方 SDK 完成 initialize、tools/list、tools/call；不再手写 JSON-RPC 或 content-length | Verified | `mcp_client.py` 使用 `ClientSession`、`stdio_client`、`streamable_http_client`；`microcode/` 中无 `content-length` / `jsonrpc`；`pyproject.toml` 含 `mcp`；已安装 2.4.1 |
| FR-2 连接、管理、适配分成三层 | Verified | `mcp_client.py` 只管单连接；`mcp_manager.py` 管多服务器；`mcp_wrapper.py` 负责注册名、校验和结果整理 |
| FR-3 配置仍为 `.microcode/mcp.json` 的 `mcpServers`；`enabled: false` 为 disabled | Verified | `load_mcp_servers()`；`test_missing_invalid_disabled_and_isolated_servers` |
| FR-4 有 `command` 走 stdio；无 `command` 但有 `url` 走 HTTP；两者都没有则 error | Verified | `McpClient._open_transport`；`test_http_lists_tools_on_localhost`；`test_neither_command_nor_url_is_error` |
| FR-5 `${VAR}` 展开；找不到变量时保留原文 | Verified | `expand_vars()`；独立检查 `${MISSING_SPEC06_VAR}` 保持原文；`test_env_expansion_and_minimal_child_env` |
| FR-6 stdio 子进程只用 SDK 最小环境加配置 `env` | Verified | `StdioServerParameters(..., env=env or None)`；父进程变量 `MICROCODE_MCP_PARENT_ONLY` 不进入子进程 |
| FR-7 忽略 `protocol`；stdio 使用换行 JSON | Verified | 配置读取不检查 `protocol`；CLI 配置故意写入 `content-length` 仍连接成功；假服务器按换行读写 |
| FR-8 缺失配置视为没有服务器；无效配置明确报错 | Verified | `test_load_mcp_servers_missing`；无效 JSON 抛出 `McpConfigError`，状态不再显示成没有服务器 |
| FR-9 HTTP 使用 `url` 和已展开 `headers`；只跟随同一站点重定向；不做 OAuth | Verified | SDK `stream_within_origin`；`test_http_same_origin_redirect_is_followed`；`test_http_cross_origin_redirect_fails`；运行时代码无 OAuth |
| FR-10 可判断存活；调用前重连；失败返回错误；按名获取时重建 | Verified | `is_alive()`、`reconnect()`、`McpManager.get_client()`；`test_reconnect_before_call_and_reconnect_failure` |
| FR-11 启动时逐个连接；一个失败不影响其他服务器 | Verified | `connect_mcp()` 逐个捕获异常；坏服务器与 `fake` 同时配置时后者仍为 connected |
| FR-12 CLI、TUI、网页启动时连接，退出时关闭；关闭失败只记日志 | Verified | `main.py` 在 `finally` 中 `mcp.close()`；TUI 使用同一批已连接工具；网页 lifespan 连接并关闭；`McpManager._close_one` 记录日志 |
| FR-13 stdio stderr 丢弃；超时说明不依赖 stderr 尾部 | Verified | `errlog=os.devnull`；`test_timeout_text_omits_stderr_tail` |
| FR-14 `/mcp` 显示真实状态；网页不再写“未连接” | Verified | CLI `/mcp` 显示 `fake  connected`；网页 `/mcp` 含 `connected`，不含 `not connected in web` |
| FR-15 注册名 `mcp_<server>_<tool>`；调用服务器仍用原始工具名 | Verified | `wrapped_tool_name()`；`test_registered_name_uses_single_underscores`；`test_connect_ignores_protocol_and_uses_remote_name` |
| FR-16 `inputSchema` 交给模型；缺少 schema 时用宽松 object | Verified | `tool_schema()`；`LOOSE_OBJECT_SCHEMA` |
| FR-17 调用前按 schema 校验；失败不发 `tools/call` | Verified | `validate_mcp_arguments()`；`test_missing_required_argument_does_not_call_server` |
| FR-18 文本、图片、嵌入资源、空结果按约定整理；`isError` 为失败 | Verified | `format_mcp_result()`；`test_result_formats_text_image_resource_and_empty` |
| FR-19 MCP 继续走规则、模式和审批；白名单不自动放行；`read`、deny、用户拒绝阻止调用 | Verified | `wrap_mcp_tool()` 先 `approve()`；白名单只作用于 `run_command`；`test_ask_reject_hides_arguments_and_whitelist_does_not_allow`；`test_mcp_read_mode_blocks_call`；`test_legacy_deny_alias_blocks_new_tool_name` |
| FR-20 旧名 `mcp__...` 视为新名字别名；始终允许只写新名字 | Verified | `canonical_mcp_rule_tool()`；`test_always_allow_writes_new_tool_name` |
| FR-21 审批摘要和拒绝说明不含参数和密钥 | Verified | 摘要为 `Call MCP tool mcp_fake_echo?`；拒绝结果不含调用参数 |
| FR-22 取消丢弃晚到结果；超时不当成取消；超时同时识别 `mcp_` 和 `mcp__` | Verified | `test_cancel_drops_late_mcp_result`；`test_timeout_is_not_cancel`；`execution_timeout_seconds()` |
| FR-23 plan-only 仍拦截 MCP 的 `tools/call` | Verified | `test_plan_only_blocks_mcp_call`；MCP 工具不在 `READ_ONLY_TOOLS` |
| FR-24 MCP 工具默认延迟加载，不进入每轮工具列表 | Verified | `ToolRegistry.list()` 隐藏未发现工具；`langchain.py` 用 `tools.list()` 绑定模型工具；`test_deferred_loading_hides_mcp_schema_until_search` |
| FR-25 system prompt 列出未发现工具名；没有未发现工具时不追加 | Verified | `build_system_prompt(..., tools=)`；搜索命中后 prompt 不再列出该名字 |
| FR-26 有 MCP 工具时注册 `ToolSearch`；没有则不注册 | Verified | `attach_mcp_tools()`；`test_no_mcp_means_no_tool_search` |
| FR-27 `ToolSearch` 不延迟加载；只搜已取回的名字和描述；不调用 MCP，不走 MCP 审批 | Verified | `ToolSearch` 始终可见；搜索后 `mcp-called.txt` 不存在 |
| FR-28 `ToolSearch` 为只读；plan-only 仍可搜索 | Verified | `READ_ONLY_TOOLS` 含 `ToolSearch`；`test_plan_only_allows_tool_search` |
| FR-29 `select:` 精确查找；否则按 10/5/3/1 评分并降序 | Verified | `McpCatalog.search()`；`test_tool_search_select_and_keyword_scoring`；独立检查默认最多 5 条 |
| FR-30 命中后标为已发现；下一轮出现完整 schema；prompt 不再列为未发现 | Verified | `test_search_hit_exposes_schema_on_next_list` |
| FR-31 已发现集合只在当前进程保持；不写入会话文件 | Verified | `test_discovered_set_is_not_written_to_session`；新的 `connect_mcp()` 发现集为空 |
| FR-32 默认图路径、CLI、TUI、网页共用已连接工具；loop 循环结构不改 | Verified | CLI / TUI 走 `main.py` 的 `attach_mcp_tools`；网页回合同样 attach；`loop.py` 相对 HEAD 无 diff，仍为 `for _ in range(max_steps)` |
| FR-33 网页启动时连接；网页回合可搜索并调用；不新增连接按钮 | Verified | `test_web_startup_connects_local_mcp`；独立检查网页进程内 `ToolSearch` 后调用得到 `echo:web`；`App.jsx` 无 `connect_mcp` |
| FR-34 拒绝、校验失败、重连失败作为工具失败返回，本轮继续 | Verified | `test_reject_continues_turn`；校验失败和重连失败都返回 `ToolResult(ok=False)` |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、`connect_mcp` 入口、`ToolContext.approve()` 和现有工具表。连接、管理、适配分文件 |
| 测试模式 | Verified | 新测试在 `tests/test_mcp_alignment.py`；stdio / HTTP 都用本地替身；用户级目录用 `MICROCODE_HOME`；不访问外网 |
| 质量门 | Verified | 全量 `pytest`：631 passed。任务写明本次不改网页前端布局，不要求 `npm run build` |
| 文档 | Verified | 规格、任务、审计、三份证明和本验证报告都在 `docs/specs/06-spec-mcp-alignment/`。`README.md` 仍只写 MCP（stdio），任务假设已记录以规格 06 为准 |
| 依赖 | Verified | `pyproject.toml` 新增官方 `mcp`。HTTP 使用 SDK 的 `httpx2`。`PyYAML` 来自规格 04 |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_mcp.py -q` | Verified | 6 passed |
| 1.0 | HTTP、`${VAR}`、无效配置、重连、重定向 | Verified | `pytest tests/test_mcp_alignment.py -q`：25 passed。任务 1.0 当时是 8 passed；任务 2.0 / 3.0 追加了用例 |
| 1.0 | CLI `/mcp` 显示已连接，退出后关闭 | Verified | 临时工作区会话 `20261224-082419`，退出码 0，状态 `fake  connected  tools=1  protocol=2024-11-05`，`SERVER_ALIVE=no` |
| 2.0 | 新名字、必填校验、四类结果、旧 deny 别名、审批、取消、plan-only | Verified | `-k "registered_name or missing_required or ..."`：10 passed, 15 deselected。旧证明是 10 passed, 14 deselected |
| 2.0 | MCP、权限、取消、超时、契约回归 | Verified | 120 passed。旧证明是 113 passed；多出的是任务 3.0 追加用例 |
| 2.0 | 全量 pytest（任务 2.0 当时） | Verified | 本次以最终全量 631 passed 为准 |
| 3.0 | 延迟加载、`ToolSearch`、无 MCP 不注册、发现集不落盘、网页启动连接 | Verified | 7 passed, 18 deselected |
| 3.0 | 权限、plan-only、取消回归 | Verified | 52 passed |
| 3.0 | `loop.py` 循环结构和网页三栏 | Verified | `loop.py` 无 diff；网页仍有 `tree-pane`、`editor-pane`、`chat-pane` |
| 3.0 | 全量 pytest | Verified | 631 passed in 137.89s |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| MEDIUM | 规格 06 的实现、证明和本验证报告都还在工作区，没有对应的实现提交。HEAD 仍是 `c4448f8`。 | 提交历史暂时对不上三个父任务。 | 需要入库时再按任务提交；本次功能复核不受影响。 |
| MEDIUM | 任务 1.0 和 2.0 的部分证明计数小于本次复跑。原因是后续任务向 `tests/test_mcp_alignment.py` 追加了用例。这些命令本次仍然通过。 | 旧证明数字和当前套件对不上。 | 审阅时以本次验证报告的计数为准。 |
| LOW | 工作区同时包含规格 04 / 05 的未提交源码和文档。它们已经在对应规格验证中映射过，不是规格 06 新引入的无关功能。 | 三个规格的 diff 叠在同一工作区。 | 入库时分开提交规格 04、05、06。 |
| LOW | `README.md` 仍写 MCP（stdio）。任务假设已记录以规格 06 为准。 | 仓库说明和当前 HTTP 能力不完全一致。 | 如需文档一致，可另开说明更新。 |
| LOW | 规划期 Relevant Files 没有单列 `mcp_catalog.py` 和 `tool_search.py`。这两个文件分别实现已发现集合和 `ToolSearch`，任务 3.1 / 3.3 已写明对应行为。 | 文件清单比实现少两项，需求仍可核对。 | 审阅时按本报告的文件映射查看。 |
| LOW | 工作区仍有未跟踪的 `.cursor/`、`evaluation/reports/`，以及测试替身留下的 `mcp-server.pid`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 06。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 06 的核心改动都能映射到本规格任务，不构成 GATE D1。覆盖矩阵没有 Unknown。证明文件中没有发现真实密钥、令牌或密码。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`c4448f8`  
对照基线：`c4448f8`  
工作区：规格 04、05、06 的实现、证明和本验证报告尚未提交。

规格 06 没有新的实现提交。本次按工作区相对 `c4448f8` 的改动做映射，并把规格 04 / 05 已验证的文件和规格 06 新增文件分开记录。

### 规格 06 直接改动的文件

核心实现：

```text
pyproject.toml
microcode/workspace/mcp.py
microcode/workspace/mcp_client.py
microcode/workspace/mcp_manager.py
microcode/workspace/mcp_wrapper.py
microcode/workspace/mcp_catalog.py
microcode/tools/tool_search.py
microcode/tools/registry.py
microcode/tools/task.py
microcode/agent/prompt.py
microcode/app/main.py
microcode/app/repl.py
microcode/server/app.py
microcode/server/turns.py
microcode/session/permissions.py
```

`pyproject.toml`、`main.py`、`repl.py`、`turns.py`、`permissions.py` 和 `registry.py` 里同时有规格 04 / 05 的改动。规格 06 在这些文件上增加了 `mcp` 依赖、启动连接、prompt 名单、网页连接和旧名级别名。

本规格测试与支持文件：

```text
tests/fake_mcp_server.py
tests/fake_mcp_http_server.py
tests/test_mcp.py
tests/test_mcp_alignment.py
tests/test_permission_rules.py
tests/test_permission_alignment.py
tests/test_external_cancel.py
tests/test_web_async_turns.py
tests/test_tool_timeout.py
tests/test_tool_contract.py
tests/test_plan_only.py
docs/mcp-alignment-checklist.md
docs/specs/06-spec-mcp-alignment/**
```

Relevant Files 中保持规格 06 语义、且本次回归仍通过的文件：

```text
microcode/agent/graph.py
microcode/agent/loop.py
microcode/tools/__init__.py
web/src/App.jsx
```

`microcode/agent/loop.py`、`microcode/agent/graph.py` 相对 `c4448f8` 无 diff。`web/src/App.jsx` 相对 HEAD 只有规格 04 的 Session 按钮，规格 06 没有改布局。

### 独立复跑的证明命令

```text
pytest tests/test_mcp.py -q
6 passed in 2.22s

pytest tests/test_mcp_alignment.py -q
25 passed in 16.59s

pytest tests/test_mcp_alignment.py -q -k "registered_name or missing_required or result_formats or legacy_deny or ask_reject or always_allow or reject_continues or cancel_drops or timeout_is_not or plan_only_blocks"
10 passed, 15 deselected in 8.13s

pytest tests/test_mcp.py tests/test_permission_rules.py tests/test_permissions.py tests/test_plan_only.py tests/test_external_cancel.py tests/test_permission_alignment.py tests/test_tool_timeout.py tests/test_tool_contract.py tests/test_mcp_alignment.py -q
120 passed in 30.38s

pytest tests/test_mcp_alignment.py -q -k "deferred_loading or tool_search_select or search_hit_exposes or no_mcp_means or discovered_set or web_startup or plan_only_allows"
7 passed, 18 deselected in 3.20s

pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_mcp.py tests/test_plan_only.py tests/test_external_cancel.py -q
52 passed in 7.94s

pytest tests/test_permission_alignment.py -q -k "mcp"
2 passed, 24 deselected in 2.23s

pytest -q
631 passed in 137.89s (0:02:17)
```

独立检查：

```text
mcp SDK 2.4.1
expand_vars("${MISSING_SPEC06_VAR}") => ${MISSING_SPEC06_VAR}
mcp_client.py / mcp_manager.py / mcp_wrapper.py 都存在
catalog.search("echo") 默认 5 条
loop.py 含 for _ in range(max_steps):
App.jsx 含 tree-pane、editor-pane、chat-pane，不含 connect_mcp
```

CLI：

```text
$env:MICROCODE_HOME = "<temp>\user-home"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/mcp"
mcp:
fake  connected  tools=1  protocol=2024-11-05
EXIT=0
SERVER_PID=36648
SERVER_ALIVE=no
HAS_SECRET=False
```

网页进程内搜索和调用：

```text
WEB_STATUS connected
WEB_MCP_TEXT fake  connected  tools=1  protocol=2024-11-05
WEB_HAS_TOOLSEARCH True
WEB_HIDES_MCP True
WEB_SEARCH_OK True
WEB_DISCOVERED True
WEB_CALL_OK True
WEB_CALL_OUT echo:web
WEB_CALLED_FILE True
```

### 文件检查

- 三个父任务均为 `[x]`。
- 三份证明文件都存在，并且先写结论再给命令输出。
- 运行时代码使用官方 SDK，不再手写 JSON-RPC。
- 证明文件中未发现 API key、token 或 password。
- 临时目录和 `MICROCODE_HOME` 都指向系统临时路径。
- `.microcode/mcp.json` 仍在禁写名单中。

**验证完成时间：** 2026-12-24 4:27 PM UTC+8  
**验证执行者：** Grok 4.7
