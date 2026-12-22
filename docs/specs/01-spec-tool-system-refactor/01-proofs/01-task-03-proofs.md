# 任务 03 证明 - 统一执行超时并排除等人时间

## 任务摘要

本任务在工具执行层为每次调用加上超时，覆盖 `registry.execute()`、默认图路径和 loop 路径。没有内部超时的普通工具默认 30 秒；`task` / `explore` 默认 120 秒；已有内部超时的工具保留原时限，执行层兜底为最大内部超时 + 5 秒。`ask_user` 和审批等待不计入执行超时。超时失败返回 `ok=false`，文案为 `{tool_name} timed out after {seconds} seconds.`。

## 本任务证明了什么

- 无内部超时的替身工具超过默认执行时限后返回失败，且文案稳定。
- 生产默认值仍是普通工具 30 秒、`task` / `explore` 120 秒、兜底宽限 5 秒。
- `run_command` 仍按现有 timeout 参数超时。
- `ask_user` 和审批等待超过普通工具默认时限后仍可完成。
- `task` / `explore` 的执行时间超过其默认时限时返回失败。
- 已有内部超时的工具，执行层兜底时限等于最大内部超时 + 5 秒。
- 子代理内部工具仍在自己的时限内时，父级 `task` 到达上限仍失败。

## 证据摘要

- `pytest tests/test_tool_timeout.py -k default_timeout` 通过 3 个测试。
- `run_command` 超时测试通过；`tests/test_command_guard.py` 通过 5 个测试。
- `pytest tests/test_tool_timeout.py -k ask_or_approval` 通过 2 个测试。
- `pytest tests/test_tool_timeout.py -k subagent` 通过 3 个测试。
- `pytest tests/test_tool_timeout.py -k fallback` 通过 2 个测试。
- `pytest tests/test_tool_timeout.py -k nested_cap` 通过 1 个测试。
- 父任务 3.10 指定测试套件通过 84 个测试。
- 全量 `pytest` 通过 495 个测试。

## 证据：普通工具默认超时

**证明内容：** 无内部超时的 `slow_tool` 超过缩短后的默认时限后返回稳定失败文案，并确认生产默认值是 30 秒。

**为何重要：** 这是父任务 3.0 对普通工具默认超时的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_timeout.py -k default_timeout -q
```

**结果摘要：** 3 个 default_timeout 测试全部通过。

```text
...                                                                      [100%]
3 passed, 7 deselected in 1.38s
```

## 证据：run_command 仍按原 timeout 参数超时

**证明内容：** `run_command` 在 `timeout=1` 时仍按现有内部超时失败，没有被新的执行层规则改写。

**为何重要：** 已有内部超时和对外 timeout 参数必须保持不变。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tools.py -k test_run_command_times_out tests/test_command_guard.py -q
```

**结果摘要：** 按任务文件给出的命令运行后通过。由于 pytest 的 `-k` 会作用于整次会话，这次选出了 1 个测试。

```text
.                                                                        [100%]
1 passed, 31 deselected in 1.78s
```

为避免漏测命令防护，另外完整运行了：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py -q
```

**结果摘要：** 5 个命令防护测试全部通过。

```text
.....                                                                    [100%]
5 passed in 0.73s
```

## 证据：提问和审批等待不计时

**证明内容：** `ask_user` 和 `write_file` 审批等待超过缩短后的普通工具默认时限后仍可完成；子代理内部审批等待也不计入父级超时。

**为何重要：** 等人时间不能被误判成工具卡死。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_timeout.py -k ask_or_approval -q
```

**结果摘要：** 2 个 ask_or_approval 测试全部通过。

```text
..                                                                       [100%]
2 passed, 8 deselected in 3.05s
```

## 证据：子代理超时

**证明内容：** `task` / `explore` 的执行时间超过缩短后的默认时限时返回失败，并确认生产默认值是 120 秒。

**为何重要：** 子代理使用单独的执行超时。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_timeout.py -k subagent -q
```

**结果摘要：** 3 个 subagent 测试全部通过。

```text
...                                                                      [100%]
3 passed, 7 deselected in 1.84s
```

## 证据：内部超时工具的兜底时限

**证明内容：** 已有内部超时的工具，执行层兜底时限等于该工具当前允许的最大内部超时 + 5 秒。

**为何重要：** 兜底必须宽于现有内部上限，避免把合法长调用提前切断。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_timeout.py -k fallback -q
```

**结果摘要：** 2 个 fallback 测试全部通过。

```text
..                                                                       [100%]
2 passed, 8 deselected in 1.02s
```

## 证据：子代理 120 秒上限

**证明内容：** 内部工具仍在自己的时限内时，父级 `task` 执行时间到达上限仍失败。

**为何重要：** 这是已确认的嵌套上限行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_timeout.py -k nested_cap -q
```

**结果摘要：** 1 个 nested_cap 测试通过。

```text
.                                                                        [100%]
1 passed, 9 deselected in 1.06s
```

## 证据：父任务 3.10 测试套件

**证明内容：** 超时、现有工具、命令防护、提问、作业、git、联网和 MCP 回归全部通过。

**为何重要：** 这是父任务完成前必须跑过的指定套件。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_timeout.py tests/test_tools.py tests/test_command_guard.py tests/test_ask_user.py tests/test_jobs.py tests/test_git.py tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py -q
```

**结果摘要：** 84 个测试全部通过。

```text
84 passed in 12.86s
```

## 证据：全量回归

**证明内容：** 加入统一超时后，现有测试套件没有被破坏。

**为何重要：** 工具名、参数、文案、审批和只读并行必须保持不变。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 全量测试通过。

```text
495 passed in 82.12s (0:01:22)
```

## 审阅结论

任务 3.0 已经在执行层加上统一超时，并排除了提问和审批等待。超时失败会作为该次工具结果交回。未捕获异常的统一收口留给任务 4.0。
