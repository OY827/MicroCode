# 任务 04 证明 - 统一错误收口并保持现有对外行为

## 任务摘要

本任务把未捕获异常和执行层超时收成该次工具的失败结果，并让默认回合继续。`KeyboardInterrupt` 仍按现有方式结束本轮。`ToolResult` 仍只有 `ok` 和 `output`。现有工具名、参数、成功/失败文案、审批、路径限制、只读并行，以及 `edit_file` / `patch_file` 的分工保持不变。

## 本任务证明了什么

- 未捕获异常经 `registry.execute()` 和图执行路径后都得到 `ok=false`，且回合可以继续。
- 用户中断仍结束本轮，不会被改写成普通工具错误。
- 现有工具名、参数、成功/失败文案、审批、快捷命令和只读并行保持不变。
- `edit_file` 仍是单段替换，`patch_file` 仍承担多段替换。
- 缺失文件的 `read_file` 仍返回原来的失败文案。
- 全量测试通过，且 `pyproject.toml` 的依赖没有变化。

## 证据摘要

- `pytest tests/test_tool_errors.py` 通过 7 个测试。
- `pytest tests/test_tool_errors.py -k interrupt` 通过 2 个测试。
- 现有工具、审批、命令防护、快捷命令和图路径回归通过 68 个测试。
- `edit_file` / `patch_file` 相关测试通过 8 个测试。
- CLI 失败文案命令第一行是 `False`，第二行仍是原来的文件不存在说明。
- 父任务 4.10 指定测试套件通过 75 个测试。
- 全量 `pytest` 通过 502 个测试。
- `pyproject.toml` 相对当前提交没有改动。

## 证据：未捕获异常收口

**证明内容：** 会抛出未捕获异常的替身工具，经 `registry.execute()`、图路径和 loop 路径后都得到失败结果，并且回合继续给出后续回答。

**为何重要：** 这是父任务 4.0 对错误收口的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_errors.py -q
```

**结果摘要：** 7 个错误收口测试全部通过。

```text
.......                                                                  [100%]
7 passed in 1.84s
```

## 证据：用户中断不被改写

**证明内容：** 工具执行中的 `KeyboardInterrupt` 仍结束本轮，`registry.execute()` 也不会把它改写成普通工具错误。

**为何重要：** 中断必须保持现有结束本轮的行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_errors.py -k interrupt -q
```

**结果摘要：** 2 个 interrupt 测试全部通过。

```text
..                                                                       [100%]
2 passed, 5 deselected in 0.94s
```

## 证据：现有对外行为保持不变

**证明内容：** 现有工具文案、审批、命令防护、快捷命令和只读并行测试继续通过。

**为何重要：** 这次重构不能改变已经对外暴露的工具行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tools.py tests/test_permissions.py tests/test_command_guard.py tests/test_shortcuts.py tests/test_lc_graph.py -q
```

**结果摘要：** 68 个回归测试全部通过。

```text
....................................................................     [100%]
68 passed in 4.23s
```

## 证据：edit_file 与 patch_file 分工不变

**证明内容：** `edit_file` 仍只做单段替换，`patch_file` 仍承担同一文件的多段替换。

**为何重要：** 规格明确保持两者现有分工。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tools.py -k "edit_file or patch_file" -q
```

**结果摘要：** 8 个相关测试全部通过。

```text
........                                                                 [100%]
8 passed, 19 deselected in 1.17s
```

## 证据：既有失败文案未被改写

**证明内容：** 读取不存在的文件时，`read_file` 仍返回原来的失败结果。

**为何重要：** 错误收口不能改写既有失败文案。

**命令：**

```powershell
.\.venv\Scripts\python.exe -c "from microcode.tools import create_default_tool_registry; from microcode.tools.registry import ToolContext; r = create_default_tool_registry().execute('read_file', {'path': 'missing-no-such.txt'}, ToolContext(cwd='.')); print(r.ok); print(r.output)"
```

**结果摘要：** 第一行是 `False`，第二行仍包含原来的文件不存在说明。

```text
False
[Errno 2] No such file or directory: 'D:\Projects\MicroCode\missing-no-such.txt'
```

## 证据：父任务 4.10 测试套件

**证明内容：** 错误收口测试和现有工具回归套件全部通过。

**为何重要：** 这是父任务完成前必须跑过的指定套件。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_errors.py tests/test_tools.py tests/test_permissions.py tests/test_command_guard.py tests/test_shortcuts.py tests/test_lc_graph.py -q
```

**结果摘要：** 75 个测试全部通过。

```text
75 passed in 5.20s
```

## 证据：全量回归与依赖不变

**证明内容：** 加入错误收口后，现有测试套件没有被破坏，也没有新增第三方依赖。

**为何重要：** 父任务完成要求全量测试通过，且依赖与重构前一致。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
git diff -- pyproject.toml
```

**结果摘要：** 全量测试通过；`pyproject.toml` 没有 diff。当前依赖仍是 `langchain-core`、`langgraph`、`langchain-openai`、`langchain-anthropic`、`langgraph-checkpoint-sqlite`，开发依赖仍是 `pytest>=8.0.0`。

```text
502 passed in 120.30s (0:02:00)
```

## 审阅结论

任务 4.0 已经把未捕获异常和执行层超时收成该次工具的失败结果，并保持现有对外行为。四个父任务都已完成，下一步是按规格做实现验证。
