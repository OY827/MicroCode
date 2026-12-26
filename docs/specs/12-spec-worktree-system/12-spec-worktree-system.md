# 12-spec-worktree-system.md

## Introduction/Overview

规格 11 已经把子 Agent 的对话、权限和压缩状态隔开，文件仍落在同一个工作区。后台子 Agent 和 Fork 会与主 Agent 并行，两边同时改同一文件时会互相覆盖。对照文档用 Git Worktree 做空间隔离：共享仓库，隔离工作区文件。本功能按已确认的 `docs/worktree-system-design.md` 落地这套系统，并接到现有 `Agent` 工具。规格 11 里“传入 `isolation: worktree` 时明确失败、不做创建清理和保留分支”由本规格取代。团队路径、主会话进入 Worktree 和内置 merge 继续不做。目录使用 `.microcode/worktrees/`，不引入 `.mewcode/`。

## Goals

- 新增独立 `microcode/worktree/`，提供 slug 校验、创建、快速恢复、创建后设置、变更检测、自动清理和过期清理。
- 子 Agent 通过调用参数或定义里的 `isolation: worktree` 进入独立目录。工具 cwd 换成 Worktree 路径，权限、Hook、Agent 定义和任务表仍读主仓库。
- 子 Agent 结束后由管理器提交有效改动，不提交 `.env`。无未提交修改且无新 commit 则删除目录和分支；否则保留，并把路径和分支写回主 Agent。
- 进程启动时扫一次过期临时树。有变更或未推送 commit 时保留。
- CLI、TUI、网页，以及图路径和 loop 路径，对同一条带 Worktree 的 `Agent` 调用给出同类结果。主工作区文件、网页三栏和主会话 `/undo` 保持不动。

## User Stories

- **作为使用 MicroCode 改代码的人**，我想让后台子 Agent 在独立目录里改文件，这样它和主 Agent 不会互相覆盖。
- **作为 review 子 Agent 成果的人**，我想在有改动时拿到 Worktree 路径和分支，这样我可以自己决定是否合并。
- **作为维护项目约定的人**，我想在 Agent 定义里写 `isolation: worktree`，这样某类专家默认在隔离副本中工作。
- **作为使用 Plan 模式的人**，我想让 plan-only 继续只放行只读 Explore / Plan，即使它们带了 Worktree 也不能改仓库。
- **作为维护 MicroCode 的工程师**，我想保留审批、plan-only、Skill `fork`、Hook `agent`、压缩隔离和三端入口，这样这次只加文件系统隔离，不重做已验收子系统。

## Demoable Units of Work

### Unit 1: 模块、slug、创建、恢复和变更检测

**Purpose:** 把 Worktree 收进独立模块。能按安全名称创建或恢复一棵树，并能判断里面有没有值得保留的改动。

**Functional Requirements:**

- 系统应新增 `microcode/worktree/`，至少拆出模型、slug、管理器、创建后设置、变更检测、清理和上下文通知。`Agent` 执行器只通过该模块创建、进入和清理 Worktree。
- slug 不能为空，总长不超过 64。可用 `/` 分段。每段只允许字母、数字、`.`、`_`、`-`。禁止空段、`.`、`..`。`flatten_slug` 把 `/` 换成 `+`。目录名用展平后的 slug。分支名是 `worktree-<flatSlug>`。
- 子 Agent 使用的临时名是 `agent-` 加 8 位小写 hex。过期清理匹配 `^agent-[0-9a-f]{8}$`。
- Worktree 放在主仓库 `.microcode/worktrees/<flatSlug>/`。路径必须落在该目录内。
- 创建前校验 slug。同名已在管理器中则失败。若目录已存在且能从 `.git` 指针读出 HEAD SHA，走快速恢复，不先跑 `git worktree add`。否则在主仓库执行 `git worktree add -B <branch> <path> <base>`。`base` 默认 `HEAD`。
- 所有由管理器发起的 git 命令应设置 `GIT_TERMINAL_PROMPT=0`、空 `GIT_ASKPASS`，并丢弃 stdin。
- 当前目录不是 Git 仓库，或 `git worktree add` 失败时，该次创建失败，主工作区文件保持原样。
- 并发创建用线程锁保护。
- `has_worktree_changes` 检查未提交修改和新 commit。任一成立即为有变更。git 命令失败时视为有变更。
- 删除前若未显式丢弃变更，且存在未提交修改或新 commit，应拒绝删除。自动清理走同一套变更检查。
- `.gitignore` 应继续忽略 `.microcode/*`。`.microcode/worktrees/` 保持忽略，不入库。

**Proof Artifacts:**

- Test: 合法 slug 能创建 Worktree，目录在 `.microcode/worktrees/` 下，分支名为 `worktree-<flatSlug>`。含 `..`、空段或非法字符的 slug 失败，仓库外不出现新目录。
- Test: 已存在且能读出 HEAD 的 Worktree 走快速恢复，不再次执行 `git worktree add`。
- Test: 干净 Worktree 的变更检测为无变更。改文件或新增 commit 后为有变更。模拟 git 失败时视为有变更。
- Test: 有变更时，未确认丢弃的删除被拒绝，目录仍在。

### Unit 2: 创建后设置、显式 cwd 和控制面分离

**Purpose:** 新建的 Worktree 能拿到运行所需的本地文件和依赖链接。子 Agent 的工具进 Worktree，控制面仍留在主仓库。

**Functional Requirements:**

- 仅新建时做创建后设置。快速恢复跳过。四步全部 best-effort：失败只记警告，不中断创建。
- 本地配置至少复制主仓库已存在的 `.microcode/permissions.local.yaml`、`.microcode/hooks.local.yaml`、`.microcode/mcp.json`。不默认复制 `.env`。
- 主仓库若存在 `.husky/` 或自定义 `core.hooksPath`，把同一路径写到该 Worktree 的 git config。都没有时回退 `.git/hooks`。
- 依赖目录链接默认名单为 `.venv`、`venv`、`node_modules`、`vendor`。源存在且目标不存在时创建链接。Windows 先尝试目录 symlink，权限不足时再试 directory junction。两种都失败时记录警告，不整目录复制。
- 若主仓库根有 `.worktreeinclude`，按 gitignore 语法，把 `git ls-files --others --ignored --exclude-standard --directory` 列出且匹配到的已忽略文件复制进 Worktree。`.env` 只有写进这份名单才会复制。
- 不 `chdir` 进程目录。主进程 cwd 保持启动目录。
- Worktree 子 Agent 的工具工作目录是 Worktree 路径。`resolve_tool_path`、`run_command`、`git` 都在该路径下执行，且不能逃出该根。
- 控制面根目录仍是主仓库路径：`PermissionStore`、Hook 运行时、`get_loader`、`get_task_manager`、`inject_pending_notifications`、会话和 tape 都继续用主仓库。子图路径不得把现有单一 `cwd` 直接改成 Worktree。
- Worktree 子 Agent 不挂主会话的 `WriteCheckpoint`。主会话 `/undo` 继续只恢复主工作区。
- 主会话、网页文件树、主 Agent 工具仍用原来的工作区根。

**Proof Artifacts:**

- Test: 新建后，主仓库已有的 `permissions.local.yaml` 出现在 Worktree 中。主仓库有 `.env` 且没有 `.worktreeinclude` 时，Worktree 中没有 `.env`。
- Test: `.worktreeinclude` 列出 `.env` 时，该文件被复制进 Worktree。
- Test: 主仓库存在 `.venv` 时，Worktree 中对应目录是链接，或在链接失败时留下警告且创建仍然成功。
- Test: Worktree 子 Agent 写入 `server.py` 后，只有 Worktree 里的文件变化，主仓库同名文件保持原样。子 Agent 使用指向主仓库的绝对路径时，写入失败。
- Test: Worktree 子 Agent 写文件仍触发主仓库 Hook。主会话随后 `/undo`，主仓库文件不被这次 Worktree 写入改掉。

### Unit 3: 与 `Agent` 集成、通知、自动提交和自动清理

**Purpose:** `isolation: worktree` 真正创建隔离树。子 Agent 在树里工作，结束后提交、清理，并把保留结果交回主 Agent。

**Functional Requirements:**

- 调用参数 `isolation` 为 `worktree`，或调用未要求隔离但定义里的 `isolation` 为 `worktree` 时，启用 Worktree。调用显式传入空值不能关掉定义里的 `worktree`。定义和调用都没有要求时，继续在主工作区执行。
- 传入 `team_name` 时仍然明确失败，不走团队路径。
- 规格 11 中“传入 `isolation: worktree` 时应明确失败，不创建工作树”由本条取代。现有断言 Worktree 被拒绝的测试应改成新行为。
- 启用时先创建 Worktree，再按原来的 Fork 或定义式执行。Fork 只有显式 `isolation: worktree` 才隔离，默认仍在主工作区。
- 内置 `explore` / `plan` / `general` / `verification` 不改默认 `isolation`。需要隔离时由调用方传入，或由项目定义写上该字段。
- 启动时把 `[WORKTREE CONTEXT]` 加到子任务文本前面。通知至少包含：当前在独立 Git Worktree 中、Worktree 路径、主仓库路径、父对话中的路径需要翻译、编辑前重新读取文件。定义式和 Fork 都要加这段通知。
- 前台 Worktree 子 Agent 仍由主循环等待。后台和 Fork 立即返回任务 id，Worktree 保持到任务结束。前台超过 120 秒转后台时，不销毁已经创建的 Worktree。
- 取消当前回时，停止该前台子 Agent，然后走自动清理。有变更则保留。
- plan-only 下继续只放行只读 Explore / Plan。即使传入 `isolation: worktree`，Fork、`general`、Verification 仍拦截。只读 Explore / Plan 若被要求 Worktree，可以创建。
- Skill `fork` 和 Hook `agent` 不自动建 Worktree。它们仍走现有底座和原来的步数上限。
- 子 Agent 结束后，若有未提交修改，由管理器在该 Worktree 内提交。提交说明包含子 Agent 类型和任务名。提交前排除 `.env`。若只有被忽略文件的变化，按无有效变更处理。子 Agent 自己已经 commit 过的，管理器不再重复提交。这次提交由管理器发起，不经过模型的 `git` 工具审批。
- 自动清理只针对子 Agent 创建的临时 Worktree。无未提交修改且无新 commit 则删除目录和分支；否则保留。
- 返回给主 Agent 的结果在摘要后追加固定说明。无变更并已删除时追加 `Worktree cleaned up.`。有变更并保留时追加 `Worktree kept at <path> on branch <branch>. Review before merge.`。
- 不提供内置 merge。主 Agent 如需合并，使用现有 `run_command`，并走现有审批。
- 后台工具白名单不因 Worktree 放宽。后台子 Agent 仍不能调用 `Agent` 或 `Task*`。
- 子 Agent 内部工具继续走共用 `invoke_tool`。

**Proof Artifacts:**

- Test: 调用 `isolation: worktree` 后，子 Agent 的写文件发生在对应 Worktree，主仓库同名文件不变。
- Test: 定义里写了 `isolation: worktree`、调用未传 `isolation` 时，同样进入 Worktree。
- Test: 未传 isolation 且定义也未要求时，子 Agent 仍改主工作区，不创建 `.microcode/worktrees/`。
- Test: Fork 默认不创建 Worktree。Fork 带 `isolation: worktree` 时创建。
- Test: 传入 `team_name` 时失败。
- Test: 子任务文本含 `[WORKTREE CONTEXT]`，并带上 Worktree 路径和主仓库路径。
- Test: 子 Agent 改了文件后，结果含保留路径和分支；没有改动时 Worktree 被删除，结果含 `Worktree cleaned up.`。
- Test: plan-only 下带 `isolation: worktree` 仍不能启动 Fork 或 `general`。
- Test: Skill `fork` 和 Hook `agent` 不创建 `.microcode/worktrees/`。
- Test: 当前目录不是 Git 仓库时，`isolation: worktree` 的子 Agent 启动失败，主工作区文件不动。

### Unit 4: 过期清理、文档和三端接入

**Purpose:** 异常退出留下的临时树能在启动时被安全清掉。三端和双引擎行为一致。说明写进现有文档。

**Functional Requirements:**

- CLI、TUI 进程启动时，以及网页服务启动时，扫一次 `.microcode/worktrees/`。第一期不做常驻清理循环。
- 过期清理顺序为：
  1. 名称匹配 `^agent-[0-9a-f]{8}$`；
  2. 跳过仍在运行的子 Agent 所占用的树；
  3. 修改时间未超过 24 小时则跳过；
  4. 有未提交修改或新 commit 则保留；
  5. 有未推送到远端的 commit 则保留；
  6. 其余删除目录，并删除对应 `worktree-*` 分支。
- 删除 `git worktree remove --force` 之后，短暂等待再 `git branch -D`。失败则重试，仍失败就留下并记警告。
- CLI `--once`、TUI、网页对同一条带 `isolation: worktree` 的定义式 `Agent` 调用应给出同类摘要，并带上清理或保留说明。
- 图路径和 loop 路径都接入 Worktree 隔离。子 Agent 内部继续固定走图路径。
- 现有权限审批、取消、超时、MCP、plan-only、Skill `fork`、Hook、规格 07 压缩和规格 11 子 Agent 行为，不因 Worktree 而放宽或收紧。未要求隔离的 `Agent` 调用保持规格 11 的主工作区行为。
- `README.md` 应说明 Worktree 目录、`isolation: worktree`、结束后保留或清理，以及合并不做内置工具。`docs/design.md` 应补一句：Worktree 子 Agent 改的是隔离副本；主会话 `/undo` 不恢复 Worktree 内文件。

**Proof Artifacts:**

- Test: 超过 24 小时、无变更、名称匹配临时模式的树在启动扫描后被删除。未满 24 小时、有未提交修改、有新 commit，或有未推送 commit 的树被保留。
- Test: 名称不匹配临时模式的目录不被过期清理删除。
- Test: 图路径和 loop 路径对同一条 `isolation: worktree` 的 `Agent` 调用，主仓库文件都不被改，返回摘要都带清理或保留说明。
- Test: 规格 11 的定义加载、Fork、后台任务、plan-only 和 Hook 子 Agent 测试，在未要求 Worktree 时继续通过。
- CLI: 临时 Git 仓库中，`--mock --once` 在先发现 `Agent` 后，指定 `subagent_type=general` 且 `isolation=worktree`，主仓库目标文件保持原样。

## Non-Goals (Out of Scope)

1. **不做 Agent Team、`team_name`、`SendMessage`。**
2. **不做主会话进入 / 退出 Worktree，也不做 `--resume` 恢复 Worktree session。**
3. **不做手动 `/worktree create` 命令。**
4. **不做内置 merge / cherry-pick 工具。**
5. **不把网页文件树切到 Worktree，也不改三栏布局。**
6. **不引入 `.mewcode/`，也不做一份包办模型、权限、MCP 的总 `config.yaml`。**
7. **不新建按 Agent 划分的文件缓存。**
8. **不让 Skill `fork` 和 Hook `agent` 自动隔离。**
9. **不改内置 Explore / Plan / General 的默认 isolation。**
10. **不把 `git worktree` 加进现有 `git` 工具的 action 列表。**

## Design Considerations

- 清理或保留说明使用本规格写明的固定措辞。路径和分支填实际值。
- 启动失败、slug 非法、非 Git 仓库和 `team_name` 的具体措辞可以由实现选择，只要用户能看出原因和下一步。
- `[WORKTREE CONTEXT]` 的标签名保持文档写法。内部句子可以由实现选择，但必须包含本规格列出的五项信息。
- 用户可见的工具说明可以继续使用现有英文风格，只要信息完整。
- 创建后设置的警告写入现有日志或 stderr，不把 best-effort 失败升级成子 Agent 启动失败。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。loop 路径也要接到同一套 Worktree 隔离。
- 测试继续不联网、不调用真实模型。Worktree 证明使用临时 Git 仓库，并配置本地 `user.name` / `user.email`。
- 用户级目录继续用 `MICROCODE_HOME` 指到临时目录。
- 用户可见的 SDD 说明和本规格使用中文。代码标识符、命令和路径保持现有形式。
- 不新增第三方依赖。Git 操作使用现有子进程方式。
- 规格 11 中与“拒绝 worktree”相关的测试和说明，实现时一并改到本规格。

## Technical Considerations

- slug、创建、变更检测和清理不绑定某一种执行引擎。`Agent` 执行器在启动和收尾时调用管理器。
- 子 Agent 继续跑在线程里。管理器锁用 `threading.Lock`。
- 工具 cwd 与控制面根目录必须分开传递。只改 `ToolContext.cwd` 而不改 Hook、权限和任务表的根，会让子 Agent 读到 Worktree 里的另一套配置，或把任务通知写到错误的管理器。
- 主会话 checkpoint 用相对路径作键。Worktree 写入一旦记入同一份 checkpoint，`/undo` 会按相对路径改到主仓库同名文件。
- 管理器提交使用 `git add -A` 时仍排除 `.env`。Worktree 是隔离环境，这次提交不走模型逐文件 `git add`。
- 过期清理的 24 小时按目录修改时间计算。仍在运行的子 Agent 即使超时也不删。
- 网页文件树继续绑定启动时的工作区。保留下来的 Worktree 由主 Agent 按返回路径 review。

## Security Considerations

- slug 校验防止路径遍历。Worktree 路径必须落在 `.microcode/worktrees/` 内。
- 子 Agent 工具不能读写当前 Worktree 根以外的路径，包括主仓库绝对路径。
- 不默认复制 `.env`。管理器提交不包含 `.env`。
- 删除前检查变更；检查失败则保留。过期清理不删除未推送 commit。
- `bypassPermissions` 和 Fork 不能绕过 deny、`read` 模式、plan-only 和路径禁写。Worktree 不放宽这些上限。
- 传入 `team_name` 时继续拒绝。
- 证明使用临时 Git 仓库、`--mock` 和本地 pytest，不读取或写入真实密钥。

## Success Metrics

1. **管理器可用：** 合法 slug 能创建或恢复 Worktree；非法 slug 失败；变更检测在 git 失败时保留目录。
2. **隔离可演示：** 带 `isolation: worktree` 的子 Agent 改 Worktree 文件，主仓库同名文件不动；并行两棵树互不影响。
3. **控制面仍在主仓库：** 子 Agent 仍执行主仓库 Hook 和权限规则；`/undo` 不把 Worktree 改动写回主仓库。
4. **收尾可演示：** 无变更删除并返回 `Worktree cleaned up.`；有变更保留路径和分支。
5. **旧边界仍在：** 未要求隔离的 `Agent`、plan-only、Skill `fork`、Hook `agent`、审批和三端入口继续工作。`team_name` 仍失败。
6. **过期清理安全：** 只删除过期、无变更且无未推送 commit 的临时树。
7. **三端和双引擎一致：** CLI、TUI、网页，以及图路径和 loop 路径，对同一条带 Worktree 的 `Agent` 调用给出同类结果。

## Open Questions

1. 启动失败、slug 非法、非 Git 仓库和 `team_name` 的具体措辞可以由实现选择，只要信息完整。
2. `[WORKTREE CONTEXT]` 的内部句子可以由实现选择，但必须包含本规格列出的五项信息。
