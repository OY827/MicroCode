# 技能系统对照清单

请直接在本文件中勾选。保存后告诉我即可。

对照文档是 [Python源码解析：技能加载与执行模式](https://my.feishu.cn/wiki/OWC4w9lJ5i69ePk9lKLco9w1nJ6)。文档走读 MewCode 的 Skill 系统：多位置加载、两种定义格式、inline / fork、`$ARGUMENTS`、`LoadSkill` 按需激活、系统提示词目录和热重载。下面按文档条目列出，并补上 MicroCode 已有、文档没写的行为。未勾选的项本次不做。

规格 08 已经确认：Skill 走 `PROMPT`；扫描 `.microcode/skills/<name>/SKILL.md`，注册为 `/<name>`；`load_skill` 继续保留；本次不做 `fork`。这份清单只处理技能系统本身，不重开斜杠命令规格。

## 填写结果

已按你的勾选收口。原则选 **(B) 以文档为准**。冲突项按文档改：独立 `skills/` 模块、`SkillDef`、两级目录、两种格式、强制 frontmatter、名称校验、`inline` / `fork`、`$ARGUMENTS`、激活状态和热重载。

同时保留文档没写、但已勾选的现有行为：`load_skill` 工具名、`/skills` / `info` / `reload`、`/<name>` 入口、重名优先级、32,000 字符截断、技能目录禁写、压缩恢复、三端共用。

下面几处按勾选结果收口，不再沿用推荐项：

- `4.4` 未勾选，`4.5` 已勾选。`SKILL.md` 必须带 frontmatter，缺了就跳过。现有无 frontmatter 的 Skill 本次不再加载。
- `6.1` 未勾选，`6.3` 已勾选，`9.3` 已勾选。`/<name>` 保留。`inline` 按文档替换参数、记录激活，并把 SOP 送进当前对话。`fork` 走子 Agent。不再要求所有 Skill 斜杠命令都走规格 08 的 `PROMPT`。
- `2.3` 已勾选，`6.4` 未勾选。解析并保存 `model` 字段，执行时不覆盖主循环模型。
- `5.4` 已勾选。非法 `mode` 回退 `inline`，不因这个字段写错就丢掉整个 Skill。
- `9.4`、`8.5` 未勾选。不取消 `/<name>`，也不把 `load_skill` 改名为 `LoadSkill`。

## 1. 对齐原则

当前 Skill 发现和读取在 `microcode/workspace/skills.py`。系统提示词注入目录，模型通过 `load_skill` 按需加载。用户也可以 `/<name>` 把 Skill 正文发给模型。文档要求独立 `skills/` 包、两级目录、两种格式、inline / fork 和热重载。

- [ ] (A) 保留现有 `load_skill`、`/skills`、`/<name>` `PROMPT` 命令和项目级 `SKILL.md`；只补文档缺口
- [x] (B) 以文档为准。冲突项改成文档写法，包括强制 frontmatter、`fork`、以及只靠 `LoadSkill` 注入 SOP
- [ ] (C) 逐项决定：下面各题分别选择
- [ ] (D) 其他（请说明）

**推荐：** (A)。先补加载格式、用户级目录、参数替换和热重载。规格 08 刚确认的 `PROMPT` 斜杠入口和“不做 `fork`”先保持。

## 2. 模块与核心类型

文档把 Skill 放在 `skills/parser.py`、`loader.py`、`executor.py`，外加 `tools/load_skill.py`。`SkillDef` 含 `name`、`description`、`prompt_body`、`mode`、`model`、`context`、`source_path`、`is_directory`。当前 `LoadedSkill` 只有名称、说明、路径和正文。

- [x] 2.1 新增独立 `microcode/skills/`，拆出解析、加载和执行
- [ ] 2.2 继续放在 `workspace/skills.py` 和现有命令注册里，只补能力
- [x] 2.3 补上 `SkillDef` 字段：`mode`、`model`、`context`、`source_path`、`is_directory`
- [ ] 2.4 本次只补加载和执行需要的字段，不单独建 `skills/` 包
- [ ] 2.5 其他（请说明）

**推荐：** 2.2、2.4。现有文件已经能发现和加载；这次先补格式和热重载，不先搬目录。

## 3. 多位置加载

文档两级搜索：项目级先注册，用户级同名跳过。目录不存在返回空。单个 Skill 解析失败只 warning，不影响其他 Skill。当前只扫 `<cwd>/.microcode/skills/`。文件命令已经用 `~/.microcode/commands/`，若设置了 `MICROCODE_HOME` 则用 `$MICROCODE_HOME/commands/`。

- [x] 3.1 扫描用户级和项目级 Skill 目录，项目级覆盖用户级
- [x] 3.2 用户目录用 `~/.microcode/skills/`；若设置了 `MICROCODE_HOME`，则用 `$MICROCODE_HOME/skills/`
- [x] 3.3 单个 Skill 解析失败时跳过并给出提示，不让整个 Skill 系统失败
- [ ] 3.4 继续只扫项目级 `.microcode/skills/`
- [ ] 3.5 其他（请说明）

**推荐：** 3.1、3.2、3.3。目录跟现有 `.microcode/` 和 `MICROCODE_HOME` 约定走。

## 4. 两种定义格式

文档支持：

1. 目录型：优先 `skill.yaml` + `prompt.md`。`name` 缺失时用目录名，`description` 缺失时用正文第一行非空非标题行。
2. 单文件型：`SKILL.md` 必须带 YAML frontmatter。扫描时也接受目录下的单个 `.md` 文件。
3. `is_directory` 标记带 `references/` 等辅助文件的目录型 Skill。

当前只认 `<name>/SKILL.md`。不解析 frontmatter，说明取第一个非标题行。现有测试和示例 Skill 都没有 frontmatter。

- [x] 4.1 支持目录型 `skill.yaml` + `prompt.md`
- [x] 4.2 支持带 YAML frontmatter 的 `SKILL.md`，读取 `name`、`description`、`mode`、`model`、`context`
- [x] 4.3 扫描目录下的单个 `.md` 文件
- [ ] 4.4 没有 frontmatter 的 `SKILL.md` 继续按现有规则加载，说明仍取第一个非标题行
- [x] 4.5 `SKILL.md` 必须带 frontmatter，缺了就跳过
- [x] 4.6 目录型 Skill 标记 `is_directory`；本次不把 `references/` 自动拼进 SOP
- [ ] 4.7 本次只保留现有 `<name>/SKILL.md`
- [ ] 4.8 其他（请说明）

**推荐：** 4.1、4.2、4.3、4.4、4.6。强制 frontmatter 会让现有无 frontmatter 的 Skill 全部失效。

## 5. 名称与字段校验

文档要求 `name` 只能是小写字母、数字和连字符；`mode` 只能是 `inline` / `fork`。当前目录名原样使用，只拒绝空名、`.`、`..` 和路径分隔符。命令注册时会把名称转成小写。

- [x] 5.1 新加载的 Skill 名称按文档校验：小写字母、数字、连字符
- [x] 5.2 名称不合法时跳过该 Skill 并提示
- [ ] 5.3 继续沿用现有路径安全检查，不额外限制字符集
- [x] 5.4 `mode` 只接受 `inline` / `fork`；非法值跳过或回退 `inline`
- [ ] 5.5 其他（请说明）

**推荐：** 5.1、5.2、5.4。非法 `mode` 回退 `inline`，避免一个字段写错就让整个 Skill 消失。

## 6. 执行模式

文档默认 **inline**：替换参数后 `activate_skill`，完整 SOP 作为 `LoadSkill` 的 tool result 进入对话。**fork** 另起子 Agent，按 `context` 带 `none` / 最近 5 条 / 全文摘要，并可覆盖模型。规格 08 已确认 Skill 斜杠命令一律 `PROMPT`，本次不做 `fork`。

- [ ] 6.1 继续让 `/<name>` 走 `PROMPT`：把 Skill 正文发给模型，随后工具调用走现有审批
- [x] 6.2 增加 `activate_skill` 状态，供 `/skills` 查看和压缩恢复
- [x] 6.3 实现 `fork`：子 Agent 隔离执行，并支持 `context` 的 `none` / `recent` / `full`
- [ ] 6.4 支持单个 Skill 用 `model` 覆盖主循环模型
- [ ] 6.5 继续不做 `fork`，也不做按 Skill 覆盖模型
- [ ] 6.6 其他（请说明）

**推荐：** 6.1、6.2、6.5。`fork` 和按 Skill 换模型会牵动子 Agent、会话和模型适配，规格 08 已经排除。

## 7. 参数传递与 `$ARGUMENTS`

文档三条路径：有 `$ARGUMENTS` 就替换；没有占位符但有参数就追加 `## User Request`；都没有就原样返回。文件命令已经按这个规则做了。当前 Skill 斜杠命令只把参数追加在正文后面，没有标题。

- [x] 7.1 Skill 正文含 `$ARGUMENTS` 时替换为用户参数
- [x] 7.2 没有占位符但用户传了参数时，追加 `## User Request`
- [x] 7.3 `load_skill` 只返回原文；参数替换只发生在 `/<name>` 调用时
- [ ] 7.4 继续把参数直接追加在 Skill 正文后面
- [ ] 7.5 其他（请说明）

**推荐：** 7.1、7.2、7.3。和文件命令用同一套参数规则。`load_skill` 仍返回完整 SOP，由模型自己结合当前任务使用。

## 8. `LoadSkill` 按需激活

文档是两阶段：系统提示词只放 name + description；模型判断需要时再调 `LoadSkill`。`get` 每次从磁盘重读。未知 Skill 时列出可用名称。工具标成只读，不弹权限确认。当前工具名是 `load_skill`。未知名称只返回 `Unknown skill: <name>`。

- [x] 8.1 保留 `load_skill` 工具名和现有返回格式
- [x] 8.2 未知名称时列出当前可用 Skill
- [x] 8.3 `load_skill` 继续只读，不走写文件或跑命令审批
- [x] 8.4 调用 `load_skill` 时记录激活状态
- [ ] 8.5 工具改名为文档里的 `LoadSkill`
- [ ] 8.6 其他（请说明）

**推荐：** 8.1、8.2、8.3、8.4。已有提示词、测试和压缩恢复都认 `load_skill`。

## 9. 上下文生成与 SOP 注入

文档启动时把全部 Skill 的 name + description 写入系统提示词，并提示匹配时调用 `LoadSkill`。完整 SOP 只在工具调用后进入历史。当前系统提示词已有 `## Local skills` 目录。规格 08 额外允许用户直接 `/<name>` 把 SOP 当作用户消息发出去。

- [x] 9.1 系统提示词继续注入 name + description，并提示先 `load_skill`
- [x] 9.2 目录包含项目级和用户级 Skill，项目级同名优先
- [x] 9.3 保留 `/<name>` 作为用户主动调用入口
- [ ] 9.4 完整 SOP 只通过 `load_skill` 进入对话，取消 `/<name>` 斜杠命令
- [ ] 9.5 其他（请说明）

**推荐：** 9.1、9.2、9.3。斜杠入口是规格 08 刚验收的行为。

## 10. 热重载

文档 `SkillLoader.get` 每次从 `source_path` 重读。解析失败则回退 `_cache` 里上一次成功版本。改完 `SKILL.md` 后，下次 `/skill-name` 立即生效。当前 `load_skill` 每次读磁盘；`/<name>` 使用启动或 `/skills reload` 时写入命令表的正文快照。`/help`、补全和执行会重扫文件命令，不重扫 Skill。

- [x] 10.1 `/<name>` 执行时从磁盘重读 Skill 正文，改文件后不必先 `/skills reload`
- [x] 10.2 解析失败时回退上一次成功加载的版本
- [x] 10.3 `/skills reload` 继续清理并重建 Skill 命令
- [x] 10.4 每次 `/help`、补全和执行斜杠命令前也重扫 Skill 命令
- [ ] 10.5 继续只在启动和 `/skills reload` 时刷新 Skill 命令
- [ ] 10.6 其他（请说明）

**推荐：** 10.1、10.2、10.3、10.4。文件命令已经按执行前重扫；Skill 命令应对齐，避免改了正文还发出旧快照。

## 11. 现有行为保留

文档没有写这些行为：`/skills`、`/skills info`、`/skills reload`；Skill 与内置命令、快捷方式、文件命令的重名优先级；正文超过 32,000 字符截断；`.microcode/skills/` 禁止被写文件工具改写；规格 07 压缩后带回最近 `load_skill` 的内容。

- [x] 11.1 `/skills`、`/skills info`、`/skills reload` 保持现有语义
- [x] 11.2 重名优先级继续是：内置命令、工具快捷方式、项目文件命令、用户文件命令、Skill 命令
- [x] 11.3 继续截断超过 32,000 字符的 Skill 正文
- [x] 11.4 继续禁止内置写文件工具改写 `.microcode/skills/`
- [x] 11.5 压缩恢复继续带回已加载的 Skill；若勾选了激活状态，斜杠调用过的 Skill 也纳入恢复
- [x] 11.6 CLI、TUI、网页继续共用同一套 Skill 发现、`load_skill` 和 `/<name>` 展开
- [ ] 11.7 其他（请说明）

**推荐：** 11.1 到 11.6。

## 12. 验收

按已勾选范围验收。未勾选项不作为本次通过条件。下列条目已按勾选结果收口。

- [x] 12.1 存在独立 `microcode/skills/`，拆出解析、加载和执行。`SkillDef` 含 `name`、`description`、`prompt_body`、`mode`、`model`、`context`、`source_path`、`is_directory`
- [x] 12.2 扫描用户级和项目级 Skill 目录。用户目录默认 `~/.microcode/skills/`；若设置了 `MICROCODE_HOME`，则用 `$MICROCODE_HOME/skills/`。项目级同名覆盖用户级
- [x] 12.3 `skill.yaml` + `prompt.md`、带 frontmatter 的 `SKILL.md`、目录下单个 `.md` 都能加载。`SKILL.md` 缺 frontmatter 时跳过并提示。目录型 Skill 标记 `is_directory`，本次不把 `references/` 自动拼进 SOP
- [x] 12.4 名称只接受小写字母、数字和连字符。非法名称、坏文件跳过并提示。单个坏 Skill 不影响其他 Skill。非法 `mode` 回退 `inline`
- [x] 12.5 系统提示词列出当前可用 Skill 的名称和说明，并提示先 `load_skill`。目录包含项目级和用户级，项目级同名优先
- [x] 12.6 `load_skill` 保留现有工具名和返回格式，只读、不走写文件或跑命令审批。调用时从磁盘重读并记录激活状态。未知名称时列出可用 Skill。`load_skill` 返回原文，不做 `$ARGUMENTS` 替换
- [x] 12.7 `/<name>` 仍可调用。`inline` 时替换 `$ARGUMENTS`；没有占位符但有参数则追加 `## User Request`；记录激活状态，并把 SOP 送进当前对话。`fork` 时另起子 Agent，支持 `context` 的 `none` / `recent` / `full`，执行完把结果交回主对话
- [x] 12.8 修改 Skill 正文后，下一次 `/<name>` 或 `load_skill` 使用新内容。解析失败时仍能用上一次成功版本。`/help`、补全和执行斜杠命令前重扫 Skill 命令。`/skills reload` 清理并重建 Skill 命令
- [x] 12.9 `/skills`、`/skills info`、`/skills reload` 仍可用，并能看到已激活 Skill。重名优先级仍是内置命令、工具快捷方式、项目文件命令、用户文件命令、Skill 命令。正文超过 32,000 字符仍截断。内置写文件工具仍不能改写 `.microcode/skills/`
- [x] 12.10 解析并保存 `model` 字段，执行时不覆盖主循环模型。压缩恢复带回已加载或已激活的 Skill
- [x] 12.11 CLI `--once`、TUI、网页对同一条 Skill 斜杠命令给出同类结果：`inline` 送进当前对话，`fork` 走子 Agent
- [x] 12.12 全量 `pytest` 通过

## 本次范围摘要

要做：

- 新增独立 `microcode/skills/`，补上 `SkillDef` 的 `mode`、`model`、`context`、`source_path`、`is_directory`
- 扫描用户级和项目级 Skill 目录，项目级覆盖用户级
- 支持 `skill.yaml` + `prompt.md`、带 frontmatter 的 `SKILL.md`、目录下单个 `.md`
- `SKILL.md` 必须带 frontmatter；缺了就跳过
- 名称按小写字母、数字、连字符校验；坏 Skill 跳过并提示；非法 `mode` 回退 `inline`
- 实现 `inline` 和 `fork`。`fork` 支持 `context` 的 `none` / `recent` / `full`
- `/<name>` 保留。`inline` 做 `$ARGUMENTS` 替换或追加 `## User Request`；`load_skill` 只返回原文
- 增加激活状态，供 `/skills` 查看和压缩恢复
- `/<name>` 和 `load_skill` 从磁盘重读；解析失败回退上次成功版本
- 未知 `load_skill` 列出可用名称
- 保留 `load_skill` 工具名、`/skills`、截断、禁写、重名优先级和三端入口

不做：

- 继续加载没有 frontmatter 的 `SKILL.md`
- 按 Skill 覆盖主循环模型
- 把 `load_skill` 改名为 `LoadSkill`
- 取消 `/<name>` 斜杠命令
- 把 `references/` 自动拼进 SOP
- 所有 Skill 斜杠命令一律走规格 08 的 `PROMPT`
