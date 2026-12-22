# 任务 02 证明 - 内置工具、测试替身和 MCP 工具统一实现 Tool 契约

## 任务摘要

本任务把规格列出的全部内置工具改成 `ToolDefinition` / `make_tool()` 实现，并让 registry 只接受满足 Tool 契约的对象。测试替身和 MCP 包装工具本来就使用 `ToolDefinition`，因此继续满足同一契约。CLI 仍会把已连接的 MCP 工具加入 registry；网页回合继续只加载内置工具，并且不自动连接 MCP。

## 本任务证明了什么

- `create_default_tool_registry()` 装入的内置工具名与规格名单一致。
- MCP 包装工具仍能连接、注册并执行，名称仍为 `mcp__<server>__<tool>`。
- `create_subagent_tool_registry()` 与 `create_explore_tool_registry()` 的工具集合保持不变。
- CLI 列名命令输出包含规格列出的全部内置工具名。
- 网页仍只列出 MCP 配置、不自动连接，网页回合继续只加载内置工具。
- CLI 启动路径仍会把已连接的 MCP 工具加入 registry。

## 证据摘要

- `pytest tests/test_tool_contract.py -k builtin` 通过 1 个测试。
- `pytest tests/test_mcp.py` 通过 5 个测试。
- `pytest tests/test_task.py tests/test_explore.py` 通过 11 个测试。
- CLI 列名命令输出了规格中的 24 个内置工具名。
- 网页相关证明命令通过；另外完整运行了 `tests/test_web_turns.py` 和 `tests/test_web_server.py`。
- `pytest tests/test_tool_contract.py -k mcp_cli` 通过 1 个测试。
- 父任务 2.9 指定测试套件通过 42 个测试。
- 全量 `pytest` 通过 485 个测试。

## 证据：内置工具名单

**证明内容：** 默认 registry 装入的工具名与规格名单一致，且内置工具满足 Tool 契约。

**为何重要：** 这是父任务 2.0 对集中注册和内置工具转换的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py -k builtin -q
```

**结果摘要：** 1 个 builtin 测试通过。

```text
.                                                                        [100%]
1 passed, 6 deselected in 0.79s
```

## 证据：MCP 包装与执行

**证明内容：** MCP 工具仍能连接、包装并执行。

**为何重要：** MCP 包装工具必须继续实现同一 Tool 契约，并保持现有名称和执行行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_mcp.py -q
```

**结果摘要：** 5 个 MCP 测试全部通过。

```text
.....                                                                    [100%]
5 passed in 0.87s
```

## 证据：子代理和 explore 工具集合

**证明内容：** 子代理 registry 仍然排除 `task` / `explore`，explore registry 仍然只装入只读工具。

**为何重要：** 三个 registry 工厂的工具集合必须与重构前一致。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_task.py tests/test_explore.py -q
```

**结果摘要：** 11 个测试全部通过。

```text
...........                                                              [100%]
11 passed in 1.78s
```

## 证据：CLI 列出内置工具名

**证明内容：** 默认 registry 列出的工具名包含规格中的全部内置工具。

**为何重要：** 集中注册不能漏掉现有工具。

**命令：**

```powershell
.\.venv\Scripts\python.exe -c "from microcode.tools import create_default_tool_registry; print('\n'.join(tool.name for tool in create_default_tool_registry().list()))"
```

**结果摘要：** 输出包含规格列出的 24 个内置工具名。

```text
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
```

## 证据：网页不自动连接 MCP

**证明内容：** 网页 `/mcp` 仍只列出配置；网页回合和服务回归通过。

**为何重要：** 网页路径必须继续只加载内置工具，并且不自动连接 MCP。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_commands.py -k mcp tests/test_web_turns.py tests/test_web_server.py -q
```

**结果摘要：** 按任务文件给出的命令运行后通过。由于 pytest 的 `-k mcp` 会作用于整次会话，这次选出了 1 个测试。

```text
.                                                                        [100%]
1 passed, 15 deselected in 1.09s
```

为避免漏测网页回合和服务，另外完整运行了：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_commands.py -k mcp -q
.\.venv\Scripts\python.exe -m pytest tests/test_web_turns.py tests/test_web_server.py -q
```

**结果摘要：** MCP 列表测试通过；网页回合和服务共 7 个测试通过。

```text
.                                                                        [100%]
1 passed, 8 deselected in 1.20s
.......                                                                  [100%]
7 passed in 1.47s
```

## 证据：CLI 把 MCP 工具加入 registry

**证明内容：** 已连接的 MCP 工具满足 Tool 契约，并能加入默认 registry 后按 `mcp__fake__echo` 执行。

**为何重要：** CLI 启动后仍要把 `mcp.tools` 加入该次运行的 registry。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py -k mcp_cli -q
```

**结果摘要：** 1 个 mcp_cli 测试通过。

```text
.                                                                        [100%]
1 passed, 6 deselected in 0.85s
```

## 证据：父任务 2.9 测试套件

**证明内容：** 任务 2.9 列出的契约、MCP、子代理、网页和 LangChain 桥接测试全部通过。

**为何重要：** 这是父任务完成前必须跑过的指定套件。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py tests/test_mcp.py tests/test_task.py tests/test_explore.py tests/test_web_commands.py tests/test_web_turns.py tests/test_web_server.py tests/test_lc_tools.py -q
```

**结果摘要：** 42 个测试全部通过。

```text
..........................................                               [100%]
42 passed in 2.51s
```

## 证据：全量回归

**证明内容：** 内置工具改成 Tool 契约后，现有测试套件没有被破坏。

**为何重要：** 工具名、参数、成功/失败文案和审批行为必须保持不变。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 全量测试通过。

```text
485 passed in 81.07s (0:01:21)
```

## 审阅结论

任务 2.0 已经让内置工具、测试替身和 MCP 工具都通过同一 Tool 契约进入 registry。CLI 仍会加入 MCP 工具，网页仍不自动连接 MCP。统一超时和错误收口留给任务 3.0 和 4.0。
