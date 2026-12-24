# 任务 01 证明 - 官方 SDK 连接、配置和传输

## 任务摘要

本任务把 MCP 连接改到官方 `mcp` SDK。运行时不再手写 JSON-RPC，也不再走 `content-length`。配置仍读 `.microcode/mcp.json`，stdio 和本机 Streamable HTTP 都能列出工具。`${VAR}` 会展开，stdio 子进程只拿到 SDK 最小环境和配置里的 `env`。无效配置会明确报错。单个服务器失败不影响其他服务器。断开后会先重连。CLI 启动后 `/mcp` 能看到已连接状态，进程退出后子进程关闭。

工具注册名这一步仍暂时保持 `mcp__fake__echo`，新名字留给任务 2.0。

## 本任务证明了什么

- 本地 stdio 替身能握手、列出工具，并且 `tools/call` 仍使用服务器上的原始工具名 `echo`。
- 配置 `url` 后，本机 HTTP 替身能连接并调用工具；测试只访问 `127.0.0.1`。
- `${VAR}` 能展开；未写入配置 `env` 的父进程变量不会进入 stdio 子进程；`protocol` 被忽略且不失败。
- 缺失配置视为没有服务器；无效 `mcp.json` 明确报错；`enabled: false` 不连接；坏服务器不阻断好服务器。
- 调用前断开的连接会先重连；重连失败作为工具错误返回。
- HTTP 跟随同一站点重定向；跨站点重定向失败。超时说明不含 stderr 尾部。
- CLI 在临时工作区启动 `--mock` 后，`/mcp` 显示 `fake` 已连接；进程退出后替身进程不在。

## 证据摘要

- `pytest tests/test_mcp.py -q`：6 passed。
- `pytest tests/test_mcp_alignment.py -q`：8 passed。
- 全量 `pytest -q`：614 passed。
- CLI `--mock --once --no-tui "/mcp"` 退出码 0，状态为 `fake  connected  tools=1  protocol=2024-11-05`，退出后 `SERVER_ALIVE=no`。

## 证据：stdio 握手和原始工具名

**证明内容：** 本地 stdio 替身能连接、列出工具，并用远程名 `echo` 完成调用。

**为何重要：** 这是任务 1.0 的主路径：官方 SDK 已经替换手写客户端。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_mcp.py -q
```

**结果摘要：** 6 个测试全部通过。

```text
......                                                                   [100%]
6 passed in 4.39s
```

## 证据：HTTP、环境、配置错误、重连和重定向

**证明内容：** 本机 HTTP、`${VAR}`、最小环境、无效配置、隔离失败、重连、同站/跨站重定向，以及超时说明不含 stderr。

**为何重要：** 这些是任务 1.0 相对旧 stdio 客户端新增的传输和配置行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_mcp_alignment.py -q
```

**结果摘要：** 8 个测试全部通过。HTTP 用例只连本机临时端口。

```text
........                                                                 [100%]
8 passed in 11.30s
```

覆盖的用例：

- `test_http_lists_tools_on_localhost`
- `test_http_same_origin_redirect_is_followed`
- `test_http_cross_origin_redirect_fails`
- `test_env_expansion_and_minimal_child_env`
- `test_missing_invalid_disabled_and_isolated_servers`
- `test_reconnect_before_call_and_reconnect_failure`
- `test_timeout_text_omits_stderr_tail`
- `test_neither_command_nor_url_is_error`

## 证据：CLI `/mcp` 与退出关闭

**证明内容：** 临时工作区放入 stdio 替身配置后，`--mock` 启动能显示已连接；进程退出后替身进程关闭。配置里故意留下 `protocol: content-length`，用来证明该字段被忽略。

**为何重要：** 规格要求 CLI 启动时连接、退出时关闭，并且 `/mcp` 继续作为查看入口。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd $tmp --mock --once --no-tui "/mcp"
```

**结果摘要：** 启动状态和 `/mcp` 都显示已连接。退出码 0。替身 pid 在退出后不存在。输出不含密钥。

```text
mcp:
fake  connected  tools=1  protocol=2024-11-05
config: using mock model
approval: prompt for writes and commands
ask_user: disabled (--once)
session: 20261224-074920
fake  connected  tools=1  protocol=2024-11-05
EXIT=0
SERVER_PID=43328
SERVER_ALIVE=no
```

## 证据：全量回归

**证明内容：** 任务 1.0 没有打断现有测试。

**为何重要：** 连接层替换后，旧的 MCP 审批、取消和超时用例仍要能跑通。注册名尚未改成 `mcp_fake_echo`。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 614 个测试全部通过。

```text
614 passed in 132.06s (0:02:12)
```

## 审阅结论

任务 1.0 已用官方 SDK 接通配置、stdio / HTTP、重连和关闭。本地替身和 CLI `/mcp` 都能证明连接可用，失败会留在该服务器状态里。下一步是任务 2.0：改成 `mcp_<server>_<tool>` 并补上参数校验和结果整理。
