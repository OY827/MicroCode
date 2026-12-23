# 任务 01 证明 - 默认图路径异步执行与模型异步流式

## 任务摘要

本任务把默认图路径的一次用户回合改成异步图调用，并让模型在需要展示文本或 thinking 时走异步流式。CLI / TUI 仍通过现有同步入口启动这一轮。`MICROCODE_AGENT_ENGINE=loop` 的旧循环没有改。

## 本任务证明了什么

- 默认图路径用异步调用完成一轮：无工具调用时结束，有工具调用时回填后再请求模型。
- 异步流式仍发出模型文本和 thinking 事件。
- 工具仍等完整响应和完整参数之后才执行。
- 没有 `anext` 的测试替身仍可通过线程回退跑完默认图路径。
- `--mock` 替身能配合异步图执行；没有 thinking 时不发 thinking 事件。
- 子代理继续调用 `run_graph_turn`，因此跟随同一套异步图执行。
- loop 引擎和现有图路径回归继续通过。
- CLI `--mock` 能看到工具过程和最终回复。

## 证据摘要

- `pytest tests/test_async_graph.py` 通过 5 个测试。
- 异步流式与事件回归 16 个测试通过。
- loop / 图路径回归 19 个测试通过。
- 任务 1.8 规定套件 35 个测试通过。
- CLI mock 看到了 `list_files` 过程和最终回复，并以 `no_tool_calls` 结束。

## 证据：异步图执行

**证明内容：** 默认图路径用异步调用完成一轮；无工具时结束，有工具时回填后再请求模型。同步入口 `run_graph_turn` 仍能启动同一轮。

**为何重要：** 这是任务 1.0 对“整图异步”和 CLI / TUI 同步入口的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_async_graph.py -q
```

**结果摘要：** 5 个异步图测试全部通过。

```text
.....                                                                    [100%]
5 passed in 1.11s
```

## 证据：异步流式、thinking 与完整参数

**证明内容：** 异步流式仍发出模型文本和 thinking 事件；工具仍在完整参数之后才执行。

**为何重要：** 规格要求流式只用于展示和等待，不能提前执行参数尚未收齐的工具。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_async_graph.py tests/test_agent_events.py tests/test_lc_model.py -q
```

**结果摘要：** 16 个测试全部通过。

```text
................                                                         [100%]
16 passed in 1.36s
```

## 证据：loop 引擎与现有图路径回归

**证明内容：** `MICROCODE_AGENT_ENGINE=loop` 和现有图路径对照用例继续通过。

**为何重要：** 本次只改默认图路径，旧 loop 行为必须保持。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_loop.py tests/test_lc_graph.py -q
```

**结果摘要：** 19 个回归测试通过。`microcode/agent/loop.py` 相对本次改动前没有 diff。

```text
...................                                                      [100%]
19 passed in 1.88s
```

## 证据：任务 1.8 规定套件

**证明内容：** 任务列出的五个测试文件一起运行时全部通过。

**为何重要：** 这是父任务完成前的规定回归命令。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_async_graph.py tests/test_agent_events.py tests/test_lc_model.py tests/test_agent_loop.py tests/test_lc_graph.py -q
```

**结果摘要：** 35 个测试全部通过。

```text
...................................                                      [100%]
35 passed in 1.95s
```

## 证据：CLI mock 过程输出

**证明内容：** 默认引擎 `--mock` 能看到工具过程和最终回复。

**为何重要：** 这是任务 1.0 规定的 CLI 证明。

任务原文命令是 `.\.venv\Scripts\python.exe -m microcode --mock --once --no-tui "列出 microcode 目录"`。当前包没有 `microcode.__main__`，该写法会报 `No module named microcode.__main__`。仓库现有入口是安装后的 `microcode.exe`，规格 02 的 CLI 证明也用这一入口。下面用等价命令完成同一轮 mock 任务。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --mock --once --no-tui "列出 microcode 目录"
```

**结果摘要：** 命令看到了 `list_files` 的开始和结果，打印了最终回复，并以 `no_tool_calls` 结束。

```text
config: using mock model
approval: prompt for writes and commands
ask_user: disabled (--once)
memory: loaded 533 chars from D:\Projects\MicroCode\.microcode\MEMORY.md
session: 20261223-094302
→ tool list_files {}
← list_files [ok]
dir  .cursor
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

[stop] no_tool_calls
Remembered session note: - Last chat (20261223-094302): asked "列出 microcode 目录".
Memory maintain: short_term=1
Workspace contents:

dir  .cursor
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

## 审阅结论

任务 1.0 已经让默认图路径用异步调用跑完一轮，并让模型在需要展示时走异步流式。CLI 同步入口仍能看到工具过程和最终回复。loop 引擎回归仍然通过。
