# 03-tasks-async-io-responsiveness.md

对应规格：`docs/specs/03-spec-async-io-responsiveness/03-spec-async-io-responsiveness.md`

实现时采用以下已记录假设：

- 只改默认图路径。`MICROCODE_AGENT_ENGINE=loop` 保持现状。
- 超时数字全部保持现状，包括 `run_command` 上限 120 秒。
- `run_command` 继续不经过 shell。
- 取消本轮时，结束前台 `run_command`、`git`、`test_runner`，以及正在 `await_job` 收取的那个后台进程；已经启动且当前未等待的后台任务继续留着。
- `await_job` 等待超时仍返回现有“仍在运行”结果，不因这次等待超时结束进程。
- 网页命令增量输出可以新增事件名，也可以扩展现有工具事件，只要三端能区分中间输出和最终工具结果。
- CLI / TUI 可以沿用现有工具过程区域展示增量输出。
- 网页上本地文件读写放到线程池的具体边界，以实现时不堵住事件循环为准。

父任务按依赖排列：先把默认图路径改成异步，再改命令类等待，再改外部 HTTP / MCP 等待，最后把网页回合接到事件循环。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；用 `pytest` 回归；默认图路径；CLI / TUI / 网页共用会话；写文件和跑命令默认审批；`--mock` 可离线跑 | none |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | 测试目录为 `tests/`；开发依赖只有 pytest；网页可选依赖含 FastAPI、uvicorn、httpx | none |
| `web/package.json` | yes | 网页用 Vite + React；`npm run build` 产出静态文件；`oxlint` 做前端检查 | none |
| `docs/design.md` | yes | 不写 `.env`；路径不得离开工作区；网页三栏布局 | none |

规范置信度：中。根目录 `README.md` 和 `pyproject.toml` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/agent/graph.py` | 默认图路径。本次改为异步整图调用，并保持读/写分组、plan-only、事件和取消。 |
| `microcode/agent/loop.py` | 旧 loop 引擎保持现状；默认图路径仍从这里转入。 |
| `microcode/agent/cancel.py` | 本轮取消信号。命令、HTTP、MCP 和网页等待都要能被它打断。 |
| `microcode/agent/events.py` | 统一事件出口。命令增量输出需要能从这里或等价出口交给三端。 |
| `microcode/types.py` | `ModelAdapter`、`AgentEvent` 需要支持异步流式调用和中间输出事件。 |
| `microcode/model/langchain.py` | 默认模型适配器。需要异步流式调用，并继续等完整参数后再交出工具调用。 |
| `microcode/model/mock.py` | `--mock` 和测试替身需要能配合异步图路径。 |
| `microcode/model/messages.py` | thinking 回放内容不得被异步流式展示改写。 |
| `microcode/tools/registry.py` | 工具执行、审批等待和现有超时。默认可等待执行要接到这条路径。 |
| `microcode/tools/run_command.py` | 前台命令增量输出、取消/超时杀进程，以及后台启动。 |
| `microcode/tools/git.py` | git 增量输出，以及取消/超时杀进程。 |
| `microcode/tools/test_runner.py` | 测试运行增量输出，以及取消/超时杀进程。 |
| `microcode/tools/await_job.py` | 收取后台任务时的增量输出、取消杀进程，以及超时仍返回仍在运行。 |
| `microcode/session/jobs.py` | 后台任务进程、输出文件和现有停止方式。 |
| `microcode/tools/web_fetch.py` | 外部抓取等待可取消，并保持地址限制和审批。 |
| `microcode/tools/web_search.py` | 外部搜索等待可取消，并保持现有超时和结果格式。 |
| `microcode/workspace/mcp.py` | MCP 调用等待可取消，晚到结果不得写回已结束的本轮。 |
| `microcode/app/repl.py` | CLI 同步入口启动默认图路径，并展示命令增量输出。 |
| `microcode/app/main.py` | CLI `--once` / `--mock` 回合入口。 |
| `microcode/tui/app.py` | TUI 同步入口和命令增量输出展示。 |
| `microcode/server/turns.py` | 网页回合、审批等待、SSE 和取消。本次改到事件循环上推进。 |
| `microcode/server/app.py` | 网页回合、审批、取消接口，以及回合进行中的其他请求。 |
| `web/src/App.jsx` | 网页展示命令中间输出，并在等待中取消。 |
| `tests/test_async_graph.py` | 新建：覆盖异步图执行、异步流式、完整参数后执行工具。 |
| `tests/test_command_stream.py` | 新建：覆盖命令增量输出、取消/超时杀进程、后台任务收取规则。 |
| `tests/test_external_cancel.py` | 新建：覆盖 HTTP / MCP 等待取消和晚到结果丢弃。 |
| `tests/test_web_async_turns.py` | 新建：覆盖网页事件循环回合、审批唤醒、等待中其他请求仍可响应。 |
| `tests/test_agent_events.py` | 现有统一事件、thinking、终止原因回归。 |
| `tests/test_agent_loop.py` | 现有 loop 引擎回归。 |
| `tests/test_lc_graph.py` | 现有图路径、并行和中断回归。 |
| `tests/test_lc_model.py` | 现有模型流式和 thinking 回归。 |
| `tests/test_turn_cancel.py` | 现有三端取消回归。 |
| `tests/test_jobs.py` | 现有后台任务回归。 |
| `tests/test_command_guard.py` | 现有命令防护回归。 |
| `tests/test_git.py` | 现有 git 工具回归。 |
| `tests/test_test_runner.py` | 现有测试运行回归。 |
| `tests/test_tool_timeout.py` | 现有超时数字回归。 |
| `tests/test_web_fetch.py` | 现有抓取限制和超时回归。 |
| `tests/test_web_search.py` | 现有搜索回归。 |
| `tests/test_mcp.py` | 现有 MCP 连接和调用回归。 |
| `tests/test_web_turns.py` | 现有网页回合事件回归。 |
| `tests/test_web_decisions.py` | 现有网页审批和取消回归。 |
| `tests/test_tui.py` | TUI 显示工具过程和增量输出。 |
| `tests/test_repl.py` | CLI / REPL 回合输出回归。 |
| `pyproject.toml` | 确认不新增无关第三方依赖。 |
| `web/package.json` | 网页改动后按现有脚本构建和检查。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 新增测试放在 `tests/`，与现有 `test_*.py` 命名一致。
- 网页改动后运行 `npm run build`；需要时再运行 `npm run lint`。
- 不引入与这四点无关的第三方依赖。网页可选依赖里已有的 `httpx` 可以使用。
- 证明材料只用临时目录、`--mock`、本地替身和本地 pytest，不写入真实密钥。
- 实现默认图路径时，不要改 `microcode/agent/loop.py` 的现有 for-loop 行为。
- Windows 上结束进程沿用现有停止方式，但取消或超时后进程必须退出。

## Tasks

### [x] 1.0 把默认图路径改成异步执行，并让模型使用异步流式调用

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_async_graph.py` 通过，证明默认图路径用异步调用完成一轮：无工具调用时结束，有工具调用时回填后再请求模型。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_async_graph.py tests/test_agent_events.py tests/test_lc_model.py` 通过，证明异步流式仍发出模型文本和 thinking 事件，且工具仍在完整参数之后才执行。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_agent_loop.py tests/test_lc_graph.py` 通过，证明 loop 引擎和现有图路径回归没有被这次改动带偏。
- CLI: 在仓库根目录运行 `.\.venv\Scripts\python.exe -m microcode --mock --once --no-tui "列出 microcode 目录"`，能看到工具过程和最终回复。

#### 1.0 Tasks

- [x] 1.1 在 `microcode/types.py` 和 `microcode/model/langchain.py` 增加模型异步流式调用。需要展示文本或 thinking 时走异步流式；仍须等整段响应收齐、工具参数完整后，才返回可执行的工具调用。
- [x] 1.2 修改 `microcode/model/mock.py`，让 `--mock` 和测试替身能配合默认图路径的异步执行。没有 thinking 的替身不发 thinking 事件。
- [x] 1.3 修改 `microcode/agent/graph.py`：默认图路径的一次用户回合改为异步图调用。保留现有同步入口，供 CLI / TUI 启动这一轮。
- [x] 1.4 保持规格 02 已确认的行为：统一事件、thinking 回放不被改写、读类并发、写类串行、回填顺序、plan-only、终止原因。
- [x] 1.5 `microcode/tools/task.py` 里通过默认图路径启动的子代理，跟随同一套异步图执行。
- [x] 1.6 不修改 `microcode/agent/loop.py` 的现有 for-loop 行为。`MICROCODE_AGENT_ENGINE=loop` 继续走旧路径。
- [x] 1.7 新建 `tests/test_async_graph.py`，覆盖异步图执行、无工具结束、有工具回填、异步流式事件、完整参数后执行工具。
- [x] 1.8 运行 `.\.venv\Scripts\python.exe -m pytest tests/test_async_graph.py tests/test_agent_events.py tests/test_lc_model.py tests/test_agent_loop.py tests/test_lc_graph.py`，并运行本父任务中的 CLI `--mock` 命令。

### [x] 2.0 让命令、测试、git 和 await_job 边跑边输出，并在取消或超时后结束进程

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_command_stream.py` 通过，证明前台命令结束前能观察到增量输出，结束后仍有完整结果摘要。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_command_stream.py -k "cancel or timeout"` 通过，证明前台命令取消后进程退出、前台命令超时后进程退出且与取消可区分、`await_job` 等待中可见增量输出且取消后进程退出。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_command_stream.py -k "background or still_running"` 通过，证明只启动后台任务后该任务仍可收取；`await_job` 等待超时后仍返回“仍在运行”，后台进程继续存在。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_jobs.py tests/test_command_guard.py tests/test_git.py tests/test_test_runner.py tests/test_tool_timeout.py` 通过，证明后台任务、命令防护、git、测试运行和现有超时数字保持不变。
- CLI: 在临时目录写入 `stream_demo.py`，内容为先打印并刷新 `stream-one`，等待约 1 秒，再打印 `stream-two`。然后运行 `.\.venv\Scripts\python.exe -m microcode --mock --yes --once --no-tui "/cmd python stream_demo.py"`。结束前输出中出现 `stream-one`，结束后出现完整摘要。

#### 2.0 Tasks

- [x] 2.1 增加可等待的子进程执行：同时读取 stdout 和 stderr，运行中交出已读增量；超时用现有时限；取消或超时后结束进程，再回收输出并关闭管道。
- [x] 2.2 修改 `microcode/tools/run_command.py`：前台命令走上述执行。继续不经过 shell，继续拒绝管道、串联和重定向，继续走现有审批、工作目录限制和超时数字。
- [x] 2.3 `run_command` 以 `background=true` 启动时，继续立刻返回任务编号，不在启动当次把后台输出流完。
- [x] 2.4 修改 `microcode/tools/git.py` 和 `microcode/tools/test_runner.py`：运行中交出增量输出；取消或现有超时后立刻结束进程，并保留已读输出。现有成功/失败文案和截断规则保持不变。
- [x] 2.5 修改 `microcode/tools/await_job.py` 和 `microcode/session/jobs.py`：等待期间交出该任务已写出的 stdout/stderr；取消时结束等待并结束正在收取的那个后台进程；等待超时仍返回现有“仍在运行”结果，不结束该进程。
- [x] 2.6 取消本轮时，不得结束已经启动且当前并未等待的后台任务。这些任务之后仍可用 `await_job` 收取。
- [x] 2.7 把命令增量输出接到默认图路径事件。CLI 先能在现有工具过程区域看到中间输出；结束后仍给出完整结果摘要。晚到的已结束进程结果不得改写已经结束的本轮。
- [x] 2.8 新建 `tests/test_command_stream.py`，覆盖增量输出、取消杀进程、超时杀进程、`await_job` 收取与超时、未等待后台任务不被取消带走。
- [x] 2.9 运行 `.\.venv\Scripts\python.exe -m pytest tests/test_command_stream.py tests/test_jobs.py tests/test_command_guard.py tests/test_git.py tests/test_test_runner.py tests/test_tool_timeout.py tests/test_turn_cancel.py`，并运行本父任务中的 CLI 增量输出命令。

### [x] 3.0 让 web_fetch、web_search 和 MCP 的外部等待可取消

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_external_cancel.py` 通过，证明 `web_fetch` 或 `web_search` 的替身等待尚未返回时取消，本轮以用户取消结束，晚到结果不改写该轮。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_external_cancel.py -k mcp` 通过，证明 MCP 替身调用尚未返回时取消，本轮以用户取消结束，晚到结果不改写该轮。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py tests/test_tool_timeout.py` 通过，证明现有超时、地址限制和 MCP 连接边界保持不变。

#### 3.0 Tasks

- [x] 3.1 修改 `microcode/tools/web_fetch.py`：等待外部结果期间接受本轮取消。取消后停止继续等待，本轮以用户取消结束。保持现有 20 秒超时、地址限制、审批、结果格式和失败文案。
- [x] 3.2 修改 `microcode/tools/web_search.py`：等待外部结果期间接受本轮取消。保持现有 15 秒超时、结果格式和失败文案。
- [x] 3.3 修改 `microcode/workspace/mcp.py`：MCP 工具调用等待期间接受本轮取消。取消后停止继续等待；晚到的 MCP 结果不得写回已经结束的本轮。保持现有 60 秒超时。
- [x] 3.4 超时仍返回现有失败结果，本轮继续。超时与取消必须能区分。取消或超时说明不得包含密钥、令牌或完整的敏感请求内容。
- [x] 3.5 MCP 仍只在 CLI 启动路径连接并加入 registry。网页继续只加载内置工具，并且不自动连接 MCP。
- [x] 3.6 新建 `tests/test_external_cancel.py`，用本地替身覆盖 HTTP 等待取消、MCP 等待取消和晚到结果丢弃。不依赖真实外网。
- [x] 3.7 运行 `.\.venv\Scripts\python.exe -m pytest tests/test_external_cancel.py tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py tests/test_tool_timeout.py`。

### [x] 4.0 把网页回合、审批和取消接到事件循环，并让三端看到命令增量输出

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_web_async_turns.py tests/test_web_turns.py tests/test_web_decisions.py` 通过，证明网页回合中可取消、审批等待可被决定或取消唤醒，且不再把“当前不在等待决定”当作唯一取消结果。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_web_async_turns.py -k concurrent_request` 通过，证明回合等待期间另一个不冲突的界面请求仍能得到响应。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_tui.py tests/test_repl.py tests/test_command_stream.py` 通过，证明 CLI / TUI 仍能用现有同步入口启动默认图路径，并能看到命令增量输出。
- 网页: 启动 `.\.venv\Scripts\python.exe -u -m microcode.server.main --cwd . --mock`，打开 `http://127.0.0.1:8765`，启动一轮任务后在等待中取消，页面能看出本轮被用户停掉。
- 网页: 同一 mock 服务上发送 `/cmd python stream_demo.py`（脚本同样先打印 `stream-one` 再等待后打印 `stream-two`），结束前页面能看到 `stream-one`。
- Test: `.\.venv\Scripts\python.exe -m pytest` 全量通过，且 `pyproject.toml` 的 dependencies / optional-dependencies 与本次开始前一致。

#### 4.0 Tasks

- [x] 4.1 修改 `microcode/server/turns.py`：网页启动一轮默认图路径任务后，在服务的事件循环上推进该轮，包括模型等待、工具等待、审批等待和取消处理。不再把整轮任务放到后台线程作为主要执行方式。
- [x] 4.2 网页上的审批、提问和取消直接唤醒正在等待的这一轮。不得再把固定短间隔轮询作为主要等待方式。
- [x] 4.3 网页回合进行中，服务仍能处理取消和其他界面请求。同步本地工作，例如现有文件读写，放到线程池执行，结果回到同一轮。
- [x] 4.4 CLI 和 TUI 继续用现有同步入口启动默认图路径。三端都能在模型生成中、工具执行中、审批或提问等待中取消当前轮；取消后已完成结果保留，未完成调用记为取消。
- [x] 4.5 让 TUI 和网页都能看到命令增量输出。网页可新增事件名或扩展现有工具事件，但必须能区分中间输出和最终工具结果。网页控件位置不得破坏现有三栏布局。
- [x] 4.6 网页继续只加载内置工具，并且继续不自动连接 MCP。
- [x] 4.7 新建 `tests/test_web_async_turns.py`，并补充 `tests/test_web_turns.py`、`tests/test_web_decisions.py`、`tests/test_tui.py`、`tests/test_repl.py` 中与事件循环、取消和增量输出相关的用例。
- [x] 4.8 运行 `.\.venv\Scripts\python.exe -m pytest tests/test_web_async_turns.py tests/test_web_turns.py tests/test_web_decisions.py tests/test_tui.py tests/test_repl.py tests/test_command_stream.py`。网页改动后运行 `npm run build`。
- [x] 4.9 启动 mock 网页服务，完成取消和增量输出的页面证明。然后运行全量 `.\.venv\Scripts\python.exe -m pytest`，并确认 `pyproject.toml` 依赖未新增无关第三方包。

## Requirement Traceability

| Spec requirement | Task | Planned test artifact |
| --- | --- | --- |
| 前台 `run_command`、`test_runner`、`git` 运行期间持续交出 stdout/stderr，三端可见 | 2.2, 2.4, 2.7, 4.5, 4.7 | `pytest tests/test_command_stream.py`；CLI 增量输出；网页分段命令 |
| 命令类工具结束后给出与现在一致的完整结果摘要 | 2.2, 2.4, 2.7 | `pytest tests/test_command_stream.py` |
| `background=true` 立刻返回任务编号 | 2.3, 2.8 | `pytest tests/test_command_stream.py -k background` |
| `await_job` 等待期间持续交出增量输出，三端可见 | 2.5, 2.7, 4.5 | `pytest tests/test_command_stream.py -k "cancel or timeout"` |
| 取消时立刻结束前台 `run_command`、`git`、`test_runner` 进程 | 2.1, 2.2, 2.4, 2.8 | `pytest tests/test_command_stream.py -k "cancel or timeout"` |
| 取消时若正在 `await_job`，结束等待并结束该后台进程 | 2.5, 2.8 | `pytest tests/test_command_stream.py -k "cancel or timeout"` |
| 未在等待的后台任务，取消本轮时不得一并结束 | 2.6, 2.8 | `pytest tests/test_command_stream.py -k "background or still_running"` |
| 前台命令、git、测试超时后立刻结束进程，且与取消可区分 | 2.1, 2.4, 2.8 | `pytest tests/test_command_stream.py -k "cancel or timeout"` |
| `await_job` 超时仍返回仍在运行，不结束进程 | 2.5, 2.8 | `pytest tests/test_command_stream.py -k "background or still_running"` |
| 现有超时数字保持不变 | 2.2, 2.9, 3.7 | `pytest tests/test_tool_timeout.py tests/test_jobs.py` |
| `run_command` 继续不经过 shell，防护、cwd、审批不变 | 2.2, 2.9 | `pytest tests/test_command_guard.py` |
| 取消后保留已完成结果，晚到进程结果不改写本轮 | 2.7, 2.9 | `pytest tests/test_command_stream.py tests/test_turn_cancel.py` |
| 网页在事件循环上推进默认图路径回合 | 4.1, 4.7 | `pytest tests/test_web_async_turns.py` |
| 审批、提问、取消直接唤醒，不以短间隔轮询为主要等待 | 4.2, 4.7 | `pytest tests/test_web_async_turns.py tests/test_web_decisions.py` |
| 回合进行中仍能处理取消和其他界面请求 | 4.3, 4.7 | `pytest tests/test_web_async_turns.py -k concurrent_request` |
| 同步本地文件读写不得占住网页事件循环 | 4.3, 4.7 | `pytest tests/test_web_async_turns.py -k concurrent_request` |
| CLI / TUI 继续用现有同步入口启动默认图路径 | 1.3, 4.4, 4.7 | `pytest tests/test_tui.py tests/test_repl.py`；CLI `--mock` |
| 三端都能在生成、工具、审批等待中取消，会话状态与规格 02 一致 | 4.4, 4.7 | `pytest tests/test_turn_cancel.py tests/test_web_turns.py tests/test_web_decisions.py` |
| 网页只加载内置工具，不自动连接 MCP | 3.5, 4.6 | `pytest tests/test_mcp.py tests/test_web_turns.py` |
| `web_fetch`、`web_search` 等待可取消 | 3.1, 3.2, 3.6 | `pytest tests/test_external_cancel.py` |
| MCP 调用等待可取消 | 3.3, 3.6 | `pytest tests/test_external_cancel.py -k mcp` |
| MCP 晚到结果不得写回已结束的本轮 | 3.3, 3.6 | `pytest tests/test_external_cancel.py -k mcp` |
| HTTP / MCP 超时数字不变，超时与取消可区分 | 3.1, 3.2, 3.3, 3.4, 3.7 | `pytest tests/test_web_fetch.py tests/test_web_search.py tests/test_mcp.py tests/test_tool_timeout.py` |
| `web_fetch`、`web_search` 地址限制、审批、格式、文案不变 | 3.1, 3.2, 3.7 | `pytest tests/test_web_fetch.py tests/test_web_search.py` |
| MCP 只在 CLI 启动路径连接 | 3.5, 3.7 | `pytest tests/test_mcp.py` |
| 取消或超时说明不含秘密 | 3.4, 3.6 | `pytest tests/test_external_cancel.py` |
| 默认图路径改为异步执行 | 1.3, 1.7 | `pytest tests/test_async_graph.py` |
| 模型使用异步流式调用，事件仍按规格 02 交给三端 | 1.1, 1.7, 1.8 | `pytest tests/test_async_graph.py tests/test_agent_events.py tests/test_lc_model.py` |
| 等响应收齐、参数完整后再执行工具 | 1.1, 1.7 | `pytest tests/test_async_graph.py` |
| 命令、HTTP、MCP 提供可等待、可取消的执行 | 2.1, 3.1, 3.3, 1.3 | `pytest tests/test_command_stream.py tests/test_external_cancel.py` |
| 读并发、写串行、plan-only、统一事件、终止原因保持规格 02 | 1.4, 1.8 | `pytest tests/test_agent_events.py tests/test_lc_graph.py` |
| CLI / TUI 同步入口得到与网页同一套异步图行为 | 1.3, 4.4 | CLI `--mock`；`pytest tests/test_async_graph.py tests/test_repl.py` |
| loop 引擎保持现状 | 1.6, 1.8 | `pytest tests/test_agent_loop.py` |
| 没有 thinking 不发该类事件，回放内容不被改写 | 1.1, 1.2, 1.4 | `pytest tests/test_agent_events.py tests/test_lc_model.py` |
