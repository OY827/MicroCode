# 任务 03 证明 - 网页抓取、搜索和 MCP 的外部等待可取消

## 任务摘要

本任务让 `web_fetch`、`web_search` 和 MCP 工具调用在等待外部结果期间接受本轮取消。取消后停止继续等待，本轮以用户取消结束，晚到结果不得改写已经结束的本轮。现有超时数字、地址限制、审批、结果格式、失败文案和 MCP 连接边界保持不变。

## 本任务证明了什么

- `web_fetch` 替身等待尚未返回时取消，本轮以用户取消结束，晚到抓取结果不改写该轮。
- `web_search` 替身等待尚未返回时取消，本轮以用户取消结束，晚到搜索结果不改写该轮。
- MCP 替身调用尚未返回时取消，本轮以用户取消结束，晚到 MCP 结果不改写该轮。
- HTTP / MCP 超时仍返回现有失败文案，本轮可继续，且与取消可区分。
- 现有 `web_fetch`、`web_search`、MCP 连接和超时数字回归继续通过。
- MCP 仍只在 CLI 启动路径连接；网页继续只加载内置工具，不自动连接 MCP。

## 证据摘要

- `pytest tests/test_external_cancel.py` 通过 7 个测试。
- `-k mcp` 通过 3 个测试。
- 现有抓取、搜索、MCP 和超时回归 28 个测试通过。
- 任务 3.7 规定套件 35 个测试通过。

## 证据：HTTP 等待取消与晚到结果丢弃

**证明内容：** `web_fetch` 或 `web_search` 的替身外部等待尚未返回时发出取消，本轮以用户取消结束，且晚到结果不会改写该轮。

**为何重要：** 这是任务 3.0 对“外部 HTTP 等待可取消”的直接检查。用例使用本地替身，不依赖真实外网。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_external_cancel.py -q
```

**结果摘要：** 7 个外部等待取消测试全部通过。其中包含 `web_fetch` 与 `web_search` 的取消、超时区分，以及 MCP 取消和连接边界。

```text
.......                                                                  [100%]
7 passed in 4.98s
```

## 证据：MCP 等待取消与晚到结果丢弃

**证明内容：** MCP 替身调用尚未返回时发出取消，本轮以用户取消结束，且晚到结果不会改写该轮。

**为何重要：** 规格要求取消一次 MCP 调用后，不得把该次晚到结果再写回已经结束的本轮。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_external_cancel.py -k mcp -q
```

**结果摘要：** 3 个名称含 `mcp` 的测试通过。其中包括 MCP 取消、MCP 超时与取消可区分，以及网页不自动连接 MCP。

```text
...                                                                      [100%]
3 passed, 4 deselected in 4.88s
```

## 证据：现有超时、地址限制和 MCP 连接边界

**证明内容：** 现有 `web_fetch`、`web_search` 和 MCP 超时用例继续通过；现有地址限制和 MCP 连接测试继续通过。

**为何重要：** 取消没有替换超时，也没有放宽原有边界。超时数字仍为 `web_fetch` 20 秒、`web_search` 15 秒、MCP 60 秒。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py tests/test_tool_timeout.py -q
```

**结果摘要：** 28 个回归测试通过。

```text
............................                                             [100%]
28 passed in 4.76s
```

## 证据：任务 3.7 规定套件

**证明内容：** 任务列出的测试文件一起运行时全部通过。

**为何重要：** 这是父任务完成前的规定回归命令。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_external_cancel.py tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py tests/test_tool_timeout.py -q
```

**结果摘要：** 35 个测试全部通过。

```text
...................................                                      [100%]
35 passed in 8.58s
```

## 审阅结论

任务 3.0 已经让 `web_fetch`、`web_search` 和 MCP 的外部等待可取消。取消后本轮以用户取消结束，晚到结果不改写该轮。超时仍返回现有失败结果，并与取消可区分。现有地址限制、审批、结果格式和 MCP 只在 CLI 连接的边界保持不变。
