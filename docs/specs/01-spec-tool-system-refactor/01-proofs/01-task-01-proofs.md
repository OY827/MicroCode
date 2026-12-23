# 任务 01 证明 - 统一 Tool 契约与 registry 注册门槛

## 任务摘要

本任务增加统一的 Tool 契约，并让 `ToolRegistry` 拒绝不满足该契约的对象。现有 LangChain 内置工具仍通过临时适配器注册，这样后续转换完成前，当前测试套件不会被打断。

## 本任务证明了什么

- 工具能够提供 `name`、说明、参数 schema，以及返回 `ToolResult` 的 `run()`。
- `ToolResult` 仍然只有 `ok` 和 `output`。
- registry 能够按名称注册、查找和列出工具。
- 不满足契约的对象会被拒绝，且不会出现在查找结果中。
- 未注册的工具名仍然返回 `Unknown tool: <name>`。

## 证据摘要

- `pytest tests/test_tool_contract.py` 通过 5 个测试。
- `pytest tests/test_tool_contract.py -k registry` 通过 2 个测试。
- 未知工具名证明命令通过 3 个测试。
- 全量 `pytest` 通过 483 个测试。

## 证据：Tool 契约测试

**证明内容：** 新建的契约测试覆盖字段、注册、拒绝非法对象和未知工具名。

**为何重要：** 这是父任务 1.0 的直接自动化检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py -q
```

**结果摘要：** 5 个契约测试全部通过。

```text
.....                                                                    [100%]
5 passed in 0.92s
```

## 证据：registry 契约测试

**证明内容：** registry 能注册、查找、列出工具，并拒绝非法对象。

**为何重要：** 父任务 1.0 要求 registry 只接受满足 Tool 契约的对象。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py -k registry -q
```

**结果摘要：** 2 个 registry 测试全部通过。

```text
..                                                                       [100%]
2 passed, 3 deselected in 0.93s
```

## 证据：未知工具名

**证明内容：** 未注册工具名在现有 loop/graph 路径和新契约测试中，仍然返回包含 `Unknown tool:` 的结果。

**为何重要：** 调用方必须保持现有的未知工具行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_loop.py tests/test_lc_graph.py tests/test_tool_contract.py -k unknown -q
```

**结果摘要：** 选出的 3 个未知工具测试全部通过。

```text
...                                                                      [100%]
3 passed, 21 deselected in 0.99s
```

## 证据：全量回归

**证明内容：** 加入契约和注册门槛后，现有测试套件没有被破坏。

**为何重要：** 父任务完成要求仓库测试命令通过。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 全量测试通过。

```text
483 passed in 112.70s (0:01:52)
```

## 审阅结论

任务 1.0 已经具备 Tool 契约、registry 注册门槛，以及通过的证明测试。内置 LangChain 工具仍通过临时适配器注册，直到任务 2.0 完成转换。
