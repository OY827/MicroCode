# 12-tasks-worktree-system.md

对应规格：`docs/specs/12-spec-worktree-system/12-spec-worktree-system.md`

实现时采用以下已记录假设：

- 清理或保留说明使用规格写明的固定措辞：`Worktree cleaned up.` 和 `Worktree kept at <path> on branch <branch>. Review before merge.`。
- 启动失败、slug 非法、非 Git 仓库和 `team_name` 的具体措辞由实现选择，只要用户能看出原因和下一步。`team_name` 继续失败。
- `[WORKTREE CONTEXT]` 使用该标签名。内部句子由实现选择，但必须包含：当前在独立 Git Worktree 中、Worktree 路径、主仓库路径、父对话路径需要翻译、编辑前重新读取文件。
- 管理器自动提交说明固定为 `microcode: <agent_type> <name>`。这次提交不经过模型的 `git` 工具审批，且排除 `.env`。
- 过期清理阈值固定为 24 小时，按目录修改时间计算。CLI、TUI 启动时和网页服务启动时各扫一次。TUI 走现有 CLI 启动路径。
- 依赖目录链接名单固定为 `.venv`、`venv`、`node_modules`、`vendor`。Windows 先 symlink，再 directory junction，失败只警告。
- 子图路径继续把主仓库路径传给 `cwd`，用于 Hook、任务通知和控制面。工具工作目录另传 Worktree 路径。缺省时工具 cwd 等于 `cwd`，这样未隔离调用保持原行为。
- mock CLI 证明增加提示前缀 `discover-agent-worktree `。发现 `Agent` 后带上 `isolation: worktree`。子 Agent 提示若是现有 `/write <path>::<content>`，就在当前工具 cwd 写文件。
- 测试不联网、不调用真实模型。Worktree 证明使用临时 Git 仓库，并配置本地 `user.name` / `user.email`。
- 网页保持三栏布局。主会话、网页文件树和主 Agent 工具继续使用启动时的工作区根。
- 权限、取消、超时、plan-only、MCP 审批、Skill `fork`、Hook 和规格 07 压缩保持现有语义。未要求隔离的 `Agent` 调用保持规格 11 的主工作区行为。
- 规格 11 里拒绝 `isolation: worktree` 的测试和说明，实现时改到本规格。

父任务按依赖排列：先做管理器、slug、创建恢复和变更检测，再做创建后设置与控制面分离，然后做 `Agent` 集成与收尾，最后做过期清理、文档和三端接入。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；子 Agent 通过 `Agent` 启动；工作区状态在 `.microcode/` | 尚未写 Worktree。任务 4.6 补上，实现以规格 12 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；已依赖 PyYAML；不新增依赖 | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏；`/undo` 只恢复文件；子 Agent 不能再开 `Agent` | 尚未写 Worktree 与 `/undo` 边界。任务 4.6 补上，实现以规格 12 为准 |
| `.gitignore` | yes | `.microcode/*` 已忽略，只放行 permissions、hooks、agents | `.microcode/worktrees/` 已被忽略，无需额外放行 |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json`、`docs/design.md` 和 `.gitignore` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/worktree/` | 新建：模型、slug、管理器、创建后设置、变更检测、清理和上下文通知。 |
| `microcode/agents/executor.py` | 按 isolation 创建 Worktree，拆开工具 cwd 和控制面 cwd，收尾提交和清理。 |
| `microcode/tools/agent_tool.py` | 继续接收 `isolation`，`team_name` 仍失败。 |
| `microcode/tools/registry.py` | 工具继续使用 `ToolContext.cwd`。 |
| `microcode/agent/graph.py` | 子图的控制面 `cwd` 保持主仓库，工具 cwd 可另传。 |
| `microcode/agent/loop.py` | 主循环工具 cwd 仍是工作区根。 |
| `microcode/hooks/invoke.py` | 子 Agent 工具继续走共用入口，Hook 从主仓库运行时读取。 |
| `microcode/hooks/runtime.py` | `get_runtime` 继续按主仓库路径取引擎。 |
| `microcode/session/permissions.py` | 子 Agent 权限文件仍从主仓库加载。 |
| `microcode/session/checkpoint.py` | 主会话 `/undo` 继续只恢复主工作区。 |
| `microcode/workspace/paths.py` | 路径守卫继续以当前工具 cwd 为根。 |
| `microcode/app/main.py` | CLI / TUI 启动时扫过期 Worktree。 |
| `microcode/server/app.py` | 网页服务启动时扫过期 Worktree。文件树仍绑定启动 cwd。 |
| `microcode/model/mock.py` | CLI 证明用 `discover-agent-worktree` 发出带 isolation 的 `Agent` 调用。 |
| `.gitignore` | 继续忽略 `.microcode/worktrees/`。 |
| `README.md` | 说明 Worktree 目录、isolation、保留或清理，以及合并不做内置工具。 |
| `docs/design.md` | 补上隔离副本和 `/undo` 边界。 |
| `tests/test_worktree.py` | 新建：管理器、设置、隔离、清理和过期扫描。 |
| `tests/test_agents.py` | 把拒绝 worktree 的断言改成真正隔离；未隔离调用保持原样。 |
| `tests/test_plan_only.py` | plan-only 下带 isolation 仍拦截 Fork / general。 |
| `tests/test_command_skills.py` | Skill `fork` 不创建 Worktree。 |
| `tests/test_hooks.py` | Hook `agent` 不创建 Worktree；子 Agent 写文件仍触发主仓库 Hook。 |
| `tests/test_checkpoint.py` | `/undo` 不把 Worktree 改动写回主仓库。 |
| `tests/test_tui.py` | TUI 带 isolation 的定义式调用与 CLI 同类。 |
| `tests/test_web_commands.py` | 网页带 isolation 的定义式调用与 CLI 同类。 |
| `tests/test_git.py` | 现有 git 工具动作保持不变。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 证明材料只用临时 Git 仓库、`--mock`、脚本模型和本地 pytest。
- 现有权限、取消、超时、plan-only、MCP 审批和规格 07 压缩测试应继续通过。
- 规格 11 中断言 `isolation: worktree` 失败的用例，实现时改成新行为。

## Tasks

### [x] 1.0 建立 Worktree 模块、slug、创建恢复和变更检测

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_worktree.py -q` 通过。合法 slug 能创建 Worktree，目录在 `.microcode/worktrees/` 下，分支名为 `worktree-<flatSlug>`。含 `..`、空段或非法字符的 slug 失败，仓库外不出现新目录。
- Test: 已存在且能读出 HEAD 的 Worktree 走快速恢复，测试中对 `git worktree add` 的调用次数不增加。
- Test: 干净 Worktree 的变更检测为无变更。改文件或新增 commit 后为有变更。模拟 git 失败时视为有变更。
- Test: 有变更时，未确认丢弃的删除被拒绝，目录仍在。当前目录不是 Git 仓库时创建失败，主工作区已有文件保持原样。
- CLI: 在临时 Git 仓库中用管理器 API 或对应测试创建 `agent-3f2b1c0a` 后，`git worktree list` 能看到 `.microcode/worktrees/agent-3f2b1c0a` 和分支 `worktree-agent-3f2b1c0a`。

#### 1.0 Tasks

- [x] 1.1 新建 `microcode/worktree/`，拆出模型、slug、管理器、创建后设置、变更检测、清理和通知。管理器 git 命令设置 `GIT_TERMINAL_PROMPT=0`、空 `GIT_ASKPASS`，并丢弃 stdin。并发创建用 `threading.Lock`。
- [x] 1.2 实现 slug 校验和 `flatten_slug`。拒绝空名、超长、空段、`.`、`..` 和非法字符。`/` 换成 `+`。Worktree 路径必须落在 `.microcode/worktrees/` 内。子 Agent 临时名是 `agent-` 加 8 位小写 hex。
- [x] 1.3 实现创建：校验后若目录已存在且能从 `.git` 指针读出 HEAD SHA，走快速恢复。否则执行 `git worktree add -B`。`base` 默认 `HEAD`。非 Git 仓库或创建失败时返回错误，主工作区文件不动。
- [x] 1.4 实现变更检测：`git status --porcelain` 和 `git rev-list --count <head>..HEAD`。任一成立即为有变更。命令失败时视为有变更。另提供未推送 commit 检查。
- [x] 1.5 实现删除：未显式丢弃且有变更时拒绝删除。删除时先 `git worktree remove --force`，短暂等待后再 `git branch -D`，失败则重试。
- [x] 1.6 确认 `.gitignore` 继续忽略 `.microcode/worktrees/`。编写并运行任务 1.0 的证明，包括 `git worktree list` 核对。

### [x] 2.0 实现创建后设置、显式 cwd 和控制面分离

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_worktree.py tests/test_hooks.py tests/test_checkpoint.py -q` 通过。新建后，主仓库已有的 `permissions.local.yaml` 出现在 Worktree 中。主仓库有 `.env` 且没有 `.worktreeinclude` 时，Worktree 中没有 `.env`。
- Test: `.worktreeinclude` 列出 `.env` 时，该文件被复制进 Worktree。主仓库存在 `.venv` 时，Worktree 中对应目录是链接，或在链接失败时留下警告且创建仍然成功。
- Test: 把工具 cwd 设为 Worktree 后写入 `server.py`，只有 Worktree 里的文件变化，主仓库同名文件保持原样。使用指向主仓库的绝对路径时，写入失败。进程 cwd 仍是启动目录。
- Test: 上述写入仍触发主仓库 Hook。主会话随后执行与 `/undo` 相同的恢复路径，主仓库文件不被这次 Worktree 写入改掉。
- Test: 权限规则、Agent 定义加载和任务通知查找仍使用主仓库路径，不改去读 Worktree 里的 `.microcode/`。

#### 2.0 Tasks

- [x] 2.1 仅新建时做创建后设置，快速恢复跳过。复制已存在的 `permissions.local.yaml`、`hooks.local.yaml`、`mcp.json`。不默认复制 `.env`。失败只记警告。
- [x] 2.2 设置 Worktree 的 `core.hooksPath`：优先主仓库 `.husky/` 或已有 `core.hooksPath`，否则回退 `.git/hooks`。
- [x] 2.3 按默认名单链接依赖目录。Windows 先 symlink，再 directory junction。失败只警告，不整目录复制。
- [x] 2.4 若存在 `.worktreeinclude`，复制匹配到的已忽略文件。`.env` 只有写进这份名单才会复制。
- [x] 2.5 不 `chdir`。子 Agent 工具 cwd 设为 Worktree 路径。图路径另传工具 cwd；控制面 `cwd` 仍是主仓库，用于 Hook、任务通知和 `get_runtime`。
- [x] 2.6 `PermissionStore`、`get_loader`、`get_task_manager` 继续用主仓库路径。Worktree 子 Agent 不挂主会话 `WriteCheckpoint`。主会话、网页文件树和主 Agent 工具仍用启动工作区。
- [x] 2.7 编写并运行任务 2.0 的证明。

### [x] 3.0 把 Worktree 接到 `Agent`，完成通知、自动提交和自动清理

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_worktree.py tests/test_agents.py tests/test_plan_only.py tests/test_command_skills.py tests/test_hooks.py -q` 通过。调用 `isolation: worktree` 后，子 Agent 的写文件发生在对应 Worktree，主仓库同名文件不变。
- Test: 定义里写了 `isolation: worktree`、调用未传 `isolation` 时，同样进入 Worktree。未传 isolation 且定义也未要求时，不创建 `.microcode/worktrees/`。Fork 默认不创建 Worktree；Fork 带 `isolation: worktree` 时创建。
- Test: 传入 `team_name` 时失败。子任务文本含 `[WORKTREE CONTEXT]`，并带上 Worktree 路径和主仓库路径。
- Test: 子 Agent 改了文件后，结果含 `Worktree kept at` 以及实际路径和分支。没有改动时 Worktree 被删除，结果含 `Worktree cleaned up.`。管理器提交不包含 `.env`。
- Test: plan-only 下带 `isolation: worktree` 仍不能启动 Fork 或 `general`。Skill `fork` 和 Hook `agent` 不创建 `.microcode/worktrees/`。
- Test: 两个并行的 Worktree 子 Agent 改同名文件互不影响，主仓库同名文件保持原样。

#### 3.0 Tasks

- [x] 3.1 启用条件：调用 `isolation` 为 `worktree`，或调用未要求隔离但定义为 `worktree`。空值不能关掉定义里的 `worktree`。`team_name` 继续失败。改写 `tests/test_agents.py` 中拒绝 worktree 的断言。
- [x] 3.2 先按现有 plan-only 规则拦截，再创建 Worktree。Fork 默认不隔离。内置类型不改默认 isolation。Skill `fork` 和 Hook `agent` 不创建 Worktree。
- [x] 3.3 创建临时名 Worktree，把 `[WORKTREE CONTEXT]` 加到子任务前面。定义式和 Fork 都加。然后按原来的 Fork 或定义式执行。
- [x] 3.4 前台继续等待；后台和 Fork 立即返回任务 id。120 秒转后台时保留已创建的 Worktree。取消前台子 Agent 后走自动清理。
- [x] 3.5 子 Agent 结束后，管理器提交未提交修改，说明为 `microcode: <agent_type> <name>`，排除 `.env`。已自行 commit 的不再重复提交。只有被忽略文件变化时按无有效变更处理。
- [x] 3.6 无变更则删除目录和分支，结果追加 `Worktree cleaned up.`。有变更则保留，结果追加 `Worktree kept at <path> on branch <branch>. Review before merge.`。不提供 merge 工具。
- [x] 3.7 后台白名单不因 Worktree 放宽。子 Agent 工具继续走 `invoke_tool`。非 Git 仓库时 isolation 启动失败。
- [x] 3.8 编写并运行任务 3.0 的证明，包括两个并行 Worktree 子 Agent。

### [x] 4.0 做过期清理、文档和三端接入

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_worktree.py tests/test_agents.py tests/test_web_commands.py tests/test_tui.py -q` 通过。超过 24 小时、无变更、名称匹配 `^agent-[0-9a-f]{8}$` 的树在启动扫描后被删除。未满 24 小时、有未提交修改、有新 commit，或有未推送 commit 的树被保留。名称不匹配临时模式的目录不被删除。
- Test: 图路径和 loop 路径对同一条 `isolation: worktree` 的 `Agent` 调用，主仓库文件都不被改，返回摘要都带清理或保留说明。
- Test: 规格 11 的定义加载、Fork、后台任务、plan-only 和 Hook 子 Agent 测试，在未要求 Worktree 时继续通过。
- CLI: 临时 Git 仓库中，`.\.venv\Scripts\microcode.exe --cwd <tmp> --mock --once --yes "discover-agent-worktree general /write server.py::changed"` 先发现 `Agent`，再以 `isolation=worktree` 调用 `general`。主仓库 `server.py` 保持原样。
- Diff: `README.md` 说明 Worktree 目录、`isolation: worktree`、保留或清理，以及合并不做内置工具。`docs/design.md` 写明 Worktree 子 Agent 改的是隔离副本，主会话 `/undo` 不恢复 Worktree 内文件。

#### 4.0 Tasks

- [x] 4.1 实现过期清理：只处理临时名；跳过仍在运行的树；未满 24 小时跳过；有变更或未推送 commit 则保留；其余删除目录和分支。
- [x] 4.2 CLI / TUI 在 `microcode/app/main.py` 启动时扫一次。网页在 `microcode/server/app.py` 的 lifespan 启动时扫一次。不做常驻循环。
- [x] 4.3 图路径和 loop 路径都接入 Worktree 隔离。子 Agent 内部继续固定走图路径。TUI、网页对带 isolation 的定义式调用给出与 CLI 同类摘要。
- [x] 4.4 mock 增加 `discover-agent-worktree ` 前缀，发现 `Agent` 后带上 `isolation: worktree`。
- [x] 4.5 未要求隔离的规格 11 测试继续通过。现有 `git` 工具动作列表不增加 `worktree`。
- [x] 4.6 更新 `README.md` 和 `docs/design.md`。
- [x] 4.7 运行任务 4.0 的证明、CLI 证明和全量 pytest。确认权限、取消、MCP 审批和压缩回归仍通过。

## 需求到测试对照

| 规格要求 | 任务 | 计划证明 |
| --- | --- | --- |
| 新建 `microcode/worktree/` 并拆出约定模块 | 1.1 | `tests/test_worktree.py` |
| slug 规则、flatten、路径落在 worktrees 内 | 1.2 | `tests/test_worktree.py` |
| 临时名 `agent-` 加 8 位 hex | 1.2、3.3 | `tests/test_worktree.py` |
| 创建、快速恢复、`-B`、git 环境变量、非仓库失败 | 1.3 | `tests/test_worktree.py`、`git worktree list` |
| 线程锁保护并发创建 | 1.1、3.8 | `tests/test_worktree.py` |
| 变更检测和 git 失败视为有变更 | 1.4 | `tests/test_worktree.py` |
| 删除前变更保护 | 1.5 | `tests/test_worktree.py` |
| gitignore 继续忽略 worktrees | 1.6 | `.gitignore` 检查 |
| 创建后四步、best-effort、快速恢复跳过 | 2.1、2.2、2.3、2.4 | `tests/test_worktree.py` |
| 不默认复制 `.env`，`.worktreeinclude` 可复制 | 2.1、2.4 | `tests/test_worktree.py` |
| 不 chdir，工具 cwd 为 Worktree，路径不能逃出 | 2.5 | `tests/test_worktree.py` |
| 控制面、Hook、定义、任务表留在主仓库 | 2.5、2.6 | `tests/test_worktree.py`、`tests/test_hooks.py` |
| 不挂主会话 checkpoint，`/undo` 不改主仓库 | 2.6 | `tests/test_checkpoint.py` |
| 主会话和网页文件树仍用启动工作区 | 2.6、4.3 | `tests/test_web_commands.py` |
| 调用或定义 isolation 启用，空值不能关掉定义 | 3.1 | `tests/test_agents.py`、`tests/test_worktree.py` |
| `team_name` 仍失败 | 3.1 | `tests/test_agents.py` |
| 未要求隔离时不创建 Worktree | 3.1、4.5 | `tests/test_agents.py` |
| Fork 默认不隔离，显式 isolation 才隔离 | 3.2 | `tests/test_worktree.py` |
| 内置类型不改默认 isolation | 3.2 | `tests/test_agents.py` |
| plan-only 先拦截，只读 Explore / Plan 可建树 | 3.2 | `tests/test_plan_only.py` |
| Skill `fork` 和 Hook `agent` 不自动建树 | 3.2 | `tests/test_command_skills.py`、`tests/test_hooks.py` |
| `[WORKTREE CONTEXT]` 五项信息 | 3.3 | `tests/test_worktree.py` |
| 前台等待、后台保持、120 秒不销毁、取消后清理 | 3.4 | `tests/test_worktree.py`、`tests/test_agents.py` |
| 管理器提交、排除 `.env`、不重复提交 | 3.5 | `tests/test_worktree.py` |
| 自动清理和固定返回措辞 | 3.6 | `tests/test_worktree.py` |
| 不提供 merge，后台白名单不放宽，走 `invoke_tool` | 3.6、3.7 | `tests/test_worktree.py`、`tests/test_agents.py` |
| 非 Git 仓库启动失败 | 3.7 | `tests/test_worktree.py` |
| 并行两棵树互不影响 | 3.8 | `tests/test_worktree.py` |
| 启动时过期清理和五层过滤 | 4.1、4.2 | `tests/test_worktree.py` |
| 三端和双引擎同类结果 | 4.3、4.4 | `tests/test_tui.py`、`tests/test_web_commands.py`、CLI `--mock --once` |
| 未隔离的规格 11 行为保持 | 4.5 | `tests/test_agents.py` |
| README 和 design 说明 | 4.6 | 文档检查 |
| 旧能力回归 | 4.7 | 全量 pytest |
