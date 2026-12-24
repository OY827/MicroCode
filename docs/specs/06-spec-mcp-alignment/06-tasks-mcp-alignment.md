# 06-tasks-mcp-alignment.md

对应规格：`docs/specs/06-spec-mcp-alignment/06-spec-mcp-alignment.md`

实现时采用以下已记录假设：

- `ToolSearch` 未指定返回条数时，默认最多返回 5 条。
- 重连失败和 schema 校验失败使用现有风格的英文句子，能看出失败原因，且不含调用参数和密钥。
- 已发现集合只在当前进程内保持。`--resume` 或进程重启后重新变为未发现。
- 有 `command` 时走 stdio；没有 `command` 但有 `url` 时走 HTTP；两者都没有则该服务器失败。
- 配置中的 `protocol` 字段忽略，不因此失败。
- 旧规则名 `mcp__<server>__<tool>` 匹配新工具名 `mcp_<server>_<tool>`。新写入的始终允许规则只写新名字。
- 规格 04 / 05 的四层规则、`ask` / `yes` / `read`、三种放行、白名单、黑名单和禁写保持不变。
- plan-only 继续拦截 MCP 的 `tools/call`。`ToolSearch` 视为只读，plan-only 打开时仍可搜索。
- 不改 `MICROCODE_AGENT_ENGINE=loop` 的循环结构。loop 使用启动时放入工具表的同一批 MCP 工具。
- 测试里的用户级规则目录用 `MICROCODE_HOME` 指到临时目录。
- 网页不改三栏布局，也不新增单独的 MCP 连接按钮。
- MCP resources、prompts、sampling、OAuth、手写 JSON-RPC 和 `content-length` 兼容本次不做。
- 模型若直接调用尚未发现的 MCP 工具名，该次调用失败，不向服务器发出 `tools/call`。

父任务按依赖排列：先接通官方 SDK、配置和传输，再做工具适配和审批，最后做延迟加载、`ToolSearch` 和三个运行面。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；用 pytest 回归；默认图路径；MCP 目前写的是 stdio；网页是另加界面 | 与规格 06 冲突：README 只写 MCP（stdio）；规格增加 Streamable HTTP。以规格 06 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；开发依赖为 pytest；默认依赖尚无 `mcp` | none |
| `web/package.json` | yes | 网页用 Vite + React；`npm run build` 产出静态文件；`oxlint` 做前端检查 | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏布局 | none |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json` 和 `docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `pyproject.toml` | 加入官方 `mcp` SDK 依赖。 |
| `microcode/workspace/mcp.py` | 现有 MCP 入口。本次改为对外入口，内部拆成连接、管理、适配三层。 |
| `microcode/workspace/mcp_client.py` | 新建：单个 SDK 连接、stdio / HTTP 传输、存活、重连、关闭。 |
| `microcode/workspace/mcp_manager.py` | 新建：多服务器生命周期、按名获取客户端、统一关闭。 |
| `microcode/workspace/mcp_wrapper.py` | 新建：工具命名、schema 校验、结果整理、审批后调用。 |
| `microcode/app/main.py` | CLI / TUI 启动时连接 MCP，退出时关闭。 |
| `microcode/server/app.py` | 网页服务启动时连接 MCP，退出时关闭；`/mcp` 显示真实连接状态。 |
| `microcode/server/turns.py` | 网页回合使用已连接的 MCP 工具和 `ToolSearch`。 |
| `microcode/tools/registry.py` | MCP 超时前缀改为同时识别 `mcp_` 和旧的 `mcp__`。 |
| `microcode/session/permissions.py` | 读取规则时把旧的 `mcp__...` 视为新名字别名；新写入只用新名字。 |
| `microcode/agent/prompt.py` | 每轮 system prompt 列出尚未发现的 MCP 工具名。 |
| `microcode/tools/task.py` | 把 `ToolSearch` 列入只读工具，供 plan-only 放行搜索。 |
| `microcode/tools/__init__.py` | 默认内置工具表本身不含 MCP 工具；`ToolSearch` 在存在 MCP 工具时再注册。 |
| `microcode/agent/graph.py` | 默认图路径继续执行工具表中的 MCP 工具和 `ToolSearch`。本次不改循环语义。 |
| `microcode/agent/loop.py` | 旧 loop 路径本次不改循环结构。 |
| `tests/fake_mcp_server.py` | 现有 stdio 替身。SDK 使用换行 JSON，可继续复用。 |
| `tests/fake_mcp_http_server.py` | 新建：本机 Streamable HTTP 替身，供 HTTP 连接测试。 |
| `tests/test_mcp.py` | 现有 MCP 连接测试。本次改为新工具名，并补 SDK、HTTP、环境和无效配置。 |
| `tests/test_mcp_alignment.py` | 新建：重连、命名、校验、结果整理、延迟加载、`ToolSearch`、别名规则。 |
| `tests/test_permission_rules.py` | MCP deny / reject 回归，改用新工具名，并保留旧规则别名用例。 |
| `tests/test_permission_alignment.py` | 规格 05 的 MCP 审批回归，改用新工具名。 |
| `tests/test_external_cancel.py` | MCP 取消回归；网页连接断言改为证明会连接。 |
| `tests/test_web_async_turns.py` | 网页异步回合回归；更新“网页不连接 MCP”的断言。 |
| `tests/test_tool_timeout.py` | MCP 超时前缀回归。 |
| `tests/test_tool_contract.py` | MCP 工具契约回归，改用新工具名。 |
| `tests/test_plan_only.py` | plan-only 仍拦截 MCP 调用；`ToolSearch` 仍可搜索。 |
| `web/src/App.jsx` | 本次不改三栏布局，也不新增连接按钮。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 新增测试放在 `tests/`，与现有 `test_*.py` 命名一致。
- 本次不改网页前端，不要求 `npm run build`。
- 新增依赖只有官方 `mcp` SDK。HTTP 使用 SDK 的 Streamable HTTP 客户端。
- 证明材料只用临时目录、`--mock`、本地 stdio / HTTP 替身和本地 pytest，不写入真实密钥，也不读写真实用户主目录里的规则文件。
- 实现默认图路径时，不要改 `microcode/agent/loop.py` 的现有 for-loop 行为。
- 现有 `from microcode.workspace.mcp import connect_mcp` 入口保持可用。

## Tasks

### [x] 1.0 用官方 SDK 接通配置、stdio / HTTP 传输、重连和关闭

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_mcp.py -q` 通过，证明本地 stdio 替身能握手、列出工具，并且 `tools/call` 仍使用服务器上的原始工具名。
- Test: 同一文件或新建 HTTP 用例证明：配置 `url` 后，本机 HTTP 替身能连接并列出工具；测试不访问外网。
- Test: `${VAR}` 能展开；stdio 子进程看不到当前进程里未写入 `env` 的变量；配置中的 `protocol` 被忽略且不失败。
- Test: 无效 `mcp.json` 明确报错，不再显示成没有服务器；缺失文件视为没有服务器；`enabled: false` 不连接；一个坏服务器不影响另一个好服务器。
- Test: 调用前断开的连接会先重连；重连失败返回错误，不抛到回合外。
- Test: HTTP 只跟随同一站点重定向；跨站点重定向失败。stdio 连接不依赖 stderr 文本。
- CLI: 在临时工作区放入本地 stdio 替身配置后启动 `--mock`，`/mcp` 显示该服务器已连接；进程退出后连接关闭。

#### 1.0 Tasks

- [x] 1.1 在 `pyproject.toml` 加入官方 `mcp` 依赖，并安装到仓库 `.venv`。确认运行时代码不再手写 JSON-RPC，也不再走 `content-length` 帧格式。
- [x] 1.2 新建 `microcode/workspace/mcp_client.py`：用 SDK 的 `ClientSession` 完成 `initialize`、`tools/list`、`tools/call`。有 `command` 时用 stdio；没有 `command` 但有 `url` 时用 Streamable HTTP。stdio 的 stderr 丢弃。HTTP 带上已展开的 `headers`，只跟随同一站点重定向。
- [x] 1.3 更新配置读取：继续读 `.microcode/mcp.json` 的 `mcpServers`。展开 `env` 和 `headers` 中的 `${VAR}`。`enabled: false` 不连接。忽略 `protocol`。文件缺失视为没有服务器；文件存在但无效时明确报错。stdio 子进程只用 SDK 最小环境加配置 `env`。
- [x] 1.4 新建 `microcode/workspace/mcp_manager.py`：逐个连接已启用服务器，一个失败不影响其他服务器。提供按名获取客户端；断开后关闭旧连接并重建。统一关闭时，单个关闭失败只记日志。`microcode/workspace/mcp.py` 继续导出 `connect_mcp`、`load_mcp_servers` 和状态格式化。
- [x] 1.5 更新 `tests/fake_mcp_server.py`，并新建 `tests/fake_mcp_http_server.py`。在 `tests/test_mcp.py` 和 `tests/test_mcp_alignment.py` 覆盖：stdio 握手和原始工具名、HTTP 列出工具、同一站点重定向成功与跨站点重定向失败、`${VAR}` 与最小环境、忽略 `protocol`、缺失配置、无效配置报错、`enabled: false`、坏服务器不阻断、调用前重连和重连失败、stderr 丢弃后超时说明不含 stderr 尾部。
- [x] 1.6 在临时工作区做 CLI 证明：`--mock` 启动后 `/mcp` 显示本地 stdio 替身已连接；进程退出后连接关闭。证明中不出现真实密钥。

### [x] 2.0 按新名字适配 MCP 工具，校验参数，整理结果，并保持审批

#### 2.0 Proof Artifact(s)

- Test: 连接本地替身后，注册名是 `mcp_fake_echo`，工具表中不再出现 `mcp__fake__echo`。
- Test: 缺少必填参数时，替身收不到 `tools/call`，失败结果交回模型。
- Test: 文本、图片、嵌入资源和空结果分别得到原文、`[image: <mime>]`、资源文本或 `[binary resource: <uri>]`、`(no output)`。
- Test: 本地 deny 写成 `mcp__fake__echo(*)` 时，新工具 `mcp_fake_echo` 仍被拒绝，替身收不到调用。
- Test: `ask` 下无规则时进入审批；用户拒绝后替身收不到调用；拒绝说明不含参数。白名单文本不能自动放行 MCP。始终允许写入的规则使用新名字。
- Test: 取消进行中的 MCP 调用后，晚到结果不进入会话；超时仍不当成取消。
- Test: plan-only 打开后，MCP 的 `tools/call` 仍被拦截。

#### 2.0 Tasks

- [x] 2.1 新建 `microcode/workspace/mcp_wrapper.py`：注册名改为 `mcp_<server>_<tool>`，非字母数字收成 `_` 并转小写。把 `inputSchema` 交给模型；缺少 schema 时用宽松 object。调用服务器时仍用原始工具名。
- [x] 2.2 调用前按 schema 校验类型和必填项。校验失败时不发出 `tools/call`，返回不含参数和密钥的失败结果。
- [x] 2.3 按类型整理返回：文本、`[image: <mime>]`、嵌入资源文本或 `[binary resource: <uri>]`、空结果 `(no output)`。`isError` 为真时结果失败。
- [x] 2.4 保持 `ToolContext.approve()`：白名单不自动放行 MCP；`read`、deny、用户拒绝阻止调用。`microcode/session/permissions.py` 读取规则时把 `mcp__<server>__<tool>` 映射到新名字；始终允许只写入新名字。`microcode/tools/registry.py` 的 MCP 超时同时识别 `mcp_` 和 `mcp__`。
- [x] 2.5 把现有测试里的 `mcp__fake__echo` 改为 `mcp_fake_echo`，包括 `tests/test_mcp.py`、`tests/test_permission_rules.py`、`tests/test_permission_alignment.py`、`tests/test_external_cancel.py`、`tests/test_tool_timeout.py`、`tests/test_tool_contract.py`。另留一条旧 deny 规则别名用例。
- [x] 2.6 在 `tests/test_mcp_alignment.py` 覆盖新名字、必填校验、四类结果、旧 deny 别名、审批拒绝、白名单不自动放行 MCP、始终允许写入新名字、取消丢弃晚到结果、超时不是取消、plan-only 拦截 `tools/call`、拒绝后本轮继续。审批摘要和拒绝说明不含参数。

### [x] 3.0 延迟加载 MCP 工具，加入 ToolSearch，并让 CLI、TUI、网页共用已连接工具

#### 3.0 Proof Artifact(s)

- Test: 刚连接时，模型工具列表不含 MCP 工具 schema，但含 `ToolSearch`；system prompt 含未发现工具名。
- Test: `ToolSearch` 的 `select:` 和关键词搜索能命中目标工具；关键词结果按 10/5/3/1 分制排序；默认最多返回 5 条。
- Test: 搜索命中后的下一轮，工具列表含该 MCP 工具的完整 schema，system prompt 不再把它列为未发现。
- Test: 没有 MCP 服务器时，工具列表不含 `ToolSearch`。
- Test: 网页服务启动后会连接本地 MCP 替身；现有“网页源码不得出现 `connect_mcp`”的断言改为证明网页会连接。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_mcp.py tests/test_plan_only.py tests/test_external_cancel.py -q` 通过，证明 MCP deny、`read` 拦截、plan-only 和取消回归在新工具名下继续成立。
- Test: `.\.venv\Scripts\python.exe -m pytest -q` 全部通过。
- 检查：`microcode/agent/loop.py` 的循环结构没有为本次改写；网页三栏布局保持不变。

#### 3.0 Tasks

- [x] 3.1 MCP 工具默认延迟加载：未发现的工具不进入交给模型的工具列表。直接调用未发现的 MCP 工具名时失败，且不发出 `tools/call`。已发现集合只留在当前进程，不写入会话文件。
- [x] 3.2 更新 `microcode/agent/prompt.py`：每轮把尚未发现的 MCP 工具名写入 system prompt。没有未发现工具时不追加这段名单。
- [x] 3.3 实现内置工具 `ToolSearch`：有 MCP 工具时注册，没有则不注册。支持 `select:` 精确查找和 10/5/3/1 评分搜索，默认最多 5 条。命中后标为已发现。搜索不调用 MCP 服务器，也不走 MCP 审批。返回命中工具的名字、描述和 schema。
- [x] 3.4 把 `ToolSearch` 加入 `microcode/tools/task.py` 的只读集合。plan-only 打开时仍可搜索，MCP 的 `tools/call` 仍被拦截。
- [x] 3.5 让 `microcode/server/app.py` 在服务启动时 `connect_mcp`，把 MCP 工具和 `ToolSearch` 交给网页回合，退出时关闭。`/mcp` 显示已连接、失败或 disabled，不再写网页未连接。更新 `tests/test_external_cancel.py` 和 `tests/test_web_async_turns.py` 中“网页不得出现 `connect_mcp`”的断言。网页不改 `web/src/App.jsx`。
- [x] 3.6 在 `tests/test_mcp_alignment.py` 覆盖延迟加载、system prompt 名单、`ToolSearch` 搜索与发现、无 MCP 时不注册 `ToolSearch`、已发现集合不写入会话文件、网页启动连接。运行任务 3.0 列出的回归命令和全量 pytest。确认连接、管理、适配分属三层文件，`microcode/agent/loop.py` 循环结构未改，网页仍是三栏且没有新增连接按钮。
