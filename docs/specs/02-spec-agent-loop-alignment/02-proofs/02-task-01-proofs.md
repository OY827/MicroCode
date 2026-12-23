# 任务 01 证明 - 默认图路径统一事件与终止原因

## 任务摘要

本任务让默认图路径在保持 ReAct 循环的同时，向外发出统一事件，并在每轮结束时给出可区分的终止原因。CLI、TUI 和网页都能消费这些事件。`MICROCODE_AGENT_ENGINE=loop` 的旧循环行为保持不变。

## 本任务证明了什么

- 无工具调用时本轮结束；有工具调用时先回填结果，再请求模型。
- 工具仍等完整响应和完整参数后才执行。
- 一轮脚本模型能收到用户消息、模型文本、工具开始、工具结果和最终回复。
- 有 thinking 时发出 thinking 事件；没有 thinking 时不发；回放用的 thinking 内容不被改写。
- 无工具调用、供应商结束原因、最大轮数、取消、出错都能区分。供应商没有结束原因字段时，仍按无工具调用结束。
- 网页 SSE 和 TUI 能看到对应过程。
- CLI `--mock` 能看到工具过程和最终回复。
- 现有 loop / 图路径回归继续通过。

## 证据摘要

- `pytest tests/test_agent_events.py` 通过 6 个测试。
- thinking 与 stop_reason 子集测试通过。
- 网页和 TUI 的 events 测试通过。
- 任务规定的回归套件 53 个测试通过。
- 全量 `pytest` 通过 510 个测试。
- CLI mock 命令看到了 `list_files` 过程和最终回复，并以 `no_tool_calls` 结束。
- 网页 mock 回合显示了用户消息、`list_files` 工具过程和最终回复。

## 证据：ReAct 循环与完整参数

**证明内容：** 默认图路径在无工具调用时结束，在有工具调用时回填后再请求模型，并且仍等完整响应后才执行工具。

**为何重要：** 这是任务 1.0 对现有循环和“参数完整才执行”的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_events.py -q
```

**结果摘要：** 6 个事件测试全部通过。

```text
......                                                                   [100%]
6 passed in 1.54s
```

## 证据：统一事件

**证明内容：** 一轮脚本模型能收到用户消息、模型文本、工具开始、工具结果和最终回复事件。

**为何重要：** 规格要求循环向外吐出这些事件。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_events.py::test_events_include_user_text_tools_and_final -q
```

**结果摘要：** 统一事件用例通过。模块名包含 `events`，因此 `pytest tests/test_agent_events.py -k events` 会选中该文件全部 6 个测试，结果同样通过。

```text
.                                                                        [100%]
1 passed in 1.04s
```

## 证据：thinking 事件与回放

**证明内容：** 带 thinking 的响应会发出 thinking 事件；不带 thinking 的响应不发这类事件；回放内容保持原样。

**为何重要：** thinking 只用于展示，不能改写下一轮要回传的块。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_events.py -k thinking -q
```

**结果摘要：** thinking 用例通过。

```text
.                                                                        [100%]
1 passed, 5 deselected in 1.36s
```

## 证据：终止原因

**证明内容：** 无工具调用、供应商结束原因、最大轮数、取消、出错都能区分；没有供应商结束原因时仍按无工具调用结束。

**为何重要：** 界面和测试需要稳定的结束原因。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_events.py -k stop_reason -q
```

**结果摘要：** 2 个终止原因相关测试通过。

```text
..                                                                       [100%]
2 passed, 4 deselected in 1.41s
```

## 证据：网页事件

**证明内容：** 网页 SSE 能区分用户消息、thinking、模型文本、工具开始、工具结果、最终回复和错误。

**为何重要：** 规格要求网页能看到约定事件。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_turns.py -k events -q
```

**结果摘要：** 网页事件用例通过。

```text
.                                                                        [100%]
1 passed, 4 deselected in 2.32s
```

本地 mock 网页回合也已跑通：页面显示用户消息 `list the workspace`、`list_files` 工具过程和最终回复 `Workspace contents:`。三栏布局仍在。

## 证据：TUI 事件

**证明内容：** TUI 能显示 thinking、模型文本和工具过程。

**为何重要：** 规格要求 TUI 也能看到过程事件。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tui.py -k events -q
```

**结果摘要：** TUI 事件用例通过。

```text
.                                                                        [100%]
1 passed, 17 deselected in 1.56s
```

## 证据：CLI mock 过程输出

**证明内容：** 默认引擎 `--mock` 能看到工具过程和最终回复。

**为何重要：** 这是任务 1.0 规定的 CLI 证明。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --once --mock --no-tui --yes "列出 microcode 目录"
```

**结果摘要：** 命令看到了 `list_files` 的开始和结果，打印了最终回复，并以 `no_tool_calls` 结束。

```text
→ tool list_files {}
← list_files [ok]
...
[stop] no_tool_calls
Workspace contents:

file .env.example
file .gitignore
dir  docs
dir  evaluation
dir  logs
dir  microcode
dir  microcode.egg-info
file pyproject.toml
file README.md
dir  scripts
dir  tests
dir  web
```

## 证据：loop 路径回归

**证明内容：** 现有 loop 引擎和图路径对照用例继续通过。

**为何重要：** 本次只改默认图路径，旧 loop 行为必须保持。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_loop.py tests/test_lc_graph.py -q
```

**结果摘要：** 19 个回归测试通过。

```text
...................                                                      [100%]
19 passed in 2.29s
```

## 证据：任务回归套件与全量测试

**证明内容：** 任务 1.9 列出的测试文件和全量套件都通过。

**为何重要：** 父任务完成要求规定命令通过，且现有行为不被破坏。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_events.py tests/test_web_turns.py tests/test_tui.py tests/test_lc_model.py tests/test_agent_loop.py tests/test_lc_graph.py -q
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 规定套件 53 个测试通过；全量 510 个测试通过。网页改动后 `npm run build` 成功。

```text
.....................................................                    [100%]
53 passed in 2.40s
```

```text
........................................................................ [ 14%]
........................................................................ [ 28%]
........................................................................ [ 42%]
........................................................................ [ 56%]
........................................................................ [ 70%]
........................................................................ [ 84%]
........................................................................ [ 98%]
......                                                                   [100%]
510 passed in 105.25s (0:01:45)
```

## 审阅结论

任务 1.0 已经让默认图路径发出统一事件，并给出可区分的终止原因。CLI、TUI 和网页都能看到过程。loop 引擎回归仍然通过。
