# Plan：用 FastAPI 与 React 重写交互前端

本文件只定范围、步骤、技术决定和验收。按阶段实现，本文件不包含代码。

现有入口仍是 `microcode = microcode.app.main:main`。全屏界面在 `microcode/tui/`，行式交互在 `microcode/app/repl.py`。一轮任务仍走 `run_user_turn`，斜杠命令仍走 `apply_local_command`。新的网页只替换人看到和点到的那一层。

## 1. 范围与边界

### 要做

- 本机一个 FastAPI 进程，把现有会话、一轮任务、流式输出、审批和斜杠命令暴露成 HTTP。
- 一个 React 单页，用来看对话、输入任务、回答审批和提问、执行不调用模型的斜杠命令。
- 开发时 React 由 Vite 提供，请求打到 FastAPI。验收时可以只打开一个本机地址，由 FastAPI 托管构建后的静态文件。
- 保留命令行：`--once`、`--mock`、`--readiness`、管道和非 TTY 的行式 REPL 行为不变。

### 不做

- 不改 `microcode/agent/loop.py`、`microcode/agent/graph.py` 的循环语义，不改工具实现、路径限制、记忆检索、模型适配和 MCP 的 stdio 连接方式。
- 不把 LangGraph 的图暴露成网页上的可视化编辑器。
- 不重写 `evaluation/`，也不把 SWE-bench 放进这个网页。
- 不做账号、多用户、公网部署和云端会话。服务只绑 `127.0.0.1`。
- 不把 `MICROCODE_API_KEY` 送到浏览器。密钥只留在服务进程的环境里。
- 第一版不删除 `microcode/tui/`。网页达到下面的总验收之后，TUI 仍可通过 `--tui` 使用。

### 必须保住的行为

这些逻辑已经在 TUI 里，网页要接到同一套回调，而不是在 React 里重写一遍：

- 写文件和跑命令默认要人批准。`permission_mode` 为 `yes` 时不再询问。
- 批准前可以改写正文再落盘。路径仍限制在当前工作区。
- 模型可以中途提问，这一轮停在原地，直到浏览器提交回答。
- 只读工具可以并行，写操作仍串行。网页只展示事件顺序，不改变调度。
- 停住的一轮仍记在现有 SQLite 检查点里。`--resume` 和网页里的「继续会话」读的是同一个 `SessionStore`。

## 2. 现状里网页要对齐的表面

斜杠命令以 `microcode/tui/commands.py` 的 `SLASH_COMMANDS` 为准。其中 `/exit`、`/quit` 在网页里表示关闭当前会话视图，不杀掉本机服务。

TUI 在 `microcode/tui/app.py` 里用线程事件卡住代理：`on_approve` 等到浏览器给出 `yes`、`no` 或 `always`，`on_ask` 等到一段文本。FastAPI 用同样的阻塞方式：代理线程在服务进程里等待，浏览器用 POST 解开等待。不要把批准逻辑改成模型自己继续跑。

流式输出对应现有的 `on_text_delta`、`on_tool_start`、`on_tool_result`。网页按到达顺序追加，不把整段回复攒齐再显示。

## 3. 技术决定

### 进程与目录

- 服务代码放在 `microcode/server/`。入口函数可以单独启动，不替换 `microcode.app.main:main`。
- 前端放在 `web/`。Vite 构建，React 只负责界面状态。
- 依赖分开：`fastapi` 和 `uvicorn` 放进可选依赖 `web`，不写进默认的 `dependencies`，避免只跑命令行和 pytest 的环境被迫安装它们。前端用 `web/package.json`，不写进 `pyproject.toml`。
- 启动命令的目标形态：

```powershell
microcode-web --cwd . --mock
```

`--mock` 传给现有的离线模型。`--cwd` 仍是工作区根。默认端口 `8765`，只监听 `127.0.0.1`。

### 传输

- 浏览器到服务用 HTTP JSON。
- 一轮任务的输出用 SSE（`text/event-stream`）。事件名只用这几个：`token`、`tool_start`、`tool_result`、`approval_required`、`ask_required`、`done`、`error`。
- 审批和提问用 POST，不新开 WebSocket。原因是现有回调本来就是「卡住、等一个决定」。SSE 负责往外推，POST 负责把决定送回去。
- 同一会话同时只允许一轮任务。第二轮在第一轮结束前返回 409。

### 接口

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/health` | 进程在，不调用模型 |
| GET | `/api/readiness` | 调用现有 `build_readiness_report`，不访问模型网络 |
| POST | `/api/sessions` | 用现有 `SessionStore.create` 打开会话 |
| GET | `/api/sessions` | 最近会话列表 |
| GET | `/api/sessions/{id}` | 会话消息，供刷新后重画 |
| POST | `/api/sessions/{id}/turns` | 提交用户文本。斜杠命令走 `apply_local_command`，普通文本启动 `run_user_turn` |
| GET | `/api/sessions/{id}/turns/{turn_id}/events` | SSE |
| POST | `/api/sessions/{id}/turns/{turn_id}/decision` | `yes` / `no` / `always` / `edit` / `answer` |

`edit` 的正文只替换这一次待写入的内容，仍经过现有路径检查。`always` 只记住当前这条允许规则，不把模式改成全局 `yes`。

错误体是 JSON：`{"error": "<短句>"}`。未知会话 404。工作区外面的路径 400，消息里带这个路径。

### React 界面

第一版一个画面，三块：

- 上方是记录：用户文本、模型增量、工具名和结果、错误。
- 下方是输入框。以 `/` 开头且还没有空格时，用 `SLASH_COMMANDS` 做补全。补全列表由服务在 `GET /api/commands` 提供，前端不复制一份会过期的命令表。
- 需要批准或回答时，输入框换成决定面板：同意、拒绝、总是允许、改内容后同意，或一段回答。决定发出之前，发送下一条任务的按钮不可用。

不在第一版做文件树编辑器、设置向导和多栏 IDE。

### 与命令行的关系

`microcode` 不自动打开浏览器。`microcode-web` 是另加的脚本。pytest 默认不启动 Uvicorn，也不打开浏览器。

## 4. 实现步骤

每阶段先过自己的验收，再进入下一阶段。

### 阶段 0：骨架与离线健康检查（已完成）

目标：服务能起来，并证明没有把密钥交到客户端。

- 新增可选依赖和 `microcode-web` 脚本。
- `GET /api/health` 返回进程标识和工作区根。
- `GET /api/readiness` 复用 `build_readiness_report`。
- 响应里不出现 `MICROCODE_API_KEY` 和环境文件内容。

验收：

- 不安装 `web` 额外依赖时，现有 `pytest` 仍能收集并跑过。
- `TestClient` 调用 `/api/health` 与 `/api/readiness`，不访问外网。
- 准备好含假密钥的环境后，两个响应的正文都不含这串密钥。

### 阶段 1：会话（已完成）

目标：网页能打开和恢复会话，消息来自现有 `SessionStore`。

- `POST /api/sessions` 在 `--cwd` 下创建会话。
- `GET /api/sessions` 与 `GET /api/sessions/{id}` 只读。
- 刷新页面后，用会话 id 能画回已保存的消息。

验收：

- 创建一个会话，写入一条不调用模型的本地结果，再 GET，消息条数和角色与存储文件一致。
- 未知 id 返回 404，正文含这个 id。
- 不调用 `run_user_turn`。

### 阶段 2：离线一轮与 SSE（已完成）

目标：用 `--mock` 跑完一轮，浏览器能按事件看到文本和工具。

- `POST .../turns` 在后台线程调用 `run_user_turn`。
- SSE 发出 `token` 或一次性的助手文本、`tool_start`、`tool_result`、`done`。
- mock 模型不访问网络。

验收：

- 一个会触发工具调用的 mock 提示，事件顺序里先有工具，后有 `done`。
- `done` 之后会话存储里的消息与这一轮返回值一致。
- 同一会话在 `done` 之前再 POST 一轮，返回 409。

### 阶段 3：审批与提问（已完成）

目标：代理停住，直到浏览器给出决定。

- `approval_required` 事件包含待批准动作的摘要。
- `decision` 为 `no` 时，这一轮继续，文件不被写入。
- `decision` 为 `edit` 时，落盘内容是浏览器提交的正文。
- `ask_required` 停住，回答原文进入后续模型上下文。

验收：

- 用假的写入工具或现有审批路径：拒绝后工作区没有新文件。
- 同意后文件内容与摘要一致。改内容后同意，磁盘上是修改后的正文。
- 路径逃出工作区时，决定接口返回 400，文件不出现在工作区外。
- 不调用真实模型。测试注入假模型或 `--mock`。

### 阶段 4：React 对话壳（已完成）

目标：浏览器能完成阶段 2 和阶段 3 的同一条路径。

- `web/` 用 Vite 和 React。开发服务器把 `/api` 代理到 `127.0.0.1:8765`。
- 记录区按 SSE 追加。输入框在一轮进行中不能提交下一条任务。
- 批准面板和提问面板盖住输入框。

验收：

- 手测或浏览器脚本：mock 一轮能看到工具名和最终文本。
- 拒绝写入后，记录区出现拒绝结果，工作区没有对应新文件。
- 构建产物由 FastAPI 挂在同一端口时，打开 `http://127.0.0.1:8765/` 能看到输入框，且页面来源不是另一个主机。

### 阶段 5：斜杠命令（已完成）

目标：不调用模型的命令在网页里可用。

第一批必须接通：`/help`、`/status`、`/session`、`/sessions`、`/model`、`/cost`、`/mode`、`/memory`、`/skills`、`/mcp`、`/permissions`、`/todos`、`/jobs`、`/readiness`、`/init`、`/compact`、`/undo`、`/redo`、`/checkpoints`、`/rewind-preview`、`/rewind`。

文件和命令类快捷方式（`/ls`、`/read`、`/grep`、`/write`、`/edit`、`/patch`、`/copy`、`/move`、`/delete`、`/cmd`、`/git`）走现有快捷解析。会改文件或跑命令的，仍进阶段 3 的批准。

验收：

- `GET /api/commands` 的名字集合与 `SLASH_COMMANDS` 一致。
- `/status`、`/readiness`、`/compact` 不调用模型，响应能在记录区看到。
- `/undo` 能撤回上一次已批准的写入，再 `/redo` 能放回去。
- 未知斜杠命令返回 400，正文含用户输入的命令名。

### 阶段 6：与命令行并存（已完成）

目标：网页是加出来的界面，不是换掉代理。

- `microcode --once`、`--mock`、`--readiness` 的退出码和输出保持原样。
- `pytest` 不启动浏览器，也不要求安装 Node。
- 网页服务关闭后，`.microcode/` 里的会话仍能被 `microcode --resume` 读到。

验收：

- 先用网页创建一个会话并跑完一轮 mock，再用 `microcode --resume <id> --once` 能看见这条用户消息。
- 现有 `pytest` 全绿。新增的服务测试使用 `TestClient` 和 mock，不监听公网端口。

## 5. 总验收

同时满足才算这次前端重写完成：

- 浏览器在 `127.0.0.1` 上完成：新建会话、发送任务、看见流式文本和工具事件、批准或拒绝一次写入、回答一次提问、执行 `/status` 与 `/undo`。
- 这一路在 `--mock` 下不访问模型服务。
- 响应和静态页面中没有 API 密钥。
- 工作区外的写入被拒绝。
- `microcode` 的 `--once`、`--mock`、`--readiness` 仍然可用。
- `pytest` 通过，且不依赖已经构建的 `web/dist`。前端构建单独用 `web/` 里的安装和 `vite build` 验收。

## 6. 风险

- 审批在服务线程里等待。浏览器关掉 SSE 时，服务必须把等待判成拒绝并结束这一轮，不能永久占住会话。
- 工具结果可能很大。SSE 单条事件超过 32 KiB 时截断展示，完整内容仍留在会话消息里，避免把界面卡死。
- Vite 开发服务器和 FastAPI 是两个端口。验收以 FastAPI 托管构建结果为准，避免只在开发代理里通过。
