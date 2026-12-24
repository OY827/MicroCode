# 任务 02 证明 - 新名字、校验、结果整理和审批

## 任务摘要

本任务把 MCP 工具注册名改成 `mcp_<server>_<tool>`。调用服务器时仍用原始工具名。调用前按 schema 校验必填项和类型；失败时不发 `tools/call`。返回内容按文本、图片、嵌入资源和空结果整理。审批、deny、`read`、白名单和 plan-only 仍按规格 04 / 05 生效。旧规则名 `mcp__fake__echo` 继续能拦住新工具名。始终允许只写入新名字。

## 本任务证明了什么

- 连接本地替身后，注册名是 `mcp_fake_echo`，工具表中不再出现 `mcp__fake__echo`。
- 缺少必填参数时，替身收不到 `tools/call`。
- 文本、图片、嵌入资源和空结果分别得到约定字符串。
- 本地 deny 写成 `mcp__fake__echo(*)` 时，新工具仍被拒绝。
- `ask` 下无规则时进入审批；用户拒绝后替身收不到调用；拒绝说明不含参数。白名单文本不能自动放行 MCP。始终允许写入新名字。
- 取消进行中的 MCP 调用后，晚到结果不进入会话；超时仍不当成取消。
- plan-only 打开后，MCP 的 `tools/call` 仍被拦截。拒绝后本轮继续。

## 证据摘要

- 任务 2.0 相关 pytest：10 passed。
- 权限、取消、超时、契约和 plan-only 回归：113 passed。
- 全量 pytest：624 passed。

## 证据：新名字、校验、结果、别名和审批

**证明内容：** 新注册名、必填校验、四类结果、旧 deny 别名、审批拒绝、白名单、始终允许、取消、超时和 plan-only。

**为何重要：** 这是任务 2.0 的主行为：工具按文档命名，同时旧审批不能被绕过。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_mcp_alignment.py -q -k "registered_name or missing_required or result_formats or legacy_deny or ask_reject or always_allow or reject_continues or cancel_drops or timeout_is_not or plan_only_blocks"
```

**结果摘要：** 10 个测试全部通过。

```text
..........                                                               [100%]
10 passed, 14 deselected in 9.52s
```

## 证据：现有 MCP 审批和取消回归

**证明内容：** 改名后，规格 04 / 05 的 MCP deny、拒绝、取消、超时和工具契约继续成立。旧 deny 规则仍写在 `mcp__fake__echo(*)`。

**为何重要：** 新名字不能让旧规则失效，也不能改变取消和超时语义。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_mcp.py tests/test_permission_rules.py tests/test_permissions.py tests/test_plan_only.py tests/test_external_cancel.py tests/test_permission_alignment.py tests/test_tool_timeout.py tests/test_tool_contract.py tests/test_mcp_alignment.py -q
```

**结果摘要：** 113 个测试全部通过。

```text
113 passed in 29.12s
```

## 证据：全量回归

**证明内容：** 任务 2.0 没有打断其余测试。

**为何重要：** 权限规则读取现在会把旧 MCP 名映射到新名字，需要确认没有误伤其他规则。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 624 个测试全部通过。

```text
624 passed in 172.76s (0:02:52)
```

## 审阅结论

任务 2.0 已按新名字适配 MCP 工具，并补上参数校验和结果整理。旧 `mcp__...` deny 仍有效，审批摘要和拒绝说明不含参数。下一步是任务 3.0：延迟加载、`ToolSearch`，以及网页启动时连接 MCP。
