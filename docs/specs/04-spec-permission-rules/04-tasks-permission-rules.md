# 04-tasks-permission-rules.md

对应规格：`docs/specs/04-spec-permission-rules/04-spec-permission-rules.md`

实现时采用以下已记录假设：

- 自动写入本地 YAML 的规则不附加来源注释。匹配只看规则正文。
- `/permissions` 即使某一层没有规则，也打印该层路径和“无规则”，以便能看到四层。
- `docs/design.md` 仍写着不把 `git push` 交给代理。规格 04 已确认普通 `git push` 可以进入审批，只硬拦截高危 git。实现以规格 04 为准，不把普通 `git push` 加进黑名单。
- 不改 `MICROCODE_AGENT_ENGINE=loop` 的循环体。规则通过现有 `ToolContext.approve()` 生效。
- `run_command` 继续不经过 shell。路径沙箱继续只约束内置工具。
- 测试里的用户级规则目录用 `MICROCODE_HOME` 指到临时目录，不读写真实用户主目录。
- 没有审批回调时，现有测试和 `--yes` 仍可在黑名单、沙箱和 deny 之后自动放行，以保持现有 MCP 连接测试可跑。有回调且四层都没有结论时才询问。

父任务按依赖排列：先保住黑名单和沙箱，再做分层规则，再接三种放行，最后把 MCP 纳入同一套审批。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；用 `pytest` 回归；默认图路径；写文件和跑命令默认审批；路径限制在工作区内 | none |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | 测试目录为 `tests/`；开发依赖只有 pytest；运行依赖目前没有 PyYAML | none |
| `web/package.json` | yes | 网页用 Vite + React；`npm run build` 产出静态文件；`oxlint` 做前端检查 | none |
| `docs/design.md` | yes | 不写 `.env`；路径不得离开工作区；网页三栏布局 | 与规格 04 冲突：设计文档写不把 `git push` 交给代理；规格允许普通 `git push` 进入审批。以规格 04 为准 |

规范置信度：中。根目录 `README.md`、`pyproject.toml` 和 `docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/workspace/guard.py` | 现有命令硬拦截。本次改为正则黑名单，并保持普通 `git push` 不被拒绝。 |
| `microcode/workspace/paths.py` | 内置工具路径沙箱。本次保持 `resolve()` 后再判断是否仍在工作区内。 |
| `microcode/workspace/edit.py` | 写入 `.env` 的现有拒绝。本次保持不变。 |
| `microcode/tools/run_command.py` | 执行前调用黑名单，再进入审批。 |
| `microcode/tools/git.py` | `git` 工具继续只提供 `status`、`diff`、`log`、`add`、`commit`。 |
| `microcode/session/permissions.py` | 现有 JSON 记住放行、模式解析和 `/permissions` 解析。本次改为分层 YAML 规则。 |
| `microcode/session/store.py` | 会话 JSON。本会话规则写在这里。 |
| `microcode/memory/store.py` | 用户目录解析已使用 `MICROCODE_HOME` 或 `~/.microcode`。用户级规则沿用同一目录约定。 |
| `microcode/tools/registry.py` | `ToolContext.approve()` 和写文件批准。本次按黑名单、模式、四层规则、询问的顺序判断。 |
| `microcode/workspace/mcp.py` | MCP 工具包装。本次在 `call_tool` 前走同一套审批。 |
| `microcode/app/main.py` | CLI 审批提示和权限加载。 |
| `microcode/app/repl.py` | `/permissions` 查看、删除和清空。 |
| `microcode/tui/app.py` | TUI 审批结果映射。 |
| `microcode/tui/keys.py` | TUI 审批按键。 |
| `microcode/tui/chrome.py` | TUI 审批提示文案。 |
| `microcode/server/app.py` | 网页进程加载权限。 |
| `microcode/server/turns.py` | 网页审批决定映射到本次、本会话、始终允许。 |
| `web/src/App.jsx` | 网页审批面板增加 Session，并保持三栏布局。 |
| `pyproject.toml` | 增加 PyYAML，供 `yaml.safe_load` 读取规则。 |
| `.gitignore` | 改为可提交 `.microcode/permissions.yaml`，继续忽略本地 YAML 和会话文件。 |
| `tests/test_command_guard.py` | 黑名单、普通 `git push`，以及 allow / `yes` 不能打开黑名单。 |
| `tests/test_permission_rules.py` | 新建：分层优先级、同层 deny、无效 YAML、迁移、模式、三种放行、MCP 审批。 |
| `tests/test_permissions.py` | 现有模式、拒绝和 `/permissions` 回归。始终允许的落点从 JSON 改为本地 YAML。 |
| `tests/test_tools.py` | 现有路径越界和 `.env` 写入拒绝回归。 |
| `tests/test_git.py` | 现有 git 工具动作回归。 |
| `tests/test_mcp.py` | 现有 MCP 连接边界回归。 |
| `tests/test_web_decisions.py` | 现有网页审批回归，并覆盖 Session 决定。 |
| `tests/test_tui.py` | TUI 审批按键回归。 |
| `tests/test_repl.py` | CLI `/permissions` 回归。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 新增测试放在 `tests/`，与现有 `test_*.py` 命名一致。
- 网页改动后运行 `npm run build`；需要时再运行 `npm run lint`。
- 只新增 PyYAML。读取权限 YAML 必须使用 `yaml.safe_load`。
- 证明材料只用临时目录、`--mock`、本地替身和本地 pytest，不写入真实密钥，也不读写真实用户主目录里的规则文件。
- 实现默认图路径时，不要改 `microcode/agent/loop.py` 的现有 for-loop 行为。

## Tasks

### [x] 1.0 用正则拦住高危命令，并保持内置工具路径沙箱

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py -q` 通过，证明高危命令被拒绝，普通 `git push` 不被黑名单拒绝。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py -k "blacklist_survives_allow" -q` 通过，证明本地 allow 或 `/mode yes` 仍不能执行 `git push --force`。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_tools.py -k "env or escape" -q` 通过，证明写入 `.env` 仍被拒绝，内置工具仍不能离开工作区。

#### 1.0 Tasks

- [x] 1.1 修改 `microcode/workspace/guard.py`：`refuse_command()` 在拆出 argv 之后，用正则检查命令文本。命中时返回失败原因，不进入审批。
- [x] 1.2 黑名单覆盖现有硬拦截：空命令、多行命令、管道和重定向、`rm -rf`、现有 Windows 递归删除、`chmod 777`、`git reset --hard`、`git clean`、`git push --force`、PowerShell 编码执行，以及 `format`、`mkfs`、`fdisk`、`diskpart`、`dd`、`shutdown`、`reboot`。
- [x] 1.3 普通 `git push` 不得被黑名单拒绝。`run_command` 继续不经过 shell。`git` 工具继续只提供现有五个动作。
- [x] 1.4 黑名单只作用在 `run_command`。保持 `microcode/workspace/paths.py` 的内置路径沙箱，以及 `microcode/workspace/edit.py` 对 `.env` 的拒绝。不给命令进程或 MCP 进程加路径沙箱。
- [x] 1.5 在 `tests/test_command_guard.py` 增加普通 `git push` 不被黑名单拒绝的断言，并增加 `blacklist_survives_allow`：本地 allow 或 `yes` 模式仍不能执行 `git push --force`。保持 `run_command` 只限制工作目录；不为命令进程或 MCP 进程新增路径沙箱。
- [x] 1.6 运行 `.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py tests/test_tools.py tests/test_git.py -q`。

### [x] 2.0 用分层 YAML 规则决定 allow 和 deny

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k precedence -q` 通过，证明本地 allow 盖过会话、项目和用户 deny，且本地未命中时会话 deny 盖过项目 allow。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k same_layer_deny -q` 通过，证明同一层里匹配的 deny 盖过 allow。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k invalid_yaml -q` 通过，证明无效 YAML 使该次工具调用失败，并且没有执行写入或命令。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k migrate_json -q` 通过，证明旧 `permissions.json` 里的命令迁入本地 YAML 后不再询问。
- CLI: 在临时目录准备四层规则后，运行 `.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/permissions"`，输出包含本地、会话、项目、用户四层路径。

#### 2.0 Tasks

- [x] 2.1 在 `pyproject.toml` 增加 PyYAML。在 `microcode/session/permissions.py` 解析 `工具名(模式)`。工具名使用本项目现有名字。拒绝 `Bash(...)`。未写前缀的条目是 allow，`deny:` 前缀是 deny。
- [x] 2.2 实现模式匹配：没有通配符时整段精确匹配。`*` 匹配任意长度字符，包括空格和 `/`。`?` 匹配一个字符。`write_file(docs/*)` 必须能匹配 `docs/a.md`。
- [x] 2.3 读取四层规则：本地 `.microcode/permissions.local.yaml`，会话 `.microcode/sessions/<id>.json`，项目 `.microcode/permissions.yaml`，用户 `~/.microcode/permissions.yaml` 或 `MICROCODE_HOME`。YAML 只用 `yaml.safe_load`。缺失文件表示该层没有规则。
- [x] 2.4 实现优先级：某一层给出结论后不再看更低层。同一层里匹配的 deny 盖过 allow。文件存在但 YAML 无效或条目无法解析时，该次工具调用失败，并指出是哪一层文件无效，不得当成没有拒绝。
- [x] 2.5 修改 `.gitignore`：忽略 `.microcode/` 下的本地状态，但不再忽略 `.microcode/permissions.yaml`。`.microcode/permissions.local.yaml` 和会话文件继续忽略。
- [x] 2.6 若工作区仍有 `.microcode/permissions.json`，把它的写路径和命令迁成当地 YAML 的 allow 规则。迁移成功后不再把该 JSON 当作现行规则来源。
- [x] 2.7 修改 `/permissions`：查看时按层打印四层路径和条目；空层打印“无规则”。`remove` 和 `clear` 只改会话级和本地级。项目级和用户级标明手改文件。
- [x] 2.8 新建 `tests/test_permission_rules.py`。测试名必须能被这些过滤命中：`precedence`、`same_layer_deny`、`invalid_yaml`、`migrate_json`。同时覆盖 glob、`Bash(...)` 不被接受，以及带 Python 对象标签的 YAML 失败关闭、不会被构造成可执行对象。用户级目录用 `MICROCODE_HOME` 指到临时目录。
- [x] 2.9 运行 `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_repl.py -q`，并运行本父任务中的 CLI `/permissions` 命令。

### [x] 3.0 保留三种权限模式，并提供本次、本会话、始终允许

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k "read_mode or yes_mode" -q` 通过，证明 `read` 下本地 allow 仍不能写文件，`yes` 跳过未命中 deny 的询问，但 deny 仍然失败。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k "session_allow or always_allow" -q` 通过，证明本会话放行只在同一会话生效，始终允许写入 `permissions.local.yaml`。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permissions.py -k "reject or read_mode" -q` 通过，证明用户拒绝后模型仍能继续，只读模式仍拦截写入。
- 网页: 启动 `.\.venv\Scripts\python.exe -u -m microcode.server.main --cwd <temp> --mock`，打开 `http://127.0.0.1:8765`，审批面板能看到本次、本会话、始终允许和拒绝，三栏布局保持不变。

#### 3.0 Tasks

- [x] 3.1 保持 `ask`、`yes`、`read` 三个模式名称和 `/mode` 入口不变。`read` 拦截写和命令，即使本地 YAML 有 allow。
- [x] 3.2 修改 `ToolContext.approve()`：先看模式和四层规则。命中 deny 则直接拒绝。`yes` 不能打开 deny。`ask` 下规则 allow 则不再询问，四层都没有结论时才询问。
- [x] 3.3 询问提供本次、本会话、始终允许和拒绝。本次不写文件。本会话写入当前会话 JSON。始终允许写入 `.microcode/permissions.local.yaml`，不写项目级或用户级。写文件继续可以在批准前修改内容。
- [x] 3.4 修改 CLI `microcode/app/main.py` 和 TUI `microcode/tui/keys.py`、`microcode/tui/chrome.py`、`microcode/tui/app.py`：本次 `y`，本会话 `s`，始终允许 `a`，拒绝 `n`。写文件保留编辑选项。
- [x] 3.5 修改 `web/src/App.jsx` 和 `microcode/server/turns.py`：审批面板在 Yes 和 Always 旁增加 Session。保留 No、Edit、Cancel。三栏布局不变。
- [x] 3.6 权限拒绝、黑名单命中、deny 规则和只读拦截都作为该次工具的失败结果返回。默认图路径把该结果交回模型，本轮继续。
- [x] 3.7 更新 `tests/test_permissions.py`：始终允许改断言本地 YAML，不再断言 `permissions.json`。保留本次放行不落盘的现有用例。增加名称含 `reject` 的用例，证明用户拒绝后模型仍能继续。在 `tests/test_permission_rules.py` 增加名称含 `read_mode`、`yes_mode`、`session_allow`、`always_allow` 的用例。
- [x] 3.8 运行 `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_tui.py tests/test_web_decisions.py -q`，并在网页 mock 服务上核对审批面板和三栏布局。网页改动后运行 `npm run build`。

### [x] 4.0 让 MCP 调用走同一套规则、模式和审批

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k mcp_deny -q` 通过，证明本地 deny 命中时 MCP 替身收不到调用，本轮继续。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k mcp_reject -q` 通过，证明没有规则时 MCP 调用进入审批，用户拒绝后替身收不到调用。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_mcp.py -q` 通过，证明现有 MCP 连接边界没有被改掉。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_command_guard.py tests/test_mcp.py -q` 通过，并且 `git check-ignore -v .microcode/permissions.yaml` 不忽略该文件，`.microcode/permissions.local.yaml` 仍被忽略。

#### 4.0 Tasks

- [x] 4.1 修改 `microcode/workspace/mcp.py` 的 `_wrap_tool()`：在 `call_tool` 之前调用与内置工具相同的规则、模式和审批。工具名保持 `mcp__<server>__<tool>`。
- [x] 4.2 MCP 规则的模式匹配该调用参数的稳定单行文本。`*` 可以匹配任意参数。
- [x] 4.3 deny、`read` 模式和用户拒绝都不得发出这次 MCP 调用。allow、`yes` 模式和用户放行后才发出调用。没有审批回调时，现有连接测试仍可在规则和模式之后执行。
- [x] 4.4 网页继续不自动连接 MCP。MCP 调用被拒绝时本轮继续。晚到结果不得改写已经结束的拒绝结果。取消或拒绝说明不得包含密钥、令牌或完整的敏感请求内容。
- [x] 4.5 在 `tests/test_permission_rules.py` 用现有本地 MCP 替身增加名称含 `mcp_deny` 和 `mcp_reject` 的用例。不依赖真实外网。`mcp_reject` 的失败说明不得包含替身参数里的占位密钥。
- [x] 4.6 运行 `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_command_guard.py tests/test_mcp.py tests/test_tools.py tests/test_git.py -q`，并检查 `.gitignore` 对项目级和本地级规则文件的效果。
