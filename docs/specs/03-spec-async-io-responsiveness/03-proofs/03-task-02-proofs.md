# 任务 02 证明 - 命令类工具增量输出，以及取消或超时后结束进程

## 任务摘要

本任务让前台 `run_command`、`git`、`test_runner` 和 `await_job` 在运行或等待期间交出已经读到的 stdout/stderr。取消或前台超时后立刻结束对应进程。`await_job` 等待超时仍返回“仍在运行”，不结束该后台进程。已经启动且当前未等待的后台任务，不会因为取消本轮被一并结束。

## 本任务证明了什么

- 前台命令结束前就能观察到增量输出，结束后仍有完整结果摘要。
- 前台命令取消后进程退出，本轮以用户取消结束。
- 前台命令超时后进程退出，结果为超时失败，且与取消可区分。
- `await_job` 等待期间能看到增量输出；等待中取消后，正在收取的后台进程退出。
- 只启动后台任务后，该任务仍可被 `await_job` 收取；取消另一轮不会带走它。
- `await_job` 等待超时后仍返回“仍在运行”，后台进程继续存在。
- 后台任务、命令防护、git、测试运行和现有超时数字保持不变。
- CLI mock 跑分段命令时，结束前能看到 `stream-one`，结束后能看到完整摘要。

## 证据摘要

- `pytest tests/test_command_stream.py` 通过 7 个测试。
- `-k "cancel or timeout"` 通过 4 个测试。
- `-k "background or still_running"` 通过 2 个测试。
- 后台任务、命令防护、git、测试运行和超时回归 42 个测试通过。
- 任务 2.9 规定套件 53 个测试通过。
- CLI 在临时目录跑 `/cmd python stream_demo.py`，先看到 `stream-one`，结束后看到 `exit_code: 0` 和完整 stdout。

## 证据：前台命令增量输出与完整摘要

**证明内容：** 分段写出 stdout 的前台命令，在结束前就能观察到至少一段增量输出，结束后仍得到完整结果摘要。默认图路径也会发出 `tool_output` 事件。

**为何重要：** 这是任务 2.0 对“边跑边输出，结束后仍给完整摘要”的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_stream.py -q
```

**结果摘要：** 7 个命令流测试全部通过。

```text
.......                                                                  [100%]
7 passed in 10.21s
```

## 证据：取消杀进程与超时杀进程

**证明内容：** 前台命令取消后进程退出；前台命令超时后进程退出且与取消可区分；`await_job` 等待中可见增量输出，取消后进程退出。

**为何重要：** 规格要求取消或超时后立刻结束当前正在等待的对应进程。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_stream.py -k "cancel or timeout" -q
```

**结果摘要：** 4 个相关测试通过。其中 `test_await_job_timeout_still_running` 也被 `-k timeout` 选中，结果同样通过。

```text
....                                                                     [100%]
4 passed, 3 deselected in 5.94s
```

## 证据：后台任务保留与收取超时

**证明内容：** 只启动后台任务后该任务仍可收取；取消另一轮不会结束它。`await_job` 等待超时后仍返回“仍在运行”，后台进程继续存在。

**为何重要：** 取消本轮不得扩大到当前并未等待的后台任务；收取超时也不得改成杀进程。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_stream.py -k "background or still_running" -q
```

**结果摘要：** 2 个相关测试通过。

```text
..                                                                       [100%]
2 passed, 5 deselected in 5.37s
```

## 证据：现有命令、git、测试与超时回归

**证明内容：** 后台任务、命令防护、git、测试运行和现有超时数字保持不变。

**为何重要：** 本次改的是等待方式和进程存活，不是重做这些工具的既有边界。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_jobs.py tests/test_command_guard.py tests/test_git.py tests/test_test_runner.py tests/test_tool_timeout.py -q
```

**结果摘要：** 42 个回归测试通过。

```text
..........................................                               [100%]
42 passed in 15.95s
```

## 证据：任务 2.9 规定套件

**证明内容：** 任务列出的测试文件一起运行时全部通过。

**为何重要：** 这是父任务完成前的规定回归命令。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_stream.py tests/test_jobs.py tests/test_command_guard.py tests/test_git.py tests/test_test_runner.py tests/test_tool_timeout.py tests/test_turn_cancel.py -q
```

**结果摘要：** 53 个测试全部通过。

```text
.....................................................                    [100%]
53 passed in 25.88s
```

## 证据：CLI 分段命令增量输出

**证明内容：** 默认引擎跑一条会持续输出的本地命令时，结束前能看到中间输出，结束后能看到完整摘要。

**为何重要：** 这是任务 2.0 规定的 CLI 证明。

任务原文命令是 `.\.venv\Scripts\python.exe -m microcode --mock --yes --once --no-tui "/cmd python stream_demo.py"`。当前包没有 `microcode.__main__`，因此改用现有入口 `microcode.exe`。脚本写在临时目录，所以同时传入 `--cwd`，否则进程找不到 `stream_demo.py`。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --yes --once --no-tui "/cmd python stream_demo.py"
```

**结果摘要：** 工具开始后先打印 `stream-one`，随后打印 `stream-two`，然后才给出 `exit_code: 0` 和完整 stdout 摘要。最终回复同样包含完整结果。

```text
→ tool run_command {'command': 'python stream_demo.py'}
stream-one
stream-two
← run_command [ok]
exit_code: 0

stdout:
stream-one
stream-two

[stop] no_tool_calls
Tool result:

exit_code: 0

stdout:
stream-one
stream-two
```

## 审阅结论

任务 2.0 已经让命令类工具在等待期间交出增量输出，并在取消或前台超时后结束对应进程。`await_job` 超时仍保持“仍在运行”。CLI 能在结束前看到中间输出，结束后看到完整摘要。
