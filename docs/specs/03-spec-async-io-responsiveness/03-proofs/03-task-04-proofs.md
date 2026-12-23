# 任务 04 证明 - 网页回合接到事件循环，三端看到命令增量输出

## 任务摘要

本任务把网页默认图路径回合改到服务事件循环上推进，审批、提问和取消直接唤醒正在等待的这一轮。同步本地文件读写放到线程池。CLI / TUI 继续用现有同步入口。TUI 和网页都能看到命令增量输出，结束后仍给出完整结果摘要。网页继续只加载内置工具，不自动连接 MCP。

## 本任务证明了什么

- 网页回合中可以取消，且不再把“当前不在等待决定”当作唯一取消结果。
- 审批等待可被决定或取消直接唤醒。
- 回合等待期间，另一个不冲突的界面请求仍能得到响应。
- CLI / TUI 仍能用现有同步入口启动默认图路径，并能看到命令增量输出。
- mock 网页上等待中取消后，页面能看出本轮被用户停掉。
- 同一 mock 服务上跑分段命令时，结束前页面能看到 `stream-one`，结束后看到完整摘要。
- 全量 pytest 通过，`pyproject.toml` 依赖未新增无关第三方包。

## 证据摘要

- 任务 4.8 规定套件 59 个测试通过。
- `-k concurrent_request` 通过 1 个测试。
- `npm run build` 成功。
- 网页取消后页面出现 `cancelled`，未写出 `notes.md`。
- 网页分段命令结束前看到 `stream-one`，结束后看到 `exit_code: 0` 和 `stream-two`。
- 全量 pytest 559 个测试通过。

## 证据：网页取消、审批唤醒与现有回合回归

**证明内容：** 网页回合中可取消；审批等待可被决定或取消唤醒；不再把“当前不在等待决定”当作唯一取消结果。

**为何重要：** 这是任务 4.0 对事件循环回合和直接唤醒的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_async_turns.py tests/test_web_turns.py tests/test_web_decisions.py tests/test_tui.py tests/test_repl.py tests/test_command_stream.py -q
```

**结果摘要：** 59 个测试全部通过。

```text
...........................................................              [100%]
59 passed in 16.53s
```

## 证据：回合等待期间其他请求仍可响应

**证明内容：** 回合等待期间，另一个不冲突的界面请求仍能得到响应。

**为何重要：** 证明事件循环没有被这一轮的阻塞等待占住。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_async_turns.py -k concurrent_request -q
```

**结果摘要：** 1 个相关测试通过。

```text
.                                                                        [100%]
1 passed, 5 deselected in 2.32s
```

## 证据：网页构建

**证明内容：** 网页改动后可以按现有脚本构建。

**为何重要：** 任务 4.8 要求网页改动后运行 `npm run build`。

**命令：**

```powershell
npm run build
```

**结果摘要：** Vite 构建成功，产出 `dist/index.html` 和前端资源。

```text
✓ 17 modules transformed.
dist/index.html                   0.45 kB │ gzip:  0.29 kB
dist/assets/index-DyJeSF7j.css    8.13 kB │ gzip:  2.31 kB
dist/assets/index-Bk80T4Ea.js   237.02 kB │ gzip: 73.51 kB
✓ built in 276ms
```

## 证据：网页等待中取消

**证明内容：** 在 mock 服务上启动一轮任务，等待中可以取消；取消后页面能看出本轮被用户停掉。

**为何重要：** 这是任务 4.0 规定的网页取消证明。

任务原文命令是 `--cwd .`。为避免把证明脚本写进仓库，服务改在临时目录启动：

```powershell
.\.venv\Scripts\python.exe -u -m microcode.server.main --cwd C:\Users\83596\AppData\Local\Temp\microcode-web-proof --mock
```

打开 `http://127.0.0.1:8765`，新建会话后发送 `/write notes.md::cancel-me`，在审批等待中点击 Cancel。

**结果摘要：** 页面出现 `cancelled`。临时目录中没有生成 `notes.md`。输入框重新可用，说明本轮已经结束。

```text
You
/write notes.md::cancel-me
approval: Write notes.md? --- a/notes.md +++ b/notes.md @@ -0,0 +1 @@ +cancel-me
cancelled
Edited
write_file
```

## 证据：网页分段命令增量输出

**证明内容：** 同一 mock 服务上发送 `/cmd python stream_demo.py`，结束前页面能看到 `stream-one`。

**为何重要：** 这是任务 4.0 规定的网页增量输出证明。脚本先打印 `stream-one`，等待约 2 秒，再打印 `stream-two`。

**结果摘要：** 命令仍在 `Running` 时，页面已经出现 `stream-one`，此时还没有 `stream-two`。结束后活动变为 `Ran`，并给出 `exit_code: 0` 和完整 stdout。三栏布局仍在：左侧 FILES，中间打开文件区，右侧会话与对话。

结束前：

```text
Running
run_command
run_command
stream-one
```

结束后：

```text
Ran
run_command
run_command
exit_code: 0

stdout:
stream-one
stream-two
```

## 证据：全量回归与依赖

**证明内容：** 全量 pytest 通过，且 `pyproject.toml` 的 dependencies / optional-dependencies 与本次开始前一致。

**为何重要：** 任务 4.9 要求确认这次改动没有带偏现有行为，也没有新增无关第三方包。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 559 个测试全部通过。`pyproject.toml` 仍只包含原有运行依赖、开发依赖、embeddings 可选依赖和 web 可选依赖。

```text
.......................................................                  [100%]
559 passed in 108.04s (0:01:48)
```

## 审阅结论

任务 4.0 已经把网页回合、审批和取消接到事件循环，等待中仍能取消，其他界面请求仍能响应。CLI / TUI 继续用同步入口，三端都能看到命令增量输出。网页取消和分段命令的页面证明已经完成，全量回归通过。
