# 08-tasks-slash-command-alignment.md

对应规格：`docs/specs/08-spec-slash-command-alignment/08-spec-slash-command-alignment.md`

实现时采用以下已记录假设：

- `/review` 预设提示词、未知命令提示、重名跳过提示和 CLI `/collapse` 提示使用现有英文命令说明风格，只要审查要点覆盖逻辑、安全、性能和风格，用户能看出原因和下一步。
- `/api/commands` 继续返回 `name`、`hint`、`usage`，并增加 `aliases`。网页补全用主名称和别名匹配。
- `/skills info` 缺少名称时显示用法。输出必须包含名称、说明和路径；可以附带 `SKILL.md` 正文。
- 现有 `handle_local_command()` / `apply_local_command()` 可留作兼容入口，但识别、别名和未知命令处理以 `microcode/commands/` 注册中心为准。
- 用户级命令目录：设置了 `MICROCODE_HOME` 时用 `$MICROCODE_HOME/commands/`，否则用 `~/.microcode/commands/`。
- 网页未知斜杠命令可以继续返回 400，但错误文本必须提示 `/help`，且不调用模型。
- `/plan <任务文本>` 先打开 plan-only，再把任务文本作为普通用户消息发给模型。现有把 `/plan weird` 当成 usage 错误的测试要改掉。
- `/help`、用法和错误提示可以继续使用现有英文风格。
- 本次不要求一个内置命令一个 handler 文件。
- 测试不联网、不调用真实模型。`PROMPT` 命令用 `--mock` 或脚本模型证明会进入模型回合。
- 用户级目录用 `MICROCODE_HOME` 指到临时目录。
- 网页保持三栏布局。补全最多 8 条，选择后填入主命令。
- `/compact` 继续按规格 07 强制压缩，不看 5000 token 门槛。
- `/memory`、`/permissions`、`/mode`、工具快捷方式和 `load_skill` 保持现有语义。

父任务按依赖排列：先做注册中心、解析、别名和补全，再把现有命令归入三类并补帮助和状态，然后做会话、Plan 和 `/review`，最后做文件命令、Skill 命令和三端接入。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；用 pytest 回归；默认图路径；会话里输入 `/help` 查看斜杠命令；`--mock` 可离线运行 | none |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；开发依赖为 pytest；已依赖 PyYAML | none |
| `web/package.json` | yes | 网页用 Vite + React；`npm run build` 产出静态文件；`oxlint` 做前端检查 | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏布局；以 `/` 开头并且能对上本地命令或工具快捷方式的行不经过模型 | 与规格 08 部分冲突：未知 `/xxx` 现在 CLI / TUI 会交给模型。以规格 08 为准，未知斜杠命令提示 `/help` |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json` 和 `docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/commands/__init__.py` | 新建：导出注册中心、解析、补全和分发入口。 |
| `microcode/commands/registry.py` | 新建：Command 类型、三类命令、别名表、冲突检查和查找。 |
| `microcode/commands/parser.py` | 新建：解析 `(命令名, 参数, 是否是命令)`。 |
| `microcode/commands/completion.py` | 新建：主名称和别名前缀匹配，去重，最多 8 条。 |
| `microcode/commands/loader.py` | 新建：扫描用户级和项目级 Markdown 文件命令。 |
| `microcode/commands/dispatch.py` | 新建：按类型分发，处理单独 `/`、未知命令和缺参。 |
| `microcode/tui/commands.py` | 现有命令表。改为从注册中心生成，或改为兼容导出。 |
| `microcode/tui/app.py` | TUI 提交、补全和 `/collapse` 改走新分发。 |
| `microcode/tui/keys.py` | TUI 补全改用新匹配，含别名，最多 8 条。 |
| `microcode/tui/chrome.py` | 继续最多显示 8 条补全。 |
| `microcode/app/repl.py` | CLI / 共用本地命令入口。接入解析、别名、未知命令、新命令和 `PROMPT` 转发。 |
| `microcode/app/main.py` | `--once` 走同一套命令入口。未知命令不再交给模型。 |
| `microcode/app/status.py` | `/status` 增加当前可用工具数。 |
| `microcode/app/shortcuts.py` | 工具快捷方式继续本地执行和审批，并注册为 `LOCAL`。 |
| `microcode/session/plan.py` | `/plan` 保留 `on|off|approve|reject`；任务文本不再当成 usage 错误。 |
| `microcode/session/store.py` | `/clear`、`/session new|resume|delete` 使用现有创建、列表、加载和删除。 |
| `microcode/workspace/skills.py` | `/skills info|reload` 和 Skill 命令扫描继续用现有目录约定。 |
| `microcode/model/mock.py` | 去掉把原文 `/review` 直接转成 `code_review` 的特殊路径。 |
| `microcode/server/app.py` | `/api/commands` 返回当前可见命令和别名。未知命令错误文本提示 `/help`。 |
| `microcode/server/turns.py` | 网页本地命令、未知命令、`PROMPT` 转发和会话切换。 |
| `web/src/App.jsx` | 补全匹配别名，最多 8 条，选择后填入主命令。不改三栏布局。 |
| `README.md` | 补充命令注册、文件命令和 Skill 命令说明。 |
| `tests/test_commands.py` | 新建：解析、注册冲突、别名、补全、类型和未知命令。 |
| `tests/test_command_files.py` | 新建：文件命令双路径、命名空间、`$ARGUMENTS`、坏文件和重名跳过。 |
| `tests/test_command_skills.py` | 新建：Skill 注册为 `PROMPT`、reload、同名跳过。 |
| `tests/test_repl.py` | 更新 `/help`、`/plan`、未知命令和别名回归。 |
| `tests/test_tui.py` | 更新补全匹配别名和 8 条上限。 |
| `tests/test_web_commands.py` | 更新 `/api/commands`、未知命令和网页本地命令。 |
| `tests/test_status.py` | `/status` 含工具数。 |
| `tests/test_plan_only.py` | `/plan` 查看、开关和任务文本。 |
| `tests/test_session.py` | `/clear` 和 `/session` 子命令。 |
| `tests/test_skills.py` | `/skills info|reload` 与 `load_skill` 仍可用。 |
| `tests/test_shortcuts.py` | 快捷方式仍本地解析和执行。 |
| `tests/test_review_and_fixture.py` | `/review` 改为 `PROMPT` 后的回归。 |
| `tests/test_compact.py` | `/compact` 仍强制压缩。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 新增测试放在 `tests/`，与现有 `test_*.py` 命名一致。
- 网页补全要改 `web/src/App.jsx`。改完后如需静态资源，再运行 `web` 下的 `npm run build`。三栏布局不变。
- 证明材料只用临时目录、`--mock`、脚本模型和本地 pytest，不写入真实密钥，也不读写真实用户主目录里的命令文件。
- 现有权限、取消、超时、plan-only、MCP 审批和规格 07 压缩测试应继续通过。
- `docs/design.md` 仍写未知斜杠命令可能进入模型。实现以规格 08 为准；若本次改文档，只改命令识别这一句，不改审批和三栏布局。

## Tasks

### [x] 1.0 做注册中心、解析、别名和补全

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_commands.py -q` 通过。解析 `/Help Foo Bar` 得到命令名 `help`、参数 `Foo Bar`。只输入 `/` 时判定为命令且没有命令名。
- Test: 注册与已有别名冲突的命令名会失败。`/h` 能找到 `/help`。
- Test: 未知 `/no-such-cmd` 在 CLI / TUI 路径和网页路径都提示 `/help`，不调用模型。
- Test: 补全 `/h` 能命中 `/help`，结果不超过 8 条，同一命令不重复。
- CLI: `--mock --once /` 列出可见命令。`--mock --once /no-such-cmd` 提示 `/help`。证明中不出现真实密钥。

#### 1.0 Tasks

- [x] 1.1 新建 `microcode/commands/`。`Command` 含名称、说明、类型、处理入口、别名、用法、缺参提示和隐藏标记。类型只能是 `LOCAL`、`LOCAL_UI`、`PROMPT`。
- [x] 1.2 实现注册中心。命令名和别名双向冲突时注册失败。查找先主名称、再别名。
- [x] 1.3 实现解析：去掉 `/`，命令名转小写，参数保持原样。不以 `/` 开头则不是命令。只输入 `/` 时判定为命令。
- [x] 1.4 实现补全：匹配主名称和别名，同一命令只出现一次，按命令名字母序，最多 8 条，展示命令名和说明。
- [x] 1.5 把 CLI、TUI、网页的命令识别改到注册中心。单独 `/` 列出可见命令。未知斜杠命令提示 `/help`，不交给模型。缺必填参数时显示用法。
- [x] 1.6 注册别名 `/h`、`/?`、`/s`、`/c`、`/p`，并把 `/quit` 收成 `/exit` 的别名。`/skills` 继续作为主命令。
- [x] 1.7 更新 `microcode/server/app.py`、`web/src/App.jsx`、`tests/test_commands.py`、`tests/test_tui.py` 和 `tests/test_web_commands.py`。`/api/commands` 返回别名。网页补全最多 8 条，选择后填入主命令。
- [x] 1.8 在临时工作区做 CLI 证明：`--mock --once /` 列出命令，`--mock --once /no-such-cmd` 提示 `/help`。

### [x] 2.0 把现有命令归入三类，并补 `/help`、`/status`、`/compact`

#### 2.0 Proof Artifact(s)

- Test: 注册表中每个现有命令都有三类之一的类型。`/read` 为 `LOCAL`，`/plan` 为 `LOCAL_UI`，`/review` 为 `PROMPT`。
- Test: `/help` 列出可见命令。`/help h` 显示 `/help` 的名称、别名、说明和用法。
- Test: `/status` 文本包含当前可用工具数。
- Test: `/compact` 在估算 token 低于 5000 时仍执行规格 07 的强制压缩。
- Test: `/ls` 仍直接调用 `list_files`，不进入模型回合。
- CLI: `--mock --once /help` 列出命令。`--mock --once "/help status"` 显示 `/status` 详情。`--mock --once /status` 含工具数。

#### 2.0 Tasks

- [x] 2.1 把现有命令和工具快捷方式全部注册，并按规格标注类型。`/compact` 标为 `LOCAL`。`/model`、`/session`、`/plan`、`/collapse` 标为 `LOCAL_UI`。
- [x] 2.2 工具快捷方式继续走 `microcode/app/shortcuts.py` 本地执行和现有审批，不改成 `PROMPT`。
- [x] 2.3 更新 `/help`：无参数列出可见命令；有参数或别名时显示该命令的名称、别名、说明和用法。隐藏命令不进列表，但仍可 `/help <hidden>` 查看。
- [x] 2.4 更新 `microcode/app/status.py`：保留现有字段，并显示当前可用工具数。
- [x] 2.5 `/compact` 继续按规格 07 强制 Layer 2。`/memory`、`/permissions`、`/mode`、`/mcp`、`/rewind` 保持现有行为。CLI `/collapse` 提示该命令用于 TUI 和网页。网页 `/exit`、`/quit` 仍只关闭当前会话视图。
- [x] 2.6 `/skills` 无参数继续列表。增加 `/skills info <name>`，显示名称、说明和路径。`/skills reload` 先重新扫描目录，Skill 命令重建放到任务 4.0。
- [x] 2.7 更新 `tests/test_repl.py`、`tests/test_status.py`、`tests/test_shortcuts.py`、`tests/test_compact.py` 和 `tests/test_skills.py`，覆盖任务 2.0 的证明。
- [x] 2.8 在临时工作区做 CLI 证明：`--mock --once /help`、`/help status`、`/status`。

### [x] 3.0 做 `/clear`、会话子命令、`/plan`、`/do` 和 `/review`

#### 3.0 Proof Artifact(s)

- Test: `/clear` 后当前会话 id 变化，旧会话文件仍在，新会话消息为空。
- Test: `/session resume` 无参数列出候选；再按序号恢复后，当前消息等于目标会话消息。
- Test: `/session delete` 无参数不删除。删除当前会话后进入新会话。
- Test: `/plan` 无参数只显示状态。`/plan 分析目录` 打开 plan-only，并把「分析目录」发给模型。`/do` 关闭 plan-only。
- Test: `/review 注意并发` 写入会话的 user 消息包含预设审查要点和「注意并发」，并调用模型。
- CLI: `--mock` 下执行 `/clear`、`/session list`、`/plan`、`/do` 能看到对应结果。

#### 3.0 Tasks

- [x] 3.1 实现 `/clear` 和 `/session new`：先保存当前会话，再创建空的新会话并切过去。旧会话文件保留。
- [x] 3.2 实现 `/session list`、`/session resume`、`/session delete`。`resume` 和 `delete` 接受最近 10 条列表中的序号或会话 id。`resume` 无参数列出候选。`delete` 无参数显示用法。删除当前会话后自动新建并切换。`/sessions` 继续可列出最近会话。`/session` 无参数继续显示当前会话。
- [x] 3.3 会话切换后，CLI、TUI、网页都切到目标会话的消息。删除只接受合法会话 id，拒绝路径穿越。
- [x] 3.4 更新 `microcode/session/plan.py` 和 `/plan` 分发：无参数显示状态；`on|off|approve|reject` 保持现有语义；其他任务文本先打开 plan-only 再发给模型。增加 `/do`，作用等同 `/plan off`。
- [x] 3.5 实现 `/review [额外关注点]`：构造含逻辑、安全、性能、风格的审查提示词，追加用户参数，作为 user 消息写入会话后发给模型。命令层不另做审批。更新 `microcode/model/mock.py`，不再把原文 `/review` 直接转成 `code_review`。
- [x] 3.6 `PROMPT` 命令写入会话的是构造后的提示词。模型随后调用的工具走现有权限审批。
- [x] 3.7 更新 `tests/test_session.py`、`tests/test_plan_only.py`、`tests/test_repl.py`、`tests/test_review_and_fixture.py` 和网页会话切换相关测试。
- [x] 3.8 在临时工作区做 CLI 证明：`--mock` 下执行 `/clear`、`/session list`、`/plan`、`/do`。

### [x] 4.0 做文件命令、Skill 命令和三端接入

#### 4.0 Proof Artifact(s)

- Test: 项目级同名文件命令覆盖用户级。`git/log.md` 注册为 `/git:log`。
- Test: `$ARGUMENTS` 被替换。无占位符但有参数时追加 `## User Request`。坏文件被跳过。
- Test: 名为 `review` 的 Skill 或文件命令不能覆盖内置 `/review`。名为 `read` 的 Skill 不能覆盖快捷方式 `/read`。
- Test: 新增 Skill 后执行 `/skills reload`，`/<name>` 成为 `PROMPT` 命令；删除该 Skill 再 reload 后，该命令消失。
- Test: 网页 `/api/commands` 含别名，并能列出当前文件命令或 Skill 命令。
- Test: `.\.venv\Scripts\python.exe -m pytest -q` 全部通过。
- CLI: 在临时工作区放入一个文件命令后，`--mock --once` 执行该命令会把构造后的提示词发给模型。
- 检查：权限、取消、超时、plan-only、MCP 审批和规格 07 压缩回归仍通过。网页三栏布局保持不变。

#### 4.0 Tasks

- [x] 4.1 实现 `microcode/commands/loader.py`：扫描 `$MICROCODE_HOME/commands/` 或 `~/.microcode/commands/`，以及项目 `.microcode/commands/`。项目级覆盖用户级。解析 frontmatter；没有 frontmatter 时用正文第一个非标题行作说明。子目录转成 `/目录:命令`。坏文件跳过。
- [x] 4.2 文件命令注册为 `PROMPT`。有 `$ARGUMENTS` 就替换；没有占位符但有参数时追加 `## User Request`。每次 `/help`、补全和执行斜杠命令前重新扫描文件命令。
- [x] 4.3 启动时把 `.microcode/skills/<name>/SKILL.md` 注册为 `/<name>`，类型 `PROMPT`。调用时发送 Skill 内容，用户参数追加在后面。不做 `fork`。保留 `load_skill`。
- [x] 4.4 `/skills reload` 清理旧的 Skill 命令并重建。只清理 Skill 来源的命令。
- [x] 4.5 重名优先级：内置命令、工具快捷方式、项目文件命令、用户文件命令、Skill 命令。后者同名时跳过并提示。命令名不得借路径读出约定目录以外的文件。
- [x] 4.6 更新 `microcode/server/app.py`、`microcode/server/turns.py` 和 `web/src/App.jsx`：网页使用同一份可见命令表，`PROMPT` 命令进入普通模型回合，会话切换后显示目标消息。
- [x] 4.7 更新 `README.md`，补充 `/help <cmd>`、文件命令目录和 Skill 命令。必要时只改 `docs/design.md` 里未知斜杠命令会进入模型的那一句。
- [x] 4.8 编写并运行 `tests/test_command_files.py`、`tests/test_command_skills.py` 和相关网页测试。运行全量 pytest。做文件命令的 CLI `--mock --once` 证明。确认权限、取消、超时、plan-only、MCP 审批和压缩回归仍通过。
