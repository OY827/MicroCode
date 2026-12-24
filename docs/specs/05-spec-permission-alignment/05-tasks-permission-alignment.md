# 05-tasks-permission-alignment.md

对应规格：`docs/specs/05-spec-permission-alignment/05-spec-permission-alignment.md`

实现时采用以下已记录假设：

- 白名单按精确大小写匹配。`PWD` 不视为 `pwd`。
- 禁写失败信息使用现有风格的英文句子，并带上被拒绝的路径。
- 规格 04 的四层规则、`ask` / `yes` / `read`、三种放行和 MCP 审批保持不变。
- plan-only 继续按规格 02 拦截全部非只读工具。
- `docs/design.md` 仍写着不把 `git push` 交给代理。规格 04 和规格 05 允许普通 `git push` 进入审批。实现以规格 05 为准。
- `README.md` 仍写着写文件和跑命令默认审批。规格 05 允许白名单命令在 `ask` 下不再询问。实现以规格 05 为准。
- 不改 `MICROCODE_AGENT_ENGINE=loop` 的循环体。
- 测试里的用户级规则目录用 `MICROCODE_HOME` 指到临时目录。
- OS 级沙箱、`/sandbox` 和 Bash 工具本次不做。
- 网页不改 `web/src/App.jsx`。三端共用现有 `ToolContext.approve()`，白名单命中后不再弹出审批。

父任务按依赖排列：先做白名单和判定顺序，再补黑名单和禁写，最后回归规格 04、规格 02 和三个运行面。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；用 pytest 回归；默认图路径；写文件和跑命令默认审批；路径限制在工作区内 | 与规格 05 冲突：README 写跑命令默认审批；规格允许白名单命令在 `ask` 下不再询问。以规格 05 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；开发依赖为 pytest；已有 PyYAML | none |
| `web/package.json` | yes | 网页用 Vite + React；`npm run build` 产出静态文件；`oxlint` 做前端检查 | none |
| `docs/design.md` | yes | 不写 `.env`；路径不得离开工作区；网页三栏布局 | 与规格 04/05 冲突：设计文档写不把 `git push` 交给代理；规格允许普通 `git push` 进入审批。以规格 05 为准 |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json` 和 `docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/workspace/guard.py` | 现有命令硬拦截。本次增加白名单匹配，并保持现有黑名单。 |
| `microcode/tools/run_command.py` | 先走黑名单，再进入审批。白名单只作用于这个工具。 |
| `microcode/tools/registry.py` | `ToolContext.approve()` 的判定顺序。本次在 deny 和 `read` 之后、`yes` 之前插入白名单放行。 |
| `microcode/workspace/edit.py` | 现有 `.env` 禁写。本次扩大到权限文件、技能目录和 `mcp.json`。 |
| `microcode/workspace/paths.py` | 路径先 `resolve()`。禁写使用解析后的工作区相对路径。 |
| `microcode/tools/batch_ops.py` | `batch_copy`、`batch_move`、`batch_delete` 也要走同一套禁写。 |
| `microcode/tools/write_file.py` | 通过 `apply_file_change` 写入，禁写在这里生效。 |
| `microcode/tools/edit_file.py` | 同上。 |
| `microcode/tools/patch_file.py` | 同上。 |
| `microcode/tools/git.py` | `git` 工具保持现有动作；暂存 `.env` 的现有拒绝保持不变。 |
| `microcode/session/permissions.py` | 四层规则和 `/permissions` 写入本地 YAML。本次不改规则语义。 |
| `microcode/workspace/mcp.py` | MCP 继续走同一套审批。白名单不自动放行 MCP。 |
| `microcode/agent/graph.py` | plan-only 继续在图路径拦截非只读工具。 |
| `microcode/agent/loop.py` | 旧 loop 路径本次不改。 |
| `microcode/server/app.py` | 网页继续不自动连接 MCP。 |
| `tests/test_permission_alignment.py` | 新建：白名单、判定顺序、禁写和文档高危模式。 |
| `tests/test_command_guard.py` | 现有黑名单、普通 `git push`、allow / `yes` 不能打开黑名单。 |
| `tests/test_tools.py` | 现有路径越界和 `.env` 写入拒绝回归。 |
| `tests/test_batch_ops.py` | 批量写操作的禁写回归。 |
| `tests/test_permission_rules.py` | 规格 04 分层规则、模式、MCP 审批回归。 |
| `tests/test_permissions.py` | 现有模式和 `/permissions` 回归。 |
| `tests/test_plan_only.py` | plan-only 仍拦截写类工具。 |
| `tests/test_mcp.py` | MCP 连接边界回归。 |
| `tests/test_git.py` | `git` 工具现有动作回归。 |
| `tests/test_repl.py` | CLI `/mode` 回归。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 新增测试放在 `tests/`，与现有 `test_*.py` 命名一致。
- 本次不改网页前端，不要求 `npm run build`。
- 不新增依赖。读取权限 YAML 继续使用 `yaml.safe_load`。
- 证明材料只用临时目录、`--mock`、本地替身和本地 pytest，不写入真实密钥，也不读写真实用户主目录里的规则文件。
- 实现默认图路径时，不要改 `microcode/agent/loop.py` 的现有 for-loop 行为。

## Tasks

### [x] 1.0 为 `run_command` 增加安全命令白名单，并按确认顺序判定

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_alignment.py -q -k "whitelist"` 通过，证明 `ask` 下 `pwd` 或 `git status` 不询问并真正执行，`python -c "print(1)"` 仍进入审批。
- Test: 同一文件中，本地 `deny: run_command(git status)` 命中时白名单命令不执行；`read` 模式下 `pwd` 被拒绝。
- CLI: 临时工作区里 `/mode ask` 后用 `--mock` 跑一条白名单命令，输出中没有该次审批提示，且命令结果回到会话。

#### 1.0 Tasks

- [x] 1.1 在 `microcode/workspace/guard.py` 增加固定白名单和 `is_safe_command()`。去掉首尾空白后，整句相等或“名单项 + 一个空格 + 参数”才算命中。`git statusfoo` 不命中。命令含 `|`、`;`、`&&`、`>`、`$(` 或反引号时返回否。大小写精确匹配。
- [x] 1.2 调整 `ToolContext.approve()`：无效规则和 deny 先失败；然后 `read` 拒绝；然后规则 allow 放行；然后仅当工具是 `run_command` 且 `is_safe_command(key)` 为真时放行且不询问；然后 `yes` 放行；否则保持现有询问和三种放行。
- [x] 1.3 保持 `run_command` 先调用 `refuse_command()`。拆分失败或黑名单命中时不得进入白名单放行。`git`、`test_runner`、`web_fetch`、`web_search` 和 MCP 不走白名单。
- [x] 1.4 新建 `tests/test_permission_alignment.py`，覆盖：名单命中、`git status -sb` 命中、`git statusfoo` 不命中、Tab 分隔不命中、`ask` 下 `pwd` 不询问并执行、deny 盖过白名单、`read` 拒绝 `pwd`、`python -c "print(1)"` 仍询问、`yes` 和非白名单 allow 仍按规格 04 生效。
- [x] 1.5 在临时工作区用 `--mock` 做 CLI 证明：`/mode ask` 后白名单命令不再出现审批提示。

### [x] 2.0 保持并补齐黑名单，并禁止内置写类工具改写敏感路径

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py -q` 通过，证明现有黑名单仍在，普通 `git push` 不被拒绝，`git push --force` 仍被拒绝。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_alignment.py -q -k "blacklist or denywrite"` 通过，证明 fork bomb 或 `curl` 管道到 shell 失败且不询问，并且 `write_file` 不能改写 `.microcode/permissions.local.yaml`。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_tools.py tests/test_batch_ops.py -q` 通过，证明路径越界和普通文件写入审批仍可用。

#### 2.0 Tasks

- [x] 2.1 保持 `refuse_command()` 的现有硬拦截。为文档中的根目录 `rm -rf`、`mkfs`、`dd` 写设备、`chmod -R 777 /`、fork bomb、`curl`/`wget` 管道到 shell、重定向覆盖磁盘设备补测试。已被管道、重定向或现有黑名单拦住的项，断言仍然失败即可。
- [x] 2.2 增加禁写判断：解析后的路径若是名为 `.env` 的文件、`.microcode/permissions.local.yaml`、`.microcode/permissions.yaml`、`.microcode/mcp.json`，或位于 `.microcode/skills/` 下，则拒绝写入。失败信息带上路径。
- [x] 2.3 让 `write_file`、`edit_file`、`patch_file`、`batch_copy`、`batch_move`、`batch_delete` 都走这套禁写。`batch_copy` 和 `batch_move` 的目标路径命中禁写时失败。
- [x] 2.4 确认 `/permissions`、始终允许和本会话放行仍能写本地级或会话级规则。确认 `read_file` 读取禁写名单中的路径不因本次新增拒绝。
- [x] 2.5 在 `tests/test_permission_alignment.py` 增加 denywrite 用例：写入 `permissions.local.yaml`、`permissions.yaml`、`.microcode/skills/demo/SKILL.md`、`.microcode/mcp.json` 失败且内容不变；写入普通文件仍走现有审批；`../` 绕不过禁写。
- [x] 2.6 回归 `tests/test_command_guard.py`、`tests/test_tools.py` 和 `tests/test_batch_ops.py`。

### [x] 3.0 回归四层规则、三种模式、plan-only、MCP 和三个运行面

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_mcp.py tests/test_plan_only.py tests/test_git.py -q` 通过，证明本地优先、同层 deny、无效 YAML 失败关闭、`yes` 不能打开 deny、MCP deny 仍阻止替身调用、plan-only 仍拦截写入、`git` 工具动作不变。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_permission_alignment.py -q -k "continue_turn or modes"` 通过，证明拒绝或 `read` 拦截后本轮继续，且没有新增模式名。
- CLI: `/mode read` 后白名单命令失败；`/mode ask` 后同一条命令不再询问。
- Diff: `microcode/agent/loop.py`、`web/src/App.jsx` 和 `microcode/server/app.py` 的 MCP 连接边界相对本次开始时保持不变。

#### 3.0 Tasks

- [x] 3.1 回归规格 04：`tests/test_permission_rules.py` 和 `tests/test_permissions.py`。确认规则仍是 `工具名(模式)`，不接受 `Bash(...)`，始终允许仍写完整主体。
- [x] 3.2 回归 `tests/test_plan_only.py`，确认 plan-only 打开后 `write_file` 仍被拦截，且没有计划文件写例外。
- [x] 3.3 回归 MCP：本地 deny 时替身收不到调用；白名单不自动放行 MCP；`read` 和用户拒绝仍阻止调用。现有 `tests/test_mcp.py` 继续通过。
- [x] 3.4 增加用例：白名单拒绝、禁写失败或 `read` 拦截后，脚本模型仍能收到失败结果并继续回复。
- [x] 3.5 用 CLI 证明 `/mode read` 与 `/mode ask` 对同一条白名单命令的差别。确认 `/mode` 仍只接受 `ask`、`yes`、`read`。
- [x] 3.6 确认默认图路径、CLI、TUI、网页都经过同一套 `approve()`。不改 `loop.py`，不改网页三栏布局，网页仍不自动连接 MCP。
- [x] 3.7 运行 `.\.venv\Scripts\python.exe -m pytest -q`，确认全量回归通过。
