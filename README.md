# MicroCode

技术栈：Python / LangGraph / LangChain（Anthropic、OpenAI）/ MCP（stdio）/ SQLite 会话 / 两级 Markdown 记忆

用 LangGraph 编排编码任务，以模型节点和工具节点循环驱动：同一轮内可串联读文件、检索、改写和跑命令。同一模型响应中的工具调用按模型返回顺序切分为有序批次：相邻的并发安全只读调用并行执行，其余调用各自串行，后面的读调用不会越过前面的写操作，批次与批内顺序严格不重排；`Bash`、`git`、MCP 与未声明工具默认串行。每次成功模型调用后事件流发出 `usage` 事件（本次与累计 token、调用次数、是否估算），所有路径的 `tool_result` 事件携带非负整数 `duration_ms`。连续 3 次请求未知工具或连续 3 次相同 `toolName + input` 失败调用后，当前结果写回即提前结束回合，不调用模型也不执行后续批次，tape 与 `stop` 事件记录 `loop_detected`，状态映射为 `Failed`。子 Agent 通过延迟加载的 `Agent` 工具启动。先用 `ToolSearch` 发现它。指定 `subagent_type` 走预定义的 explore / plan / general，留空则 Fork。定义放在项目 `.microcode/agents/`、用户目录 `$MICROCODE_HOME/agents/`（未设置时用 `~/.microcode/agents/`）和包内内置文件。Fork 和 `run_in_background` 在后台跑，完成后主对话写入 `<task-notification>`。`MICROCODE_ENABLE_VERIFICATION_AGENT` 打开后才加载 verification。调用传入 `isolation: worktree`，或定义里写了该字段时，子 Agent 在 `.microcode/worktrees/` 的独立 Git Worktree 中改文件。没有有效改动时删除该树并返回 `Worktree cleaned up.`；有改动时保留路径和分支，返回 `Worktree kept at <path> on branch <branch>. Review before merge.`。合并不做内置工具。主会话始终可以调用 `TeamCreate` 和 `TeamDelete`。团队目录在 `.microcode/teams/<team>/`。建团队后，Lead 才能看到 `SendMessage`；`Agent` 在 `name` 非空时 spawn In-process 队员，队员默认进入 `.microcode/worktrees/team-<team>+<name>`。`TeamDelete` 的 `discard` 默认为 false，未合并改动会拒绝删除；没有活动团队或已有别的活动团队时，可用 `team_name` 指定清理磁盘上的遗留团队及其队员 Worktree。`--once` 在本轮建了团队或 spawn 了队员时，会等到队员空闲或失败，并注入 Lead 邮箱通知后再退出。只有 `MICROCODE_COORDINATOR_MODE` 为真时，`TeamCreate` 才让 Lead 进入 Coordinator Mode。停住的一轮记在 sqlite，下次从停住的节点继续。

项目指令从三层 `MICROCODE.md` 加载：项目根 `<workspace>/MICROCODE.md`、项目配置 `<workspace>/.microcode/MICROCODE.md`、用户级 `$MICROCODE_HOME/MICROCODE.md`（未设置时 `~/.microcode/MICROCODE.md`）。前三层按高优先级在前拼接，再按模块槽位装配系统提示：`environment`、`custom-instructions`、`init`、`long-term-memory`、技能、延迟加载 MCP 与压缩提示各占独立模块；`plan_only` 开启时额外装配 `plan-mode` 模块。`environment` 只含工作目录、操作系统与默认 shell 等稳定事实，不含日期或时间；当前日期 `Current date: YYYY-MM-DD (Weekday)` 仅附加到发给模型的请求副本中最后一条用户消息末尾，不写入系统提示、会话历史、SQLite、tape 或事件，保持提示前缀跨天稳定。独占行的 `@include <relative_path>` 会递归展开，最多 5 层，并拒绝环路、越界路径和二进制文件；其他位置的 `@include` 保持原文。`/init` 只生成 `.microcode/INIT.md`，不覆盖三层指令。

记忆采用两级 Markdown 笔记：项目级在 `.microcode/memory/`，用户级在 `~/.microcode/memory/`。笔记分为 `user_preference`、`correction_feedback`、`project_knowledge`、`reference_material` 四类，文件名是 `<type>_<slug>.md`，带 YAML frontmatter。每级用 `MEMORY.md` 维护索引 `- [<type>] <title> — <描述>`，系统提示只注入两级索引（项目级在前、用户级在后，最多 25KB），不注入笔记正文。成功完成的回合每 5 轮或用户消息含 `记住 / 记忆 / 别忘 / remember / memo` 时，后台用当前会话同一模型异步更新笔记；索引超过 200 行或 25KB 时先让模型合并/淘汰，再兜底截断。旧向量、图谱、精排和旧 JSON 记忆已退役，不再读取或注入。

会话持久化在 `<workspace>/.microcode/sessions.sqlite`（WAL、`synchronous=FULL`），每条消息独立提交；压缩用同一事务写入 `compact` 标记和压缩后的消息。工具结果溢写到 `.microcode/sessions/<id>/tool-results/`。`/resume` 打开交互选择器（按标题、ID、模型过滤），也可用 `microcode --resume [id]` 或 `/session` 恢复；恢复先读取最后一个 `compact` 标记之后的消息、清理孤立的尾部工具调用，必要时先压缩并追加暂停提醒，之后续写同一会话 ID。启动时后台清理超过 30 天的会话及其目录。旧 `.microcode/sessions/*.json` 和旧 `memory.json` 不迁移、不读取。新开会话不带旧消息。

超长上下文分两层处理：每轮先按工具结果预算溢写超长输出，Token 接近窗口上限时再摘要旧消息并保留近期原文。`/compact` 可强制压缩。写文件与跑命令默认审批，路径限制在工作区内。批准前可改正文再落盘，支持按轮撤销和回退检查点。命令工具名是 `Bash`：整行交给系统 shell，Windows 使用系统默认 shell。模型提示和工具说明会写明 POSIX 走 `/bin/sh`、Windows 走 `cmd.exe`，在 Windows 上使用 `dir`、`type` 等 cmd 语法，不假设存在 `ls` 或 `cat`。可用管道、`&&` 和重定向。默认超时 30 秒，上限 120 秒。`background=true` 立刻返回 job id，再用 `await_job` 收取。`/cmd` 仍是人手入口。已保存的权限规则 `run_command(...)` 继续命中；自定义 Agent 定义里的 `tools` / `disallowedTools`，以及 Hook 条件里的 `tool == "run_command"`，不会自动改成 `Bash`，需要人手改。

默认全屏 TUI，单次执行和管道退回行式交互。每轮步骤记在本地日志，并可将当前会话导出为离线 pytest，重放工具调用和最终回答。

## 环境

- Python 3.11+
- 一个兼容 Anthropic Messages 或 OpenAI Chat Completions 的接口

## 安装

```powershell
pip install -e ".[dev]"
```

本地网页 UI（可选）：

```powershell
pip install -e ".[web]"
```

`pytest` 仍可在没有网页附加依赖时运行，网页相关测试在缺少 FastAPI 或未构建 `web/dist` 时自动跳过。

## 配置

```powershell
copy .env.example .env
```

在 `.env` 里填写：

| 变量 | 作用 |
|---|---|
| `MICROCODE_API_KEY` | 接口密钥。`.env` 已被 git 忽略 |
| `MICROCODE_BASE_URL` | 接口地址。地址里含 `anthropic` 时走 Anthropic，否则走 OpenAI |
| `MICROCODE_MODEL` | 模型名 |

不配密钥时可以用 `--mock`，离线走脚本模型，不访问网络。

## 运行

```powershell
microcode
microcode "给这个仓库补一个测试"
microcode --once "列出 microcode 目录"
microcode --mock
microcode --readiness
```

交互终端默认是全屏 TUI。`--once`、管道，以及非 TTY 会退回一行一行的 REPL。`--tui` 强制全屏，`--no-tui` 强制行式。

常用参数：

| 参数 | 作用 |
|---|---|
| `--cwd` | 工作区根目录，默认当前目录 |
| `--yes` | 写文件和跑命令不再询问 |
| `--resume [id]` | 恢复最近一次会话，或指定会话 id |
| `--readiness` | 只检查本地配置，不调用模型 |

会话里输入 `/help` 查看斜杠命令，`/help <cmd>` 查看单个命令的名称、别名、说明和用法。`/memory` 只读展示当前两级 `MEMORY.md` 索引（旧的 `/memory add`、`/memory search` 已移除）。工作区状态（含 SQLite 会话库、记忆笔记和工具结果）写在 `.microcode/` 下，这个目录已被 git 忽略。

文件命令放在项目 `.microcode/commands/`，或用户目录 `$MICROCODE_HOME/commands/`（未设置时用 `~/.microcode/commands/`）。Markdown 会注册成 `PROMPT` 命令；`git/log.md` 对应 `/git:log`。项目级同名命令覆盖用户级。

Skill 从项目 `.microcode/skills/` 和用户目录 `$MICROCODE_HOME/skills/`（未设置时用 `~/.microcode/skills/`）加载，项目级同名覆盖用户级。支持 `skill.yaml` + `prompt.md`、带 YAML frontmatter 的 `SKILL.md`，以及 Skill 目录下带 frontmatter 的单个 `.md`。启动、`/help`、补全、执行斜杠命令和 `/skills reload` 时会注册成 `/<name>`。`inline` 会把替换参数后的 SOP 作为配对的 `load_skill` 工具结果写入当前对话；`fork` 在独立对话中执行，只把最终文本交回主对话。`load_skill` 工具仍然可用，返回原文。

Hook 从三份文件追加合并：用户级 `$MICROCODE_HOME/hooks.yaml`（未设置时用 `~/.microcode/hooks.yaml`）、项目级 `.microcode/hooks.yaml`、本地级 `.microcode/hooks.local.yaml`。同名 `id` 由后加载的文件覆盖。`/hooks` 列出当前生效规则，`/hooks reload` 强制重读。`pre_tool_use` 可以拒绝一次工具调用；Hook 只能追加拒绝，不能代替审批。

### 本地网页（可选）

网页是另加的界面，不替换命令行。安装 `.[web]` 后：

```powershell
microcode-web --cwd . --mock
```

浏览器打开 `http://127.0.0.1:8765/`。网页是卡通外观的三栏工作台：左栏列出当前工作区会话，以及当前会话的普通子 Agent 和活动团队；中栏显示主对话，选中队员时只读显示该队员的 transcript；右栏显示审批、主仓库文件编辑、会话改动、普通子 Agent 的状态/摘要/结果，以及队员 Worktree 的路径、分支、未合并改动、Diff 和只读文件。查看子 Agent 或队员不会取消或替换 Lead 当前回合；选中普通子 Agent 时中栏仍是主会话，选中队员时中栏输入框禁用，要给队员发言需先回到 Lead 视图，再由 Lead 调用 `SendMessage`。网页不能保存回队员 Worktree，主仓库 `/api/file` 也不会写入 `.microcode/worktrees/`；`/api/tree` 始终只列主仓库文件。没有普通子 Agent 或活动团队时不显示空节点，进程重启后不会把旧团队目录恢复为活动团队。网页状态统一用 `Idle`、`Working`、`Waiting`、`Stopped`、`Failed`、`Done`。窄屏可用顶部按钮切换三栏。全屏 TUI 仍是默认终端界面，不加三栏和卡通外观。

会话仍写在同一份 `<workspace>/.microcode/sessions.sqlite`；关掉网页服务后可以用 `microcode --resume [id]` 或 TUI 的 `/resume` 接着聊。命令行、TUI 和网页共用同一套工具、审批与结果语义，LangGraph 图和循环两条执行路径也保持相同语义；历史规格 01-15 的验收记录不因这次界面和记忆/会话对齐而改写。前端源码在 `web/`，构建产物由服务同端口托管：

```powershell
cd web
npm install
npm run build
```

## 测试

```powershell
pytest
```

测试不联网、不调用真实模型；后台记忆更新在测试中可用脚本模型和临时目录驱动，不会写当前仓库的 `.microcode/`。
