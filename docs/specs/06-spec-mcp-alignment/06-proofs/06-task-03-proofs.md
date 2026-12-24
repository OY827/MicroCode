# 任务 03 证明 - 延迟加载、ToolSearch 和三个运行面

## 任务摘要

本任务让 MCP 工具默认延迟加载。刚连接时，模型工具列表不含 MCP schema，但含 `ToolSearch`；system prompt 列出未发现工具名。`ToolSearch` 支持 `select:` 和 10/5/3/1 评分，默认最多 5 条。搜索命中后，下一轮工具列表出现完整 schema。没有 MCP 时不注册 `ToolSearch`。网页服务启动时连接 MCP，`/mcp` 显示真实连接状态。已发现集合只留在当前进程。

## 本任务证明了什么

- 刚连接时，模型工具列表不含 MCP 工具 schema，但含 `ToolSearch`；system prompt 含未发现工具名。直接调用未发现名字失败，替身收不到 `tools/call`。
- `select:` 和关键词搜索能命中目标工具；关键词结果按 10/5/3/1 分制排序；默认最多 5 条。
- 搜索命中后，工具列表含该 MCP 工具的完整 schema，system prompt 不再把它列为未发现。
- 没有 MCP 服务器时，工具列表不含 `ToolSearch`。
- 网页服务启动后会连接本地 MCP 替身；`/mcp` 显示 `connected`。
- 规格 04 / 05 的 MCP deny、`read` 拦截、plan-only 和取消回归在新工具名下继续通过。
- `microcode/agent/loop.py` 仍使用原有 `for _ in range(max_steps)` 循环。网页仍是三栏，没有新增连接按钮。

## 证据摘要

- 任务 3.0 相关 pytest：7 passed。
- 任务清单列出的回归命令：52 passed。
- 全量 pytest：631 passed。

## 证据：延迟加载、搜索和网页连接

**证明内容：** 延迟加载、system prompt 名单、`ToolSearch` 搜索与发现、无 MCP 时不注册、已发现集合不落盘、网页启动连接。

**为何重要：** 这是任务 3.0 的主行为：工具很多时先按名字发现，再暴露 schema。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_mcp_alignment.py -q -k "deferred_loading or tool_search_select or search_hit_exposes or no_mcp_means or discovered_set or web_startup or plan_only_allows"
```

**结果摘要：** 7 个测试全部通过。

```text
.......                                                                  [100%]
7 passed, 18 deselected in 5.06s
```

## 证据：权限、plan-only 和取消回归

**证明内容：** 新工具名下，MCP deny、`read` 拦截、plan-only 和取消继续成立。回归用例会先 `ToolSearch` 再调用已发现工具。

**为何重要：** 延迟加载不能绕过规格 04 / 05 的拦截。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_mcp.py tests/test_plan_only.py tests/test_external_cancel.py -q
```

**结果摘要：** 52 个测试全部通过。

```text
....................................................                     [100%]
52 passed in 8.26s
```

## 证据：全量回归

**证明内容：** 任务 3.0 没有打断其余测试。

**为何重要：** 网页启动现在会连接 MCP，需要确认现有网页回合测试仍然通过。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 631 个测试全部通过。

```text
631 passed in 136.92s (0:02:16)
```

## 证据：循环结构和网页布局

**证明内容：** 本次没有改写 loop 循环结构，网页仍是三栏。

**为何重要：** 规格要求默认图路径和 loop 共用已连接工具，但不改 loop 循环，也不改网页布局。

**检查：**

- `microcode/agent/loop.py` 仍包含 `for _ in range(max_steps):`，工具执行仍走 `tools.execute(...)`。
- `web/src/App.jsx` 仍有 `tree-pane`、`editor-pane`、`chat-pane`，源码中没有 `connect_mcp`。
- 连接、管理、适配分别在 `mcp_client.py`、`mcp_manager.py`、`mcp_wrapper.py`。

## 审阅结论

任务 3.0 已完成延迟加载、`ToolSearch` 和三个运行面共用已连接工具。规格 06 的三个父任务都已实现，可以进入验证。
