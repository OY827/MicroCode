# Worktree 系统设计

对照文档：

- [理论学习：Git Worktree 并行隔离](https://my.feishu.cn/wiki/Buf6wsUp8i7gQnkMYiIca37engf)
- [Python源码解析：Git 工作树隔离](https://my.feishu.cn/wiki/PJiMwvocjidMT3kyOtocheSGnDe)

本文只做设计，不改代码。目标是给 MicroCode 补上文件系统隔离，并接到规格 11 已落地的 SubAgent。第 16 节的八项选择已按推荐确认，后续规格以这些选择为准。

## 1. 要解决什么

规格 11 已经把子 Agent 的对话、权限和压缩状态隔开。文件仍落在同一个工作区。前台 Explore / Plan / General 会等子 Agent 结束后才继续，同一时刻通常只有一方在改文件。后台子 Agent 和 Fork 会与主 Agent 并行，两边同时改 `server.py` 时会互相覆盖。

Git 分支解决的是时间维度上的版本记录。切换分支会改掉唯一工作目录里的文件，主 Agent 和子 Agent 不能同时站在不同分支上。Git Worktree 让同一仓库同时拥有多个工作目录：共享 `.git`，隔离工作区文件。

本设计把 Worktree 做成 MicroCode 的隔离层。子 Agent 在需要时进入独立目录工作；主工作区的文件、网页三栏和主会话 cwd 保持不动。

## 2. 现状与接入约束

| 能力 | 现状 | 对 Worktree 的含义 |
| --- | --- | --- |
| 子 Agent | `Agent` 已支持定义式、Fork、后台任务 | `isolation: worktree` 目前直接失败。定义里的 `isolation` 能解析，执行时没有使用 |
| 工具 cwd | 每个工具读 `ToolContext.cwd`，路径不得逃出该根 | 已经符合文档的显式 cwd。不必 `chdir` 进程目录 |
| 路径守卫 | `resolve_tool_path` 以 `context.cwd` 为工作区根 | 子 Agent 的工具 cwd 换成 Worktree 路径后，现有守卫继续生效 |
| 权限 / Hook / Agent 定义 / 任务表 | 都从当前 cwd 下的 `.microcode/` 读取；子图路径也把同一个 `cwd` 交给 Hook 和任务通知 | Worktree 是检出副本。控制面配置应继续读主仓库，工具操作才进入 Worktree |
| 会话、tape、checkpoint | 记在主工作区；checkpoint 用相对路径作键 | 子 Agent 在 Worktree 里的写入不能混进主会话 `/undo`，否则会按相对路径改到主仓库同名文件 |
| Git 工具 | 只支持 `status` / `diff` / `log` / `add` / `commit` | 创建、删除 Worktree 由管理器调用 git，不扩展现有 `git` 工具动作 |
| 配置目录 | 项目用 `.microcode/`，用户级用 `MICROCODE_HOME` | 不引入 `.mewcode/` |
| 网页 | 三栏绑定启动时的工作区 | 主界面继续看主仓库。保留下来的 Worktree 由主 Agent 按返回路径去 review |
| 团队路径 | 规格 11 明确不做 | 不做 `team_name` / `SendMessage`。slug 仍允许 `/`，只为目录名规则与文档一致 |
| 文件缓存 | 规格 11 不新建按 Agent 划分的文件缓存 | 不把 fileCache 绑到 WorktreeManager |

规格 11 把 Worktree 留到后续。本设计接上那条非目标，团队路径继续不做。

## 3. 设计原则

1. **共享仓库，隔离文件。** Worktree 只隔离工作区文件，不复制一份独立 Git 历史。
2. **显式 cwd，不改进程目录。** 主进程 cwd 保持启动目录。子 Agent 的工具调用使用自己的 `ToolContext.cwd`。
3. **控制面留在主仓库。** 权限、Hook、Agent 定义、MCP、会话存储继续以主仓库为根。Worktree 只承接读写文件和跑命令。
4. **有变更就保留，无变更就删除。** 子 Agent 用完后自动判断。删除前发现未提交修改或新 commit 时保留，不静默丢弃。
5. **合并不做内置工具。** 主 Agent 或用户自己决定 `merge` / `cherry-pick`。冲突和处理策略留给现有审批和命令防护。
6. **失败时宁可保留。** Git 检查失败视为有变更。过期清理遇到未推送 commit 也保留。

## 4. 文档要求与本仓库取舍

文档里的生命周期是：校验 slug、创建、创建后设置、进入、退出、自动清理、过期清理，再接到 SubAgent。

本仓库按文档做这些事：

- slug 校验、`worktree-` 分支前缀、`.microcode/worktrees/` 目录
- `git worktree add -B`
- 快速恢复：读 `.git` 指针和 HEAD，不先跑 git 子进程
- 创建后四步：本地配置、git hooks 路径、依赖目录链接、`.worktreeinclude`
- 显式 cwd
- 退出时的变更保护
- 子 Agent 结束后的自动清理
- 过期临时 Worktree 清理
- `[WORKTREE CONTEXT]` 通知
- 有变更时把路径和分支写回主 Agent 的结果

本仓库不照搬这些点：

- 目录名用 `.microcode/`，不用 `.mewcode/`
- 不把 `currentSession` 做成进程全局。主 Agent 和多个后台子 Agent 会并行，全局 session 会让工具 cwd 互相覆盖
- 不 `chdir`，退出时也不靠 `chdir` 兜底
- 不引入 fileCache
- 不默认复制 `.env`。本仓库规定内置写文件工具不能写 `.env`，密钥也不该被自动铺进每个 Worktree
- 第一期不做主会话 `/worktree enter`。主 Agent 继续留在原工作区

## 5. 模块划分

新增 `microcode/worktree/`：

| 文件 | 职责 |
| --- | --- |
| `models.py` | `Worktree`、`WorktreeChanges` |
| `slug.py` | `validate_slug`、`flatten_slug` |
| `manager.py` | 创建、快速恢复、删除、列举 |
| `setup.py` | 创建后四步初始化 |
| `changes.py` | 未提交修改、新 commit、未推送 commit；失败视为有变更 |
| `cleanup.py` | 子 Agent 结束后的自动清理，以及启动时的过期清理 |
| `notice.py` | 生成 `[WORKTREE CONTEXT]` |
| `__init__.py` | 导出管理器入口 |

`microcode/agents/executor.py` 在启动和收尾时调用该模块。`Agent` 工具继续接收 `isolation`，定义里的 `isolation: worktree` 也要真正生效。

不新增 merge 工具，不把 `git worktree` 加进现有 `git` 工具的 action 列表。

## 6. 核心对象

```text
Worktree:
    name: str
    path: str
    branch: str
    based_on: str
    head_commit: str
    created: datetime
    owner: "agent" | "manual"
```

文档里的 `WorktreeSession` 用于主会话进入 / 退出，并持久化到 `worktree_session.json` 供 `--resume`。第一期主会话不进入 Worktree，因此不写这份全局 session 文件。每个子 Agent 自己记住：

- 主仓库路径
- Worktree 路径
- 分支名
- 创建时的 HEAD

这样多个后台子 Agent 可以同时各用一棵树。

## 7. 创建与命名

### 7.1 slug

- 不能为空，总长不超过 64
- 可用 `/` 分段
- 每段只允许字母、数字、`.`、`_`、`-`
- 禁止空段、`.`、`..`

`flatten_slug` 把 `/` 换成 `+`。目录名用展平后的 slug。分支名是 `worktree-<flatSlug>`。

子 Agent 使用的临时名：`agent-` 加 8 位 hex，例如 `agent-3f2b1c0a`。这与代码篇的 `generate_worktree_name()` 一致。理论篇清理模式写成 `agent-a` 加 7 位 hex，和生成函数不一致；实现以生成函数为准，清理模式匹配 `^agent-[0-9a-f]{8}$`。

### 7.2 路径

Worktree 放在主仓库的 `.microcode/worktrees/<flatSlug>/`。`.gitignore` 已忽略 `.microcode/*`，这些目录不会入库。

### 7.3 创建步骤

1. 校验 slug
2. 同名已在内存中则失败
3. 若目录已存在且能读出 HEAD SHA，走快速恢复
4. 否则在主仓库执行 `git worktree add -B <branch> <path> <base>`。`base` 默认 `HEAD`
5. 设置 `GIT_TERMINAL_PROMPT=0`、`GIT_ASKPASS=`，stdin 丢弃，避免 git 等待输入
6. 仅新建时做创建后设置
7. 记录 `Worktree`

仓库必须是 Git 仓库。当前目录不是仓库、或 `git worktree add` 失败时，`isolation: worktree` 的子 Agent 启动失败，主工作区文件不动。

并发创建用锁保护。MicroCode 子 Agent 跑在线程里，锁用 `threading.Lock`，不用文档里的 `asyncio.Lock`。

## 8. 创建后设置

`git worktree add` 只检出已跟踪文件。新建后按文档做四步，全部 best-effort：失败只记警告，不中断创建。

1. **本地配置。** 复制主仓库里已存在、且未入库的 MicroCode 本地文件。建议至少包括 `.microcode/permissions.local.yaml`、`.microcode/hooks.local.yaml`、`.microcode/mcp.json`。这些副本方便子 Agent 阅读工作区文件；权限、Hook、MCP 的实际加载仍走主仓库。不默认复制 `.env`。
2. **Git hooks 路径。** 主仓库若使用 `.husky/` 或自定义 `core.hooksPath`，把同一路径写到该 Worktree 的 git config。都没有时回退 `.git/hooks`。
3. **依赖目录链接。** 读取配置中的目录列表，默认候选为 `.venv`、`venv`、`node_modules`、`vendor`。源存在且目标不存在时创建链接。Windows 先尝试目录 symlink；权限不足时再试 directory junction。两种都失败时记录警告，不改成整目录复制。
4. **`.worktreeinclude`。** 若主仓库根有该文件，按 gitignore 语法，把匹配到的已忽略文件复制进 Worktree。`.env` 只有写进这份名单才会复制。

依赖目录列表第一期用上述默认值，不新增一份总 `config.yaml`。若以后要改名单，再单独加配置项。

## 9. 进入方式：显式 cwd

文档强调不 `chdir`。MicroCode 已经按调用传入 cwd：

- 读写下路径走 `resolve_tool_path(context, ...)`
- `run_command` 默认在 `context.cwd` 执行
- `git` 工具在 `context.cwd` 执行

子 Agent 启动 Worktree 后，要把「工具工作目录」和「控制面根目录」分开：

- 工具工作目录：子 `ToolContext.cwd` 设为 Worktree 路径。读写文件、`run_command`、`git` 都在这棵树里执行。
- 控制面根目录：主仓库路径。子图路径不能把现有的单一 `cwd` 直接改成 Worktree，因为 `run_graph_turn` 用这个参数加载 Hook、注入 `<task-notification>`，Hook 的 `command` 动作也在 `runtime.cwd` 里执行。
- 主会话、网页文件树、主 Agent 工具仍用原来的工作区根。

控制面继续用主仓库路径：

- `PermissionStore` 读主仓库 `.microcode/permissions.yaml`。当前 `_isolated_permissions` 用 `context.cwd` 构造，Worktree 子 Agent 必须改成主仓库路径。
- Hook 运行时继续 `get_runtime(主仓库)`。子回合推入的仍是主仓库引擎。
- `get_loader` 继续从主仓库加载 Agent 定义。
- `get_task_manager` 和 `inject_pending_notifications` 继续用主仓库路径。
- 会话、tape 仍写在主仓库。子图当前不传 `thread_id`，因此不会在 Worktree 里新建 `graph.sqlite`。
- 子 Agent 不挂主会话的 `WriteCheckpoint`。主会话 `/undo` 按相对路径恢复主仓库文件；如果把 Worktree 里的 `server.py` 记进同一份 checkpoint，撤销会改到主仓库同名文件。

这样子 Agent 改的是 Worktree 里的 `server.py`，审批规则和 Hook 仍是项目正在用的那一份。

子 Agent 若使用父对话里的绝对路径，可能写回主仓库。启动时注入的通知必须明确要求：把父路径翻译成 Worktree 内路径，编辑前重新读取。路径守卫也会拒绝逃出当前 Worktree 根的路径，形成第二道限制。

## 10. 与 SubAgent 集成

### 10.1 何时启用

满足任一条件就启用：

- 调用参数 `isolation` 为 `worktree`
- 调用未传 `isolation`，但定义里的 `isolation` 为 `worktree`

调用显式传入空值不能关掉定义里的 `worktree`。定义和调用都没有要求时，继续在主工作区执行。

`team_name` 仍然拒绝。

### 10.2 分发顺序

规格 11 的顺序是 Fork，然后定义式同步 / 异步。本设计改为：

1. 若需要 Worktree，先创建并把子 Agent 的工具 cwd 设为 Worktree 路径
2. 再按原来的 Fork 或定义式执行

Fork 也可以带 `isolation: worktree`。Fork 默认仍在主工作区，避免一次改变现有 Fork 行为。

### 10.3 启动流程

1. 生成临时名并创建 Worktree，基线为当前主仓库 `HEAD`
2. 把 `[WORKTREE CONTEXT]` 加到子任务文本前面
3. 用 Worktree 路径构造子上下文并运行
4. 子 Agent 结束后，若有未提交修改，由管理器在该 Worktree 内提交。提交说明包含子 Agent 类型和任务名
5. 自动清理：无未提交修改且无新 commit 则删除目录和分支；否则保留
6. 把子 Agent 摘要返回给主 Agent。若保留，追加路径和分支，便于 review

通知至少包含：

- 当前在独立 Git Worktree 中
- Worktree 路径
- 主仓库路径
- 父对话中的路径需要翻译
- 编辑前重新读取文件

定义式子 Agent 从空白对话开始，通知仍然要加，因为它仍可能收到主 Agent 传来的主仓库路径。Fork 继承父对话，更需要这段通知。

### 10.4 前台、后台和 120 秒转后台

前台 Worktree 子 Agent 仍由主循环等待。后台和 Fork 立即返回任务 id，Worktree 在子线程里保持到任务结束。前台超过 120 秒转后台时，不销毁已经创建的 Worktree。

取消当前回时，停止该前台子 Agent，然后走同一套自动清理。有变更则保留。

### 10.5 哪些类型默认隔离

内置 `explore` / `plan` / `general` / `verification` 第一期不改默认 `isolation`。需要隔离时由调用方传 `isolation: worktree`，或由项目定义写上该字段。

plan-only 下继续只放行只读 Explore / Plan。即使传入 `isolation: worktree`，Fork、`general`、Verification 仍拦截。只读 Explore / Plan 若被要求 Worktree，可以创建；它们本来就不能写文件。

Skill `fork` 和 Hook `agent` 第一期不自动建 Worktree。它们仍走现有底座和原来的步数上限。

### 10.6 自动提交

文档要求子 Agent 完成后在 Worktree 中提交。本仓库建议由管理器提交，不让模型自己决定是否 `git add -A`。Worktree 里只有该子 Agent 的改动，`git add -A` 不会混进主仓库未打算提交的文件。

提交前仍检查：不提交 `.env`。若工作区只有被忽略文件的变化，按无有效变更处理。

子 Agent 自己已经 commit 过的，管理器不再重复提交。

### 10.7 返回给主 Agent 的信息

无变更并已删除：

```text
<summary>
Worktree cleaned up.
```

有变更并保留：

```text
<summary>
Worktree kept at <path> on branch <branch>. Review before merge.
```

主 Agent 如需合并，使用现有 `run_command`，并走现有审批。不提供内置 merge。

## 11. 退出、清理和变更保护

### 11.1 变更检测

`has_worktree_changes` 检查两件事：

- `git status --porcelain` 是否有未提交修改
- `git rev-list --count <headCommit>..HEAD` 是否有新 commit

任一成立即为有变更。命令失败时返回有变更。

### 11.2 自动清理

仅针对子 Agent 创建的临时 Worktree。用户以后若手动创建，不走这套自动删除。

### 11.3 过期清理

进程启动时扫一次 `.microcode/worktrees/`。网页长驻进程可在服务启动时扫一次。第一期不做常驻循环。

过滤顺序：

1. 名称匹配临时模式 `^agent-[0-9a-f]{8}$`
2. 跳过仍在运行的子 Agent 所占用的树
3. 修改时间未超过阈值则跳过。建议默认 24 小时
4. 有未提交修改或新 commit 则保留
5. 有未推送到远端的 commit 则保留
6. 其余删除目录，并删除对应 `worktree-*` 分支

删除 `git worktree remove --force` 之后，短暂等待再 `git branch -D`，避免 lockfile 未释放。失败则重试，仍失败就留下并记警告。

## 12. 与现有子系统的边界

- **权限：** 子 Agent 继续用独立的已批准记录。规则文件仍来自主仓库。Worktree 内写文件、跑命令仍走当前界面审批。
- **Hook：** 子 Agent 工具继续走 `invoke_tool`。`pre_tool_use` 仍可拒绝。Hook 配置从主仓库加载。
- **plan-only：** 先按现有规则拦截，再考虑是否创建 Worktree。
- **checkpoint / undo：** Worktree 子 Agent 不写入主会话 checkpoint。主会话 `/undo` 继续只恢复主工作区。Worktree 内变更靠保留的分支 review。
- **任务管理器：** 后台任务表按主仓库 cwd 索引。Worktree 路径不能成为新的任务管理器键。
- **后台工具白名单：** 不因 Worktree 放宽。后台子 Agent 仍不能调用 `Agent` 或 `Task*`。
- **网页：** 不改三栏，不把文件树切到某个 Worktree。

## 13. 安全

- slug 校验，防止路径遍历
- Worktree 路径必须落在 `.microcode/worktrees/` 内
- 子 Agent 工具不能读写 Worktree 根以外的路径
- 不默认复制 `.env`
- 删除前检查变更；检查失败则保留
- 过期清理不删除未推送 commit
- `team_name` 继续拒绝
- 证明使用临时 Git 仓库，不读取真实密钥

## 14. 非目标

第一期不做这些事：

- 不做 Agent Team、`team_name`、`SendMessage`
- 不做主会话进入 / 退出 Worktree，也不做 `--resume` 恢复 Worktree session
- 不做内置 merge / cherry-pick 工具
- 不把网页文件树切到 Worktree
- 不引入 `.mewcode/`
- 不新建按 Agent 划分的文件缓存
- 不让 Skill `fork` 和 Hook `agent` 自动隔离
- 不改内置 Explore / Plan / General 的默认 isolation

## 15. 建议落地顺序

1. slug、创建、快速恢复、删除、变更检测
2. 创建后设置和显式 cwd
3. `Agent` 的 isolation 分发、上下文通知、自动提交和自动清理
4. 启动时过期清理
5. 测试：并行写隔离、无变更删除、有变更保留、slug 拒绝、plan-only 仍拦截、主仓库文件不被子 Agent 改到、`/undo` 不碰主仓库同名文件、子 Agent 仍执行主仓库 Hook

验收时至少覆盖：两个并行 Worktree 子 Agent 改同名文件互不影响；主仓库同名文件保持原样；无变更的树被删掉；有变更的树留下路径和分支；非法 slug 失败；传入 `team_name` 仍失败；主会话撤销不会把 Worktree 改动写回主仓库。

## 16. 已确认的选择

下面八项已按推荐确认：

1. **第一期范围。** 只做 SubAgent 隔离和管理器。主会话 `/worktree enter`、手动创建命令以后再做。
2. **Fork 是否默认进 Worktree。** 否。只有显式 `isolation: worktree` 才隔离。
3. **内置三类是否默认 isolation。** 否。保持现在的主工作区行为，由调用或项目定义打开。
4. **结束后是否自动 commit。** 是，由管理器提交，不提交 `.env`。
5. **是否复制 `.env`。** 否。需要时写入 `.worktreeinclude`。
6. **Skill `fork` 和 Hook `agent`。** 第一期不自动建 Worktree。
7. **过期清理时机。** 进程启动时扫一次，默认保留 24 小时内的临时树。
8. **依赖目录链接名单。** 内置 `.venv`、`venv`、`node_modules`、`vendor`，失败只警告。
