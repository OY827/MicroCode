# 任务 04 证明 - MCP 调用走同一套规则、模式和审批

## 任务摘要

本任务让已连接的 MCP 工具在真正 `call_tool` 之前，先走与内置工具相同的 `ToolContext.approve()`。工具名保持 `mcp__<server>__<tool>`。规则匹配该调用参数的稳定单行 JSON。deny、`read` 模式和用户拒绝都不会发出这次 MCP 调用。没有审批回调时，现有连接测试仍可在规则和模式之后执行。网页继续不自动连接 MCP。拒绝说明只包含工具名，不包含调用参数。

## 本任务证明了什么

- 本地 deny 命中 `mcp__fake__echo(*)` 时，替身没有收到调用，本轮继续。
- 没有规则时，MCP 调用进入审批；用户拒绝后替身没有收到调用，本轮继续。
- 拒绝说明和审批摘要不包含替身参数里的占位密钥。
- `*` 可以匹配任意参数文本。
- 现有 MCP 连接测试继续通过。
- 项目级 `.microcode/permissions.yaml` 不被忽略，本地级 `.microcode/permissions.local.yaml` 仍被忽略。

## 证据摘要

- `mcp_deny` 通过 1 个测试。
- `mcp_reject` 通过 1 个测试。
- `tests/test_mcp.py` 通过 5 个测试。
- 任务 4.0 列出的权限和 MCP 套件 46 个测试通过。
- 任务 4.6 规定套件 88 个测试通过。
- `git check-ignore` 显示项目级规则文件未被忽略，本地级规则文件仍被忽略。

## 证据：本地 deny 拦住 MCP 调用

**证明内容：** 本地 deny 命中时，MCP 替身收不到调用，本轮继续。

**为何重要：** MCP 不能绕过分层规则。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k mcp_deny -q
```

**结果摘要：** `mcp_deny` 用例通过。测试断言替身没有写出 `mcp-called.txt`，模型收到失败结果后给出后续回复。

```text
.                                                                        [100%]
1 passed, 15 deselected in 1.09s
```

## 证据：无规则时拒绝 MCP 调用

**证明内容：** 没有规则时 MCP 调用进入审批；用户拒绝后替身收不到调用。

**为何重要：** 这是任务 4.0 对人工确认路径的直接检查。失败说明也不能带出参数里的占位密钥。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k mcp_reject -q
```

**结果摘要：** `mcp_reject` 用例通过。审批摘要是 `Call MCP tool mcp__fake__echo?`，拒绝后没有 `mcp-called.txt`，回合继续，消息里没有占位密钥。

```text
.                                                                        [100%]
1 passed, 15 deselected in 1.08s
```

## 证据：现有 MCP 连接边界

**证明内容：** 现有 MCP 连接测试继续通过。

**为何重要：** 纳入审批后，连接、列工具和执行回声仍按原边界工作。没有审批回调时，规则和模式之后仍可执行。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_mcp.py -q
```

**结果摘要：** 5 个现有 MCP 测试通过。

```text
.....                                                                    [100%]
5 passed in 1.14s
```

## 证据：权限、黑名单和 MCP 回归

**证明内容：** 新 MCP 审批和现有权限、黑名单、连接测试一起通过。

**为何重要：** 确认 MCP 纳入审批没有带偏前三个父任务。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_command_guard.py tests/test_mcp.py -q
```

**结果摘要：** 46 个测试全部通过。

```text
..............................................                           [100%]
46 passed in 2.16s
```

## 证据：项目级规则可提交，本地级规则仍忽略

**证明内容：** `.microcode/permissions.yaml` 不被忽略，`.microcode/permissions.local.yaml` 仍被忽略。

**为何重要：** 团队规则可以进仓库，本机始终允许不能被提交。

**命令：**

```powershell
git check-ignore .microcode/permissions.yaml
git check-ignore -v .microcode/permissions.yaml
git check-ignore -v .microcode/permissions.local.yaml
```

**结果摘要：** 不带 `-v` 时，项目级文件退出码为 1，表示未被忽略。带 `-v` 时打印例外规则 `!.microcode/permissions.yaml`。本地级文件命中 `.microcode/*`，退出码为 0，表示仍被忽略。

```text
plain permissions.yaml exit: 1
.gitignore:11:!.microcode/permissions.yaml	.microcode/permissions.yaml
.gitignore:10:.microcode/*	.microcode/permissions.local.yaml
plain permissions.local.yaml exit: 0
```

## 证据：任务 4.6 回归套件

**证明内容：** MCP 审批、权限、黑名单、工具和 git 回归一起通过。

**为何重要：** 这是任务 4.6 规定的收尾套件。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_command_guard.py tests/test_mcp.py tests/test_tools.py tests/test_git.py -q
```

**结果摘要：** 88 个测试全部通过。

```text
........................................................................ [ 81%]
................                                                         [100%]
88 passed in 8.21s
```

## 审阅结论

任务 4.0 已经把 MCP 调用纳入同一套规则、模式和审批。deny 和用户拒绝都不会把调用发给替身，拒绝说明不含参数，现有连接边界保持不变。规格 04 的四个父任务都已完成，可以进入验证。
