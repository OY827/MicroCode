# 13-tasks-bash-alignment.md

对应规格：`docs/specs/13-spec-bash-alignment/13-spec-bash-alignment.md`

实现时采用以下已记录假设：

- 黑名单命中、超时、取消和 `cwd` 越界的具体句子由实现选择，只要信息完整，并且超时与取消能区分。
- 提示用户把自定义 Agent 定义和 Hook 条件里的 `run_command` 改成 `Bash`，至少写进 `README.md` 或 `docs/hook-system-design.md`。
- 控制符判定继续沿用规格 05 的字符标记：`|`、`;`、`&&`、`>`、`$(`、反引号。本次不做按引号解析的完整 shell 语法树。
- 证明里的串联命令使用当前平台默认 shell 能执行的写法。Windows 证明不依赖 Git Bash。
- 后台任务启动改为始终把命令字符串交给系统 shell。
- 重放映射只发生在执行旧会话调用时。工具表仍不注册 `run_command`。自定义 Agent 定义和 Hook 条件不自动映射旧名字。
- 权限、取消、MCP 审批、Skill `fork`、Hook `agent`、规格 07 压缩、规格 11 子 Agent 和规格 12 Worktree 保持现有语义，只把命令工具换成 `Bash`。
- 测试不联网、不调用真实模型。CLI 证明使用 `--mock --once --yes`。
- 现有测试里断言“拒绝管道或串联”的用例，实现时改成规格 13 的新行为；专门证明旧规则或旧重放的用例除外。

父任务按依赖排列：先做工具名、shell 执行和保留的运行行为，再做黑名单、白名单和权限规则，最后做集成、兼容和三端接入。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；写文件和跑命令要审批；工作区状态在 `.microcode/` | 尚未写命令工具名 `Bash`。任务 3.8 补上，实现以规格 13 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；已依赖 PyYAML；不新增依赖 | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏；`/undo` 只恢复文件 | 尚未写 `Bash`。任务 3.8 补上，实现以规格 13 为准 |
| `.gitignore` | yes | `.microcode/*` 已忽略，只放行 permissions、hooks、agents | none |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json`、`docs/design.md` 和 `.gitignore` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/tools/run_command.py` | 命令工具实现。改名为 `Bash`，改为 shell 执行，保留参数、超时和后台。 |
| `microcode/tools/process.py` | 前台流式执行。需要支持把命令字符串交给系统 shell。 |
| `microcode/session/jobs.py` | 后台任务启动。改为始终走 shell。 |
| `microcode/workspace/guard.py` | 黑名单、白名单和控制符判定。改为整行检查，并补上管道到 shell 等模式。 |
| `microcode/session/permissions.py` | 规则解析和旧 `run_command(...)` 映射。 |
| `microcode/tools/registry.py` | 白名单自动放行、内部超时和工具查找。 |
| `microcode/tools/__init__.py` | 内置工具注册表。 |
| `microcode/hooks/invoke.py` | Explore、plan-only、权限主体，以及旧调用重放映射。 |
| `microcode/agents/filter.py` | Explore 过滤和只读命令判定。 |
| `microcode/agents/models.py` | 后台子 Agent 工具白名单。 |
| `microcode/app/shortcuts.py` | `/cmd` 内部改调 `Bash`。 |
| `microcode/app/main.py` | 系统提示改用 `Bash`，并写明可用 shell 管道和串联。 |
| `microcode/model/mock.py` | mock 脚本改发 `Bash`。 |
| `microcode/tools/await_job.py` | 说明改为后台 `Bash`。 |
| `microcode/tools/git.py` | 说明里提到的命令工具名。 |
| `microcode/tools/test_runner.py` | 说明里提到的命令工具名。 |
| `microcode/tools/batch_ops.py` | 继续要求复制、移动、删除不要走命令工具。 |
| `microcode/agent/graph.py` | 图路径按调用名执行工具，需接到重放映射。 |
| `microcode/agent/loop.py` | loop 路径同样执行工具。 |
| `web/src/App.jsx` | 网页命令工具集合改认 `Bash`。 |
| `README.md` | 说明工具名、shell、超时和后台收取，并提示旧定义和 Hook 条件要人手改。 |
| `docs/design.md` | 当前设计说明改用 `Bash`。 |
| `docs/hook-system-design.md` | Hook 示例改用 `Bash`，并提示旧条件要人手改。 |
| `tests/test_tool_contract.py` | 内置工具名列表。 |
| `tests/test_tools.py` | 命令执行、cwd 和拒绝行为。 |
| `tests/test_command_stream.py` | 增量输出、取消和超时。 |
| `tests/test_jobs.py` | 后台命令。 |
| `tests/test_shortcuts.py` | `/cmd`。 |
| `tests/test_command_guard.py` | 黑名单和管道行为。 |
| `tests/test_permission_alignment.py` | 白名单、deny、`read`。 |
| `tests/test_permission_rules.py` | 规则语法。 |
| `tests/test_permissions.py` | 始终允许写入。 |
| `tests/test_tool_timeout.py` | `Bash` 内部超时仍为 120 秒。 |
| `tests/test_agents.py` | Explore、后台白名单、自定义定义不映射。 |
| `tests/test_plan_only.py` | plan-only 拦截命令。 |
| `tests/test_hooks.py` | Hook 条件不映射旧名字。 |
| `tests/test_worktree.py` | Worktree 子 Agent 的命令 cwd。 |
| `tests/test_tui.py` | TUI 命令调用。 |
| `tests/test_web_commands.py` | 网页命令调用。 |
| `tests/test_repl.py` | CLI 回放和命令过程。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 证明材料只用临时目录、`--mock`、脚本模型和本地 pytest。
- 现有权限、取消、超时、plan-only、MCP 审批和规格 07 压缩测试应继续通过。
- 历史规格 01 到 12 的验收记录不回写。

## Tasks

### [x] 1.0 把命令工具改名为 `Bash`，并改为经过系统 shell 执行

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py tests/test_tools.py tests/test_command_stream.py tests/test_jobs.py tests/test_shortcuts.py tests/test_tool_timeout.py` 证明工具表含 `Bash`、不含模型可见的 `run_command`；普通命令和 `echo hi && echo bye` 能跑；前台有增量输出；取消或超时后进程退出；`cwd` 不能逃出工具工作区；`background=true` 能用 `await_job` 收取；`Bash` 内部超时仍为 120 秒。
- CLI: `.\.venv\Scripts\microcode.exe --cwd <tmp> --mock --yes` 后执行 `/cmd echo hi && echo bye`，输出含两段文本，过程里的工具名是 `Bash`。

#### 1.0 Tasks

- [x] 1.1 把命令工具名改为 `Bash`。`microcode/tools/__init__.py` 只注册 `Bash`，不注册 `run_command`，也不做模型可见别名。`INTERNAL_TIMEOUT_LIMITS` 改为 `Bash: 120`。
- [x] 1.2 保留参数 `command`、`timeout`、`cwd`、`background`。默认超时 30 秒，小于 1 失败，大于 120 按 120 执行。`cwd` 继续走 `resolve_tool_path`，不能逃出当前工具工作区。
- [x] 1.3 前台执行改为把 `command` 交给系统 shell。POSIX 用 `/bin/sh`，Windows 用系统默认 shell。继续流式读取 stdout/stderr，结束后给出 `exit_code` 摘要，超过 8000 字符截断。非零退出码失败。
- [x] 1.4 取消或超时后结束该 shell 及其子进程，保留已读输出。超时与取消可区分。`await_job` 等待超时仍返回“仍在运行”。
- [x] 1.5 `background=true` 立刻返回 job id。后台启动与前台一样走系统 shell，不再传入 argv。随后仍用 `await_job` 收取。
- [x] 1.6 `/cmd` 继续作为人手入口，内部改调 `Bash`。不新增 `/bash`。`git` 和 `test_runner` 保持独立工具。
- [x] 1.7 把任务 1.0 相关测试改到新工具名和新 shell 行为，并运行本任务证明。串联用例使用当前平台默认 shell 能执行的写法。

### [x] 2.0 把黑名单改到整行检查，并按 `Bash` 收紧白名单和权限规则

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_command_guard.py tests/test_permission_alignment.py tests/test_permission_rules.py tests/test_permissions.py` 证明 `git status && git push --force` 和 `curl` 管道到 shell 在询问前失败；`echo hi && echo bye` 不被黑名单拒绝；`ask` 下 `git status` 不询问、`git status | cat` 要询问；旧 `deny: run_command(git status)` 仍拦住 `Bash`；`Bash(git *)` 不放行带 `&&` 的命令；精确 allow 可以放行完整串联命令；`read` 下 `pwd` 被拒绝。

#### 2.0 Tasks

- [x] 2.1 黑名单改在整行上检查现有危险模式。继续拒绝空命令和多行命令。不再仅仅因为 `|`、`&&`、`;` 或重定向就拒绝。普通 `git push` 仍不拦截。
- [x] 2.2 把规格 05 仍须失败、原先主要靠拒绝管道或重定向拦住的模式并入整行黑名单，至少包括 `curl` 或 `wget` 管道到 shell，以及重定向覆盖磁盘设备。这些命令不得进入审批。
- [x] 2.3 `yes`、白名单和 allow 仍不能打开黑名单。黑名单在审批前执行。
- [x] 2.4 白名单继续只作用于 `Bash`。名单项和匹配方式保持规格 05。命令中出现 `|`、`;`、`&&`、`>`、`$(` 或反引号时不得按白名单放行。
- [x] 2.5 解析器接受 `Bash(...)`，不再把 `Bash` 当成非法别名。读入 `run_command(...)` 时按 `Bash` 判断。`/permissions` 和新的始终允许写入 `Bash(...)`，主体仍是完整命令。
- [x] 2.6 判定顺序保持：黑名单；无效规则和 deny；`read`；规则 allow；白名单；`yes`；询问。deny 按整行匹配。没有通配符的 allow 按整句精确匹配，带控制符的完整命令也可以被精确 allow 放行。
- [x] 2.7 带 `*` 或 `?` 的 allow 只自动放行没有规格 05 控制符标记的命令。`Bash(git *)` 不能放行 `git status && echo hi`。
- [x] 2.8 路径沙箱继续只约束内置文件工具。不给命令进程加 OS 级沙箱。运行任务 2.0 的证明。

### [x] 3.0 把子 Agent、Hook、重放、提示词和三端入口改认 `Bash`

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_agents.py tests/test_plan_only.py tests/test_hooks.py tests/test_worktree.py tests/test_tui.py tests/test_web_commands.py tests/test_repl.py` 证明 Explore / plan-only 边界仍在；自定义定义和 Hook 条件不映射旧名字；旧 `run_command` 调用重放时执行 `Bash`；Worktree 子 Agent 的命令在该树内执行；图路径和 loop 路径对同一条串联命令给出同类结果。
- CLI: `.\.venv\Scripts\microcode.exe --mock --once --yes` 完成一条调用 `Bash` 的任务，输出里没有模型侧 `run_command`。
- Diff: `README.md`、`docs/design.md`、`docs/hook-system-design.md` 写明命令工具名是 `Bash`，并提示旧定义项和 Hook 条件需要人手改。

#### 3.0 Tasks

- [x] 3.1 Explore 只允许只读 `git` 和通过 `is_safe_command()` 的 `Bash`。带控制符的命令失败。plan-only 继续拦截全部 `Bash`。后台白名单改认 `Bash`。
- [x] 3.2 自定义 Agent 定义的 `tools` 和 `disallowedTools` 不把 `run_command` 映射成 `Bash`。`tools: [run_command]` 看不到 `Bash`；`tools: [Bash]` 看得到；`disallowedTools: [run_command]` 拦不住 `Bash`。
- [x] 3.3 Hook 条件按实际工具名比较。`tool == "run_command"` 对 `Bash` 调用不命中；`tool == "Bash"` 能命中。不改 Hook `command` 执行器。
- [x] 3.4 在 `invoke_tool` 查找工具之前，把旧调用名 `run_command` 映射成 `Bash`。图路径和 loop 路径都走这一处。工具表仍不注册 `run_command`。
- [x] 3.5 系统提示、工具说明、mock 脚本和网页 `RUN_TOOLS` 改用 `Bash`。提示写明可以通过 shell 使用管道和串联。复制、移动、删除仍走批量文件工具。
- [x] 3.6 Worktree 子 Agent 的 `Bash` 默认在该树内执行，逃出该根的 `cwd` 失败。合并不做内置工具时，主 Agent 改用 `Bash` 并走审批。
- [x] 3.7 图路径和 loop 路径对同一条 `Bash` 串联命令给出同类结果。CLI、TUI、网页对同一条调用给出同类结果。
- [x] 3.8 更新 `README.md`、`docs/design.md` 和 `docs/hook-system-design.md`。写明工具名、shell、超时、后台收取，以及旧定义项和 Hook 条件需要人手改。历史规格不回写。
- [x] 3.9 运行任务 3.0 的证明、CLI 证明和全量 pytest。确认权限、取消、MCP 审批和压缩回归仍通过。

## 需求到测试对照

| 规格要求 | 任务 | 计划证明 |
| --- | --- | --- |
| 工具表只注册 `Bash`，不暴露 `run_command` | 1.1 | `tests/test_tool_contract.py` |
| 参数、默认 30 秒、上限 120 秒、执行层兜底 | 1.2、1.1 | `tests/test_tools.py`、`tests/test_tool_timeout.py` |
| `cwd` 解析且不能逃出工具根；Worktree 默认在该树执行 | 1.2、3.6 | `tests/test_tools.py`、`tests/test_worktree.py` |
| 前台和后台都走系统 shell | 1.3、1.5 | `tests/test_tools.py`、`tests/test_jobs.py` |
| POSIX `/bin/sh`，Windows 系统默认 shell | 1.3 | `tests/test_tools.py` |
| 流式输出、完整摘要、8000 字符截断、非零失败 | 1.3 | `tests/test_command_stream.py` |
| 取消或超时结束进程树，二者可区分 | 1.4 | `tests/test_command_stream.py` |
| `await_job` 等待超时不结束后台进程 | 1.4 | `tests/test_jobs.py`、`tests/test_command_stream.py` |
| `/cmd` 内部改调 `Bash`，不新增 `/bash` | 1.6 | `tests/test_shortcuts.py`、CLI `/cmd` |
| 保留 `git` 和 `test_runner` | 1.6 | `tests/test_tool_contract.py` |
| 空命令、多行命令和现有黑名单整行检查 | 2.1 | `tests/test_command_guard.py` |
| 不再仅因管道、串联、重定向拒绝 | 2.1 | `tests/test_command_guard.py` |
| `curl`/`wget` 管道到 shell、重定向覆盖磁盘设备仍询问前失败 | 2.2 | `tests/test_command_guard.py` |
| `yes`、白名单、allow 不能打开黑名单 | 2.3 | `tests/test_command_guard.py`、`tests/test_permission_alignment.py` |
| 白名单只作用于 `Bash`，控制符不算安全 | 2.4 | `tests/test_permission_alignment.py` |
| 新规则 `Bash(...)`，旧 `run_command(...)` 继续命中 | 2.5 | `tests/test_permission_rules.py`、`tests/test_permissions.py` |
| 判定顺序、deny 整行、精确 allow 可放行串联命令 | 2.6 | `tests/test_permission_alignment.py` |
| 通配符 allow 不放行带控制符的命令 | 2.7 | `tests/test_permission_alignment.py` |
| `read` 拒绝全部 `Bash` | 2.6 | `tests/test_permission_alignment.py` |
| 路径沙箱不关进命令进程 | 2.8 | `tests/test_permission_alignment.py` |
| Explore 只读命令边界 | 3.1 | `tests/test_agents.py` |
| plan-only 拦截全部 `Bash` | 3.1 | `tests/test_plan_only.py` |
| 后台白名单改认 `Bash` | 3.1 | `tests/test_agents.py` |
| 自定义定义不映射旧名字 | 3.2 | `tests/test_agents.py` |
| Hook 条件不映射旧名字 | 3.3 | `tests/test_hooks.py` |
| 旧调用重放映射到 `Bash` | 3.4 | `tests/test_repl.py` |
| 提示词、mock、网页集合改认 `Bash` | 3.5 | CLI `--mock --once`、`tests/test_web_commands.py` |
| 图路径和 loop 路径同类结果 | 3.7 | `tests/test_repl.py` 或对应双引擎用例 |
| CLI、TUI、网页同类结果 | 3.7 | `tests/test_tui.py`、`tests/test_web_commands.py`、CLI |
| README、design、Hook 说明 | 3.8 | 文档检查 |
| 旧能力回归 | 3.9 | 全量 pytest |
