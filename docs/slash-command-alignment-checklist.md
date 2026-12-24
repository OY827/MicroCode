# 斜杠命令对照清单

请直接在本文件中勾选。保存后告诉我即可。

对照文档是 [Python源码解析：命令注册与分发](https://my.feishu.cn/wiki/P0K6wiy1hi6CpXknOT6cdxP6n9b)。文档走读 MewCode 的命令系统：注册中心、解析、按类型分发、别名、补全、文件命令和 Skill 动态注册。下面按文档条目列出，并补上 MicroCode 已有、文档没写的行为。未勾选的项本次不做。

## 填写结果

已按你的勾选收口。原则选 **(A) 保留现有命令名、工具快捷方式和三端入口；只补文档缺口**。

本次要做：独立 `commands/` 模块、三种命令类型、别名、统一解析、未知命令提示 `/help`、补全、`/help <cmd>`、`/clear`、`/session` 子命令、`/plan` 带任务文本、`/do`、`/review`、`/skills info|reload`、文件命令、Skill 注册为 `PROMPT` 斜杠命令。

本次不做：一个命令一个 handler 文件、`/compact` 的 5000 token 门槛、`/memory` 和 `/permissions` 改名或改子命令、Skill 的 `fork` 后台执行、把工具快捷方式改成 PROMPT 命令。

后续已确认：Skill 走 `PROMPT`。扫描 `.microcode/skills/<name>/SKILL.md`，注册为 `/<name>`；与内置命令同名时跳过。调用时把 Skill 内容发给模型，用户参数追加在后面。`/skills reload` 时清理并重建 Skill 命令。`load_skill` 工具继续保留，供普通对话按需加载。`PROMPT` 发给模型后，模型调用的工具走现有权限审批。

`5.3` 未勾选。结合 `10.5`，`/skills` 继续作为主命令，并增加 `info`、`reload`。

## 1. 对齐原则

当前命令表在 `microcode/tui/commands.py`，执行集中在 `microcode/app/repl.py`。CLI、TUI、网页共用 `apply_local_command()`。文档要求独立 `commands/` 模块、三种命令类型、别名和统一解析。

- [x] (A) 保留现有命令名、工具快捷方式和三端入口；只补文档缺口
- [ ] (B) 以文档为准。冲突项改成文档写法，包括 `/permission`、`/session` 子命令、`/memory list|clear|edit`
- [ ] (C) 逐项决定：下面各题分别选择
- [ ] (D) 其他（请说明）

**推荐：** (A)。先补注册、解析、分发和缺失命令，不先改已经验收过的 `/permissions`、`/sessions`、`/mode`、`/plan on|off`。

## 2. 模块与注册中心

文档把命令放在 `commands/`：`registry.py`、`parser.py`、`completion.py`、`loader.py`、`handlers/`，一个命令一个文件。`Command` 含 `name`、`description`、`type`、`handler`、`aliases`、`usage`、`arg_prompt`、`hidden`。注册时命令名和别名双向冲突则抛错。当前 `SlashCommand` 只有 `name`、`hint`、`usage`。

- [x] 2.1 新增 `microcode/commands/`，拆出注册中心、解析、补全和按命令分发
- [ ] 2.2 继续把执行留在 `repl.py`，只补能力和命令表字段
- [x] 2.3 `Command` 补上类型、别名、用法、缺参提示和隐藏标记
- [x] 2.4 注册时检查命令名和别名冲突
- [ ] 2.5 一个内置命令一个 handler 文件
- [ ] 2.6 其他（请说明）

**推荐：** 2.1、2.3、2.4。handler 可以先按文件拆，但不要求一次搬完所有现有命令。

## 3. 解析与分发

文档 `parse_command()` 返回 `(命令名, 参数, 是否是命令)`。只输入 `/` 时列出全部可用命令。找不到命令时提示 `/help`。缺参数时显示 `arg_prompt`。当前 CLI / TUI 把未知 `/xxx` 交给模型；网页对未知斜杠命令返回 400。`/help xxx` 现在匹配失败。

- [x] 3.1 统一解析：去掉 `/`，命令名转小写，参数保持原样
- [x] 3.2 只输入 `/` 时列出全部可见命令，不调用模型
- [x] 3.3 CLI / TUI / 网页对未知斜杠命令都提示 `/help`，不交给模型
- [x] 3.4 缺必填参数时显示该命令的用法
- [x] 3.5 `/help <cmd>` 显示单个命令的名称、别名、说明和用法
- [ ] 3.6 继续让 CLI / TUI 把未知 `/xxx` 交给模型
- [ ] 3.7 其他（请说明）

**推荐：** 3.1、3.2、3.3、3.4、3.5。网页已经拒绝未知命令，CLI / TUI 应对齐。

## 4. 命令类型

文档分三种：`LOCAL` 本地执行并展示结果；`LOCAL_UI` 还要改界面状态，例如清屏、切 Plan 模式；`PROMPT` 把构造好的提示词发给模型。当前没有类型字段。`/collapse` 只在 TUI / 网页收起工具输出。

- [x] 4.1 给命令加上 `LOCAL` / `LOCAL_UI` / `PROMPT` 三种类型
- [x] 4.2 `/clear`、`/plan`、`/do`、`/collapse` 走 `LOCAL_UI`
- [x] 4.3 `/review` 和文件命令、Skill 命令走 `PROMPT`
- [x] 4.4 `PROMPT` 命令只把提示词发给模型；模型随后调用的工具走现有权限审批（规则、`/mode`、询问、记住允许）。命令本身不另做一层审批
- [ ] 4.5 继续不引入类型字段，按现有分支执行
- [ ] 4.6 其他（请说明）

**推荐：** 4.1、4.2、4.3、4.4。

## 5. 别名

文档别名示例：`/help` 对应 `/h`、`/?`；`/status` 对应 `/s`；`/compact` 对应 `/c`；`/plan` 对应 `/p`；`/skill` 对应 `/skills`。查找先主名称、再别名。当前只有 `/quit` 作为单独命令，等同 `/exit`。

- [x] 5.1 增加文档中的别名：`/h`、`/?`、`/s`、`/c`、`/p`
- [x] 5.2 `/quit` 改为 `/exit` 的别名
- [ ] 5.3 `/skills` 继续作为主命令；若增加 `/skill`，把 `/skills` 收成它的别名
- [x] 5.4 补全时命令名或任一别名命中都显示主命令，同一命令只出现一次
- [ ] 5.5 本次不加别名
- [ ] 5.6 其他（请说明）

**推荐：** 5.1、5.2、5.4。`/skills` 先保持主命令，避免已有帮助文本和测试一起改名。

## 6. 自动补全

文档按前缀匹配，按命令名字母序，最多 8 条，展示“命令名 + 描述”。TUI 已最多显示 8 条。网页列出全部前缀匹配项，没有上下键选择。当前补全不匹配别名。

- [x] 6.1 补全同时匹配主名称和别名
- [x] 6.2 结果按命令名字母序，最多 8 条
- [x] 6.3 网页补全也限制 8 条，并支持选择后填入主命令
- [ ] 6.4 继续保持 TUI 8 条、网页不截断
- [ ] 6.5 其他（请说明）

**推荐：** 6.1、6.2、6.3。

## 7. `/help`、`/status`、`/compact`

`/help` 现在只打印整份帮助。`/status` 已显示工作区、会话、模型、上下文、记忆、权限和撤销。`/compact` 在规格 07 中是强制 Layer 2，跳过阈值和熔断。文档要求 token 低于 5000 时直接返回，避免无效模型调用。

- [x] 7.1 `/help` 无参数列出全部可见命令；有参数时查单个命令
- [x] 7.2 `/status` 继续用现有字段，并补上当前可用工具数
- [ ] 7.3 `/compact` 在 token 低于 5000 时直接返回，不调用模型
- [x] 7.4 `/compact` 继续按规格 07：强制压缩，不看 5000 token 门槛
- [ ] 7.5 其他（请说明）

**推荐：** 7.1、7.2、7.4。规格 07 刚确认 `/compact` 强制压缩；5000 token 门槛会改变这条已验收行为。

## 8. `/clear` 与会话命令

文档 `/clear` 清除对话并创建新会话。`/session` 有 `list` / `resume` / `new` / `delete`。`resume` 支持先列出候选，再按序号恢复。当前 `/session` 只显示当前会话，`/sessions` 只列表；恢复靠 `--resume` 或网页会话列表；删除靠网页 API。

- [x] 8.1 增加 `/clear`：清空当前对话并创建新会话
- [x] 8.2 `/session` 增加 `list` / `resume` / `new` / `delete`
- [x] 8.3 `/session resume` 支持先列出候选，再按序号恢复
- [x] 8.4 保留 `/sessions` 作为列表入口
- [x] 8.5 会话内恢复后，CLI / TUI / 网页都切到目标会话的消息
- [ ] 8.6 本次不做 `/clear` 和会话子命令
- [ ] 8.7 其他（请说明）

**推荐：** 8.1、8.2、8.3、8.4、8.5。`/sessions` 先保留，避免打断现有用法。

## 9. `/plan`、`/do`、`/review`

文档 `/plan` 切到只读 Plan 模式；若后面还带了任务文本，立刻把这段话发给模型。`/do` 退出 Plan 模式。`/review` 是 PROMPT 命令，审查当前 git diff，用户参数追加在预设审查要点后面。当前 `/plan` 只有 `on|off|approve|reject`；`/plan 分析目录` 只回 usage。`/review` 不是本地命令；只有 mock 模型会把它转成 `code_review` 工具调用。

- [x] 9.1 `/plan` 无参数时切换或显示 Plan 模式；带任务文本时切模式后立刻发给模型
- [x] 9.2 保留 `/plan on|off|approve|reject`
- [x] 9.3 增加 `/do`，作用等同关闭 plan-only
- [x] 9.4 增加 `/review [额外关注点]`，构造审查提示词后发给模型
- [ ] 9.5 `/review` 继续不当本地命令
- [ ] 9.6 其他（请说明）

**推荐：** 9.1、9.2、9.3、9.4。Plan 审批语义按规格 02 保留。

## 10. `/memory`、`/permission`、`/skill`、`/mcp`、`/rewind`

文档 `/memory` 是 `list|clear|edit`。`/permission` 是 `mode|rules|add|reset`。`/skill` 是 `list|info|reload`。`/mcp` 显示服务器状态。`/rewind` 回退检查点。当前对应命令是 `/memory add|search|maintain`、`/permissions clear|remove`、`/mode`、`/skills`、`/mcp`、`/rewind`。

- [x] 10.1 `/memory` 保留现有 `add|search|maintain`，不改成文档的 `list|clear|edit`
- [ ] 10.2 `/memory` 改成文档子命令，或两套子命令并存
- [x] 10.3 继续使用 `/permissions` 和 `/mode`，不改名为 `/permission`
- [ ] 10.4 命令改名为 `/permission`，并把 mode / rules / add / reset 收进去
- [x] 10.5 `/skills` 增加 `info`；`reload` 重新扫描技能目录
- [x] 10.6 `/mcp`、`/rewind` 保持现有行为
- [ ] 10.7 其他（请说明）

**推荐：** 10.1、10.3、10.5、10.6。记忆和权限命令已经按前面规格验收，这次不改名、不改子命令语义。

## 11. 文件命令

文档扫描 `~/.mewcode/commands/` 和 `$work_dir/.mewcode/commands/`，后者覆盖前者。Markdown 可带 YAML frontmatter：`description`、`argument-hint`、`aliases`。子目录变成命名空间，例如 `git/log.md` 变成 `/git:log`。文件命令一律是 PROMPT 类型。有 `$ARGUMENTS` 就替换；没有占位符但用户传了参数，就追加 `## User Request`。解析失败跳过该文件。

- [x] 11.1 扫描用户目录和项目目录，项目级覆盖用户级
- [x] 11.2 用户目录用 `~/.microcode/commands/`，项目目录用 `.microcode/commands/`
- [x] 11.3 解析 Markdown frontmatter；没有 frontmatter 时用正文第一个非标题行作说明
- [x] 11.4 子目录转成 `/目录:命令` 命名空间
- [x] 11.5 支持 `$ARGUMENTS` 替换和缺省追加
- [x] 11.6 坏文件跳过，不让整个命令系统失败
- [ ] 11.7 本次不做文件命令
- [ ] 11.8 其他（请说明）

**推荐：** 11.1 到 11.6。目录跟现有 `.microcode/` 约定走，不引入 `.mewcode/`。

## 12. Skill 动态注册

文档 `/skill reload` 时先清掉旧的 Skill 命令再重新注册。同名内置命令优先。Skill 命令按 `fork` / `inline` 执行。当前 Skill 只通过 `/skills`、系统提示目录和 `load_skill` 工具使用。

- [x] 12.1 Skill 注册为斜杠命令；与内置命令同名时跳过
- [x] 12.2 `/skill reload` 或 `/skills reload` 时清理并重建 Skill 命令
- [ ] 12.3 `inline` 把 Skill 内容注入后发给模型；`fork` 在后台执行
- [ ] 12.4 继续只保留 `/skills` 列表和 `load_skill` 工具，不把 Skill 注册成命令
- [x] 12.5 其他：Skill 命令一律走 `PROMPT`。调用 `/<name>` 时把 `.microcode/skills/<name>/SKILL.md` 内容发给模型，用户参数追加在后面。本次不做 `fork`。`load_skill` 工具继续保留

**推荐：** 12.4。现有 Skill 加载路径已经可用；动态注册会牵动命令表、补全和网页 `/api/commands`。

## 13. 现有命令保留

文档没有写这些命令：`/replay`、`/tape`、`/fixture`、`/model`、`/cost`、`/todos`、`/jobs`、`/readiness`、`/init`、`/undo`、`/redo`、`/checkpoints`、`/rewind-preview`、`/collapse`，以及 `/ls`、`/read`、`/cmd`、`/git` 等工具快捷方式。

- [x] 13.1 上述现有命令和工具快捷方式全部保留
- [x] 13.2 CLI、TUI、网页继续共用同一套本地命令入口
- [x] 13.3 网页 `/exit`、`/quit` 仍只关闭当前会话视图，不停止本机服务
- [x] 13.4 工具快捷方式继续本地直接执行，并走现有审批；不改成文档里的 PROMPT 命令
- [x] 13.5 `PROMPT` 命令发给模型后，模型调用的工具与普通对话同一套审批
- [ ] 13.6 其他（请说明）

**推荐：** 13.1、13.2、13.3、13.4、13.5。

## 14. 验收

按已勾选范围验收。未勾选项不作为本次通过条件。

- [ ] 14.1 存在 `microcode/commands/`，含注册、解析、补全和分发。`Command` 有类型、别名、用法、缺参提示和隐藏标记。命令名与别名冲突时注册失败
- [ ] 14.2 解析去掉 `/`，命令名转小写，参数保持原样。只输入 `/` 时列出全部可见命令，不调用模型
- [ ] 14.3 CLI、TUI、网页对未知斜杠命令都提示 `/help`，不交给模型。缺必填参数时显示该命令用法
- [ ] 14.4 `/help` 无参数列出全部可见命令；`/help <cmd>` 或别名显示该命令的名称、别名、说明和用法
- [ ] 14.5 `/h`、`/?`、`/s`、`/c`、`/p` 分别等同 `/help`、`/help`、`/status`、`/compact`、`/plan`。`/quit` 是 `/exit` 的别名
- [ ] 14.6 补全同时匹配主名称和别名，同一命令只出现一次，按命令名字母序，最多 8 条。网页补全同样最多 8 条，选择后填入主命令
- [ ] 14.7 `/status` 保留现有字段，并显示当前可用工具数。`/compact` 仍按规格 07 强制压缩，token 低于 5000 时也执行
- [ ] 14.8 `/clear` 清空当前对话并创建新会话。`/session` 支持 `list`、`resume`、`new`、`delete`。`/session resume` 可先列出候选再按序号恢复。`/sessions` 仍可列出最近会话。恢复后 CLI、TUI、网页都切到目标会话的消息
- [ ] 14.9 `/plan` 无参数时切换或显示 Plan 模式；带任务文本时切模式后立刻发给模型。`/plan on|off|approve|reject` 仍可用。`/do` 关闭 plan-only
- [ ] 14.10 `/review [额外关注点]` 构造审查提示词后发给模型，不在命令层另做审批。模型随后调用的工具走现有权限审批
- [ ] 14.11 `/memory` 仍是 `add|search|maintain`。继续使用 `/permissions` 和 `/mode`。`/skills` 仍是主命令，并支持 `info`、`reload`。`/mcp`、`/rewind` 保持现有行为
- [ ] 14.12 文件命令扫描 `~/.microcode/commands/` 和 `.microcode/commands/`，项目级覆盖用户级。支持 frontmatter、无 frontmatter 时用正文第一个非标题行作说明、`/目录:命令` 命名空间、`$ARGUMENTS` 替换和缺省追加。坏文件跳过。文件命令按 `PROMPT` 发给模型，随后工具调用走现有审批
- [ ] 14.13 `.microcode/skills/<name>/SKILL.md` 注册为 `/<name>`，类型为 `PROMPT`。与内置命令同名时跳过。调用时把 Skill 内容发给模型，用户参数追加在后面。`/skills reload` 清理并重建 Skill 命令。`load_skill` 工具仍可用。本次不做 `fork`
- [ ] 14.14 现有命令和工具快捷方式全部保留。快捷方式继续本地直接执行，并走现有审批。CLI、TUI、网页继续共用同一套本地命令入口。网页 `/exit`、`/quit` 只关闭当前会话视图
- [ ] 14.15 CLI `--once`、TUI、网页对同一条本地命令给出同类结果
- [ ] 14.16 全量 `pytest` 通过

## 本次范围摘要

要做：

- 新增 `microcode/commands/`，补上类型、别名、用法、缺参提示、隐藏标记和冲突检查
- 统一解析；单独 `/` 列出命令；未知命令提示 `/help`；`/help <cmd>`
- 别名 `/h`、`/?`、`/s`、`/c`、`/p`；`/quit` 作为 `/exit` 的别名
- 补全匹配别名，最多 8 条；网页同样限制 8 条
- `/status` 补工具数；`/compact` 继续按规格 07 强制压缩
- `/clear`、`/session list|resume|new|delete`，并保留 `/sessions`
- `/plan` 带任务文本、保留 `/plan on|off|approve|reject`、增加 `/do`
- `/review`、文件命令和 Skill 命令走 `PROMPT`，随后工具调用走现有审批
- `/skills info|reload`；`reload` 时重建 Skill 命令。`/memory`、`/permissions`、`/mode`、`/mcp`、`/rewind` 保持现有语义
- 文件命令目录用 `~/.microcode/commands/` 和 `.microcode/commands/`
- Skill 扫描 `.microcode/skills/<name>/SKILL.md`，注册为 `/<name>`；同名内置命令优先。保留 `load_skill` 工具
- 保留现有命令、工具快捷方式和三端入口

不做：

- 一个内置命令一个 handler 文件
- `/compact` 在 token 低于 5000 时跳过
- `/memory` 改成 `list|clear|edit`，`/permissions` 改名为 `/permission`
- Skill 的 `fork` 后台执行
- 把工具快捷方式改成 PROMPT 命令
