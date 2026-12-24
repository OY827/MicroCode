# 08-spec-slash-command-alignment.md

## Introduction/Overview

MicroCode 的斜杠命令目前集中在 `microcode/tui/commands.py` 的命令表和 `microcode/app/repl.py` 的字符串分支。CLI、TUI、网页共用 `apply_local_command()`，但没有独立注册中心、命令类型和别名。未知 `/xxx` 在 CLI / TUI 会交给模型，网页则返回 400。`/help xxx` 匹配失败。对照文档要求把命令做成可注册、可解析、按类型分发的模块，并补上文件命令和 Skill 命令。本功能按已确认的对照清单和第 1 轮澄清问题，补齐这些缺口，同时保留现有命令名、工具快捷方式、三端入口，以及规格 02 / 04 / 05 / 07 已验收的 Plan、权限和 `/compact` 行为。

## Goals

- 新增 `microcode/commands/`，提供注册、解析、补全和按类型分发。每个命令带类型、别名、用法、缺参提示和隐藏标记。
- 统一解析斜杠输入。只输入 `/` 时列出可见命令。未知命令提示 `/help`，不再交给模型。`/help <cmd>` 可查看单个命令。
- 现有命令和新增命令都归入 `LOCAL`、`LOCAL_UI`、`PROMPT`。`PROMPT` 把构造后的提示词发给模型，随后工具调用走现有审批。
- 补上 `/clear`、`/session` 子命令、`/plan` 带任务文本、`/do`、`/review`、`/skills info|reload`、文件命令和 Skill 的 `PROMPT` 命令。
- CLI、TUI、网页继续共用同一套命令入口。工具快捷方式继续本地直接执行，并走现有审批。

## User Stories

- **作为使用 MicroCode 改代码的人**，我想用 `/help`、别名和补全找到命令，输错时得到提示，这样不必记住全部命令名。
- **作为使用 MicroCode 改代码的人**，我想在会话里 `/clear`、列出、恢复或删除会话，这样不必退出后再靠 `--resume`。
- **作为使用 Plan 模式的人**，我想继续用 `/plan on|off|approve|reject`，也能 `/plan <任务>` 或 `/do`，这样查看、下达任务和退出计划可以分开做。
- **作为使用 `/review`、文件命令或 Skill 的人**，我想让系统把构造好的提示词发给模型，并在模型随后写文件或跑命令时仍走现有审批，这样扩展命令不会绕过权限。
- **作为维护 MicroCode 的工程师**，我想保留 `/permissions`、`/mode`、`/memory`、工具快捷方式和三端入口，这样这次只补命令系统，不重做已验收子系统。

## Demoable Units of Work

### Unit 1: 注册中心、解析、类型、别名和补全

**Purpose:** 把斜杠命令收进独立模块。输入先解析，再按主名称或别名查找，最后按类型分发。

**Functional Requirements:**

- 系统应新增 `microcode/commands/`，至少包含注册中心、解析和补全。CLI、TUI、网页都通过该模块识别和分发命令。本次不要求一个内置命令一个 handler 文件。现有执行逻辑可以留在原模块，由分发层调用。
- 每个命令应包含名称、说明、类型、处理入口、别名、用法、缺参提示和隐藏标记。类型只能是 `LOCAL`、`LOCAL_UI`、`PROMPT`。
- 注册时，命令名不得与已有命令名或别名冲突，别名也不得与已有命令名或别名冲突。冲突时注册失败。
- 查找时先匹配主名称，再匹配别名。`/help` 与 `/h`、`/?` 找到同一命令。
- 解析应去掉开头 `/`，命令名转小写，参数保持原样。不以 `/` 开头的输入不是命令。只输入 `/` 时视为命令，并列出全部可见命令，不调用模型。
- 找不到命令时，CLI、TUI、网页都应提示输入 `/help` 查看可用命令，不得把该行交给模型。网页不再对未知斜杠命令只返回 400 而不给出这条提示。
- 命令缺少必填参数时，应显示该命令的用法或缺参提示。
- 别名至少包括：`/h`、`/?` 对应 `/help`；`/s` 对应 `/status`；`/c` 对应 `/compact`；`/p` 对应 `/plan`；`/quit` 对应 `/exit`。`/skills` 继续作为主命令。本次不把 `/skills` 改成 `/skill` 的别名。
- 补全应同时匹配主名称和别名。同一命令只出现一次，按命令名字母序排列，最多 8 条，展示命令名和说明。TUI 和网页都遵守这 8 条上限。网页选择后填入主命令。
- `/api/commands` 应返回当前可见命令，包括内置命令、工具快捷方式、当前有效的文件命令和 Skill 命令，并带上别名，供网页补全使用。

**Proof Artifacts:**

- Test: 解析 `/Help Foo Bar` 得到命令名 `help`、参数 `Foo Bar`。只输入 `/` 时判定为命令且没有命令名。
- Test: 注册与已有别名冲突的命令名会失败。`/h` 能找到 `/help`。
- Test: 未知 `/no-such-cmd` 在 CLI / TUI 路径和网页路径都提示 `/help`，不调用模型。
- Test: 补全 `/h` 能命中 `/help`，结果不超过 8 条，同一命令不重复。
- CLI: `--mock --once /` 列出可见命令。`--mock --once /no-such-cmd` 提示 `/help`。

### Unit 2: 现有命令归类，以及 `/help`、`/status`、`/compact`

**Purpose:** 现有命令全部进入三类体系。帮助、状态和压缩按已确认范围补齐，不改已经验收的压缩语义。

**Functional Requirements:**

- 现有命令和工具快捷方式应全部注册，并带上类型。分类如下：
  - `LOCAL`：`/help`、`/status`、`/replay`、`/tape`、`/fixture`、`/cost`、`/sessions`、`/memory`、`/skills`、`/mcp`、`/permissions`、`/mode`、`/todos`、`/jobs`、`/readiness`、`/init`、`/compact`、`/undo`、`/redo`、`/checkpoints`、`/rewind-preview`、`/rewind`、`/exit`，以及 `/ls`、`/tree`、`/grep`、`/read`、`/write`、`/edit`、`/patch`、`/copy`、`/move`、`/delete`、`/cmd`、`/git`。
  - `LOCAL_UI`：`/clear`、`/plan`、`/do`、`/collapse`、`/model`、`/session`。
  - `PROMPT`：`/review`、文件命令、Skill 命令。
- `LOCAL` 命令在本地执行并展示结果。`/compact` 虽会调用模型做摘要，但产出是压缩结果，仍属 `LOCAL`，并继续按规格 07 强制 Layer 2，不看 5000 token 门槛。
- 工具快捷方式继续解析后直接调用对应工具，不改成 `PROMPT`。写文件和跑命令继续走现有审批。
- `/help` 无参数时列出全部可见命令。`/help <cmd>` 或别名时，显示该命令的名称、别名、说明和用法。隐藏命令不出现在列表中，但仍可用 `/help <hidden>` 查看。
- `/status` 继续显示现有字段，并增加当前可用工具数。
- `/memory` 继续使用 `add|search|maintain`。继续使用 `/permissions` 和 `/mode`，不改名为 `/permission`。`/mcp`、`/rewind` 保持现有行为。
- `/skills` 无参数时继续列出技能。`/skills info <name>` 显示该技能的名称、说明和路径。`/skills reload` 重新扫描技能目录，并按 Unit 4 重建 Skill 命令。
- `/collapse` 在 TUI 继续收起工具输出。网页继续给出当前视图的收起结果或说明。CLI 执行 `/collapse` 时提示该命令用于 TUI 和网页，不把它当成未知命令。
- 网页 `/exit`、`/quit` 仍只关闭当前会话视图，不停止本机服务。

**Proof Artifacts:**

- Test: 注册表中每个现有命令都有三类之一的类型。`/read` 为 `LOCAL`，`/plan` 为 `LOCAL_UI`，`/review` 为 `PROMPT`。
- Test: `/help` 列出可见命令。`/help h` 显示 `/help` 的名称、别名、说明和用法。
- Test: `/status` 文本包含当前可用工具数。
- Test: `/compact` 在估算 token 低于 5000 时仍执行规格 07 的强制压缩。
- Test: `/ls` 仍直接调用 `list_files`，不进入模型回合。
- CLI: `--mock --once /help` 列出命令。`--mock --once "/help status"` 显示 `/status` 详情。`--mock --once /status` 含工具数。

### Unit 3: `/clear`、会话子命令、`/plan`、`/do`、`/review`

**Purpose:** 补上会话切换、Plan 任务下达和代码审查入口。恢复或新建会话后，三端都切到目标会话的消息。

**Functional Requirements:**

- `/clear` 和 `/session new` 都应先保存当前会话，再创建空的新会话并切过去。旧会话仍可用 `/session resume` 或 `/sessions` 找回。
- `/session` 无参数时继续显示当前会话。`/session list` 和 `/sessions` 都列出最近会话。
- `/session resume` 无参数时列出最近 10 个候选。随后可用列表序号或会话 id 恢复。`/session resume <序号或id>` 也可直接恢复。
- `/session delete` 接受列表序号或会话 id。无参数时显示用法，不删除当前会话。删除当前会话后，自动创建并切到新会话。
- 会话内恢复、新建或因删除而切换后，CLI、TUI、网页都应切到目标会话的消息。
- `/plan` 无参数时继续显示当前 plan-only 状态。`/plan on` 打开，`/plan off` 和 `/do` 关闭。`/plan approve|reject` 保持规格 02 的现有语义。
- `/plan <任务文本>` 在参数不是 `on|off|approve|reject` 时，先打开 plan-only，再把这段任务文本作为普通用户消息发给模型。
- `/review [额外关注点]` 是 `PROMPT` 命令。它构造审查提示词，关注逻辑错误、安全问题、性能问题和代码风格；若用户给了额外关注点，追加在预设要点后面。命令本身不另做审批。
- `PROMPT` 命令应把构造后的提示词作为这一轮的 user 消息写入会话，再发给模型。模型随后调用的工具走现有权限审批，与普通对话相同。
- mock 模型不应再把用户输入的原文 `/review` 直接转成 `code_review` 工具调用。`/review` 先变成审查提示词，再进入普通模型回合。

**Proof Artifacts:**

- Test: `/clear` 后当前会话 id 变化，旧会话文件仍在，新会话消息为空。
- Test: `/session resume` 无参数列出候选；再按序号恢复后，当前消息等于目标会话消息。
- Test: `/session delete` 无参数不删除。删除当前会话后进入新会话。
- Test: `/plan` 无参数只显示状态。`/plan 分析目录` 打开 plan-only，并把「分析目录」发给模型。`/do` 关闭 plan-only。
- Test: `/review 注意并发` 写入会话的 user 消息包含预设审查要点和「注意并发」，并调用模型。
- CLI: `--mock` 下执行 `/clear`、`/session list`、`/plan`、`/do` 能看到对应结果。

### Unit 4: 文件命令、Skill 命令和三端接入

**Purpose:** 用 Markdown 和 Skill 扩展 `PROMPT` 命令。三端看到同一套可见命令，并按同一优先级处理重名。

**Functional Requirements:**

- 系统应扫描用户级命令目录和项目级 `.microcode/commands/`。用户级目录默认是家目录下的 `.microcode/commands/`；若设置了 `MICROCODE_HOME`，则使用 `$MICROCODE_HOME/commands/`。项目级覆盖用户级。
- 文件命令从 Markdown 加载。可带 YAML frontmatter，字段包括 `description`、`argument-hint`、`aliases`。没有 frontmatter 时，用正文第一个非标题行作为说明。子目录转成命名空间，例如 `git/log.md` 变成 `/git:log`。
- 文件命令一律是 `PROMPT`。模板含 `$ARGUMENTS` 时替换为用户参数；没有占位符但用户传了参数时，追加 `## User Request` 段落。解析失败的文件跳过，不让整个命令系统失败。
- 每次 `/help`、补全和执行斜杠命令前，应重新扫描文件命令。
- 启动时扫描 `.microcode/skills/<name>/SKILL.md`，把每个技能注册为 `/<name>`，类型为 `PROMPT`。调用时把 Skill 内容发给模型；若用户给了参数，追加在后面。本次不做 `fork`。`load_skill` 工具继续保留。
- `/skills reload` 应清理旧的 Skill 命令并重新注册。只清理 Skill 来源的命令，不删除内置命令。
- 重名优先级从高到低：内置命令、工具快捷方式、项目文件命令、用户文件命令、Skill 命令。后者与前者同名时跳过，并在加载文件命令或 `/skills reload` 时给出提示。
- CLI `--once`、TUI、网页对同一条本地命令应给出同类结果。网页 `/api/commands` 与补全使用同一份当前可见命令表。
- 现有权限、取消、超时、plan-only、MCP 审批和规格 07 压缩不因命令系统改造而放宽或收紧。

**Proof Artifacts:**

- Test: 项目级同名文件命令覆盖用户级。`git/log.md` 注册为 `/git:log`。
- Test: `$ARGUMENTS` 被替换。无占位符但有参数时追加 `## User Request`。坏文件被跳过。
- Test: 名为 `review` 的 Skill 或文件命令不能覆盖内置 `/review`。名为 `read` 的 Skill 不能覆盖快捷方式 `/read`。
- Test: 新增 Skill 后执行 `/skills reload`，`/<name>` 成为 `PROMPT` 命令；删除该 Skill 再 reload 后，该命令消失。
- Test: 网页 `/api/commands` 含别名，并能列出当前文件命令或 Skill 命令。
- CLI: 在临时工作区放入一个文件命令后，`--mock --once` 执行该命令会把构造后的提示词发给模型。

## Non-Goals (Out of Scope)

1. **不要求一个内置命令一个 handler 文件。**
2. **不把 `/compact` 改成 token 低于 5000 就跳过。** 继续按规格 07 强制压缩。
3. **不把 `/memory` 改成 `list|clear|edit`，也不把 `/permissions` 改名为 `/permission`。**
4. **不做 Skill 的 `fork` 后台执行。**
5. **不把工具快捷方式改成 `PROMPT` 命令。**
6. **不引入 `.mewcode/` 目录。**
7. **不改网页三栏布局。**

## Design Considerations

- `/help`、用法和错误提示可以继续使用现有英文命令说明风格，只要信息完整。
- `/review` 的预设审查要点应覆盖逻辑、安全、性能和风格；具体句子可以由实现选择。
- 未知命令、缺参、重名跳过和 CLI `/collapse` 的具体措辞可以由实现选择，只要用户能看出原因和下一步。
- 网页三栏布局保持不变。补全列表最多 8 条，选择后填入主命令。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。`PROMPT` 命令构造提示词后，仍进入现有回合循环。
- 测试继续不联网、不调用真实模型。`PROMPT` 命令用 `--mock` 或脚本模型证明会进入模型回合。
- 用户级目录继续用 `MICROCODE_HOME` 指到临时目录。
- 用户可见的 SDD 说明和本规格使用中文。代码标识符、命令和路径保持现有形式。
- 项目已依赖 PyYAML，文件命令 frontmatter 使用现有 YAML 解析，不新增依赖。

## Technical Considerations

- 命令模块负责定义、查找和补全。CLI、TUI、网页负责把分发结果接到现有输入循环、界面状态和回合接口。
- `PROMPT` 命令写入会话的是构造后的提示词，这样 `/replay`、压缩和恢复看到的上下文与实际发给模型的内容一致。
- `/plan <任务文本>` 发出的是普通用户任务，不是 `PROMPT` 命令。它先改 plan-only，再走普通回合。
- 文件命令每次帮助、补全和执行前重扫，是为了中途新增 Markdown 后不必重启。Skill 命令按已确认范围，在启动和 `/skills reload` 时重建。
- 现有 `handle_local_command()` / `apply_local_command()` 可以留作兼容入口，但识别、别名和未知命令处理应以新注册中心为准。

## Security Considerations

- 文件命令和 Skill 命令只读取约定目录中的 Markdown / `SKILL.md`，不得借命令名读出工作区以外的文件。
- `PROMPT` 命令不能绕过写文件、跑命令和 MCP 的现有审批。
- 工具快捷方式继续走现有审批，不得因为改成注册命令就自动放行。
- `/session delete` 只能删除会话目录中的合法会话 id，不得接受路径穿越。
- 证明使用临时目录、`--mock` 和本地 pytest，不读取或写入真实密钥。

## Success Metrics

1. **注册和解析可用：** 别名能找到主命令，未知命令提示 `/help`，补全最多 8 条且不重复。
2. **三类分发成立：** 现有命令都有类型。快捷方式仍本地执行。`PROMPT` 命令会进入模型回合。
3. **会话和 Plan 可演示：** `/clear`、`/session resume`、`/plan <任务>`、`/do`、`/review` 在 CLI 可运行。
4. **扩展命令可加载：** 文件命令和 Skill 命令能注册；重名时内置命令和快捷方式优先。
5. **三端一致：** CLI、TUI、网页对同一条本地命令给出同类结果。
6. **旧能力仍在：** `/permissions`、`/mode`、`/memory`、`/compact`、工具审批和 `load_skill` 继续工作。

## Open Questions

1. `/review` 预设提示词、未知命令提示和重名跳过提示的具体措辞可以由实现选择，只要审查要点完整，用户能看出原因。
2. `/api/commands` 的字段名可以由实现选择，只要网页补全拿得到主名称、别名、说明和用法。
3. `/skills info` 在缺少名称时显示用法即可；是否附带 `SKILL.md` 正文可以由实现选择，但名称、说明和路径必须出现。
