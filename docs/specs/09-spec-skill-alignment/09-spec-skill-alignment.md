# 09-spec-skill-alignment.md

## Introduction/Overview

MicroCode 现在只从项目 `.microcode/skills/<name>/SKILL.md` 加载 Skill。说明取正文第一个非标题行，不解析 frontmatter，也没有用户级目录。系统提示词会列出 Skill 目录，模型可用 `load_skill` 读取全文。规格 08 又把每个 Skill 注册成 `/<name>`，调用时把正文发给模型，用户参数追加在后面。对照文档要求独立 Skill 模块、两级加载、两种定义格式、`inline` / `fork`、`$ARGUMENTS`、按需激活和热重载。本功能按已确认的对照清单和两轮澄清问题，把技能系统对齐到文档，同时保留 `load_skill`、`/skills`、`/<name>`、重名优先级、截断、禁写、压缩恢复和三端入口。规格 08 里“Skill 一律走 `PROMPT`、本次不做 `fork`”的约定，由本规格取代。

## Goals

- 新增独立 `microcode/skills/`，提供解析、加载和执行。`SkillDef` 包含名称、说明、正文、模式、模型、上下文、来源路径和目录标记。
- 扫描用户级和项目级 Skill 目录，项目级同名覆盖用户级。支持 `skill.yaml` + `prompt.md`、带 frontmatter 的 `SKILL.md`，以及 Skill 目录下带 frontmatter 的单个 `.md`。
- `/<name>` 按 `mode` 执行：`inline` 把替换参数后的 SOP 作为配对的工具结果写入当前对话，再让主模型继续；`fork` 在独立上下文中执行，只把最终文本作为助手回复交回主对话。
- `load_skill` 继续按需返回原文。系统提示词继续只注入名称和说明。激活过的 Skill 可在 `/skills` 中看到，压缩后也能恢复。
- 修改 Skill 文件后，下一次 `/<name>` 或 `load_skill` 使用新内容。解析失败时回退上一次成功版本。
- CLI、TUI、网页，以及图路径和 loop 路径，对同一套 Skill 给出同类结果。

## User Stories

- **作为编写 Skill 的人**，我想把技能放在项目目录或用户目录，并用 `SKILL.md` 或 `skill.yaml` + `prompt.md` 定义，这样同一套技能可以跨项目复用。
- **作为使用 `/commit` 这类 Skill 的人**，我想让 SOP 进入当前对话，并让模型看到前面已经做过的修改，这样提交范围不会脱离刚才的上下文。
- **作为使用 `/review` 这类 Skill 的人**，我想让审查在独立上下文中进行，只把报告带回主对话，这样前面的讨论不会左右审查结论。
- **作为使用 MicroCode 改代码的人**，我想继续用 `load_skill`、`/skills` 和 `/<name>`，并在改完 Skill 文件后立刻用到新内容，这样不必重启，也不必先记住 reload。
- **作为维护 MicroCode 的工程师**，我想保留权限审批、plan-only、压缩恢复和三端入口，这样这次只改技能系统，不重做已验收子系统。

## Demoable Units of Work

### Unit 1: 模块、定义格式和两级加载

**Purpose:** 把 Skill 收进独立模块。按约定目录和格式加载，坏文件跳过，项目级覆盖用户级。

**Functional Requirements:**

- 系统应新增 `microcode/skills/`，至少拆出解析、加载和执行。现有 `microcode/workspace/skills.py` 的发现和读取改由该模块提供。命令注册、系统提示词、`load_skill` 和 `/skills` 都改接到新模块。
- `SkillDef` 应包含 `name`、`description`、`prompt_body`、`mode`、`model`、`context`、`source_path`、`is_directory`。`mode` 默认为 `inline`，合法值为 `inline` 和 `fork`。`context` 默认为 `full`，合法值为 `full`、`recent`、`none`。`model` 应被解析并保存，但执行时不覆盖主循环模型，也不为 `fork` 另建模型。
- 系统应扫描项目级 `<cwd>/.microcode/skills/` 和用户级 Skill 目录。用户级目录默认是家目录下的 `.microcode/skills/`；若设置了 `MICROCODE_HOME`，则使用 `$MICROCODE_HOME/skills/`。同名时保留项目级，跳过用户级。
- 扫描只看 Skill 目录的直接子项。子目录按目录型 Skill 处理：优先 `skill.yaml` + 同目录 `prompt.md`，否则读取 `SKILL.md`。目录下的单个 `.md` 按单文件 Skill 处理。项目根目录或其他非 Skill 目录中的 Markdown，例如仓库根目录的 `README.md`，不得被识别为 Skill。
- `skill.yaml` 缺少 `name` 时使用目录名。缺少 `description` 时，使用 `prompt.md` 正文第一行非空非标题行。`skill.yaml` + `prompt.md` 不要求再写 `SKILL.md`。
- `SKILL.md` 和目录下的单个 `.md` 必须带 YAML frontmatter。缺少或无法解析 frontmatter 时跳过该文件并给出提示。frontmatter 应读取 `name`、`description`、`mode`、`model`、`context`。单文件缺少 `name` 时，使用去掉后缀的文件名。
- Skill 名称只能是小写字母、数字和连字符。名称不合法时跳过并提示。解析后的路径必须仍位于对应的 Skill 根目录内。
- `mode` 不是 `inline` 或 `fork` 时，回退为 `inline`，不因这个字段写错就丢掉整个 Skill。`context` 非法时回退为 `full`。
- 目录型 Skill 应标记 `is_directory`。本次不把 `references/` 或其他辅助文件自动拼进 SOP。
- 单个 Skill 解析失败时跳过并提示，其他 Skill 继续加载。目录不存在时视为没有 Skill。
- Skill 正文超过 32,000 字符时继续截断。
- 加载器应按名称缓存上一次成功解析的结果。按名称获取时从 `source_path` 重新读取。重新解析失败时，返回缓存中上一次成功版本。

**Proof Artifacts:**

- Test: 项目级同名 Skill 覆盖用户级。用户目录在设置 `MICROCODE_HOME` 时走 `$MICROCODE_HOME/skills/`。
- Test: `skill.yaml` + `prompt.md`、带 frontmatter 的 `SKILL.md`、带 frontmatter 的单个 `.md` 都能加载。缺少 frontmatter 的 `SKILL.md` 或单个 `.md` 被跳过。
- Test: 仓库根目录的 `README.md` 不会被当成 Skill。非法名称被跳过。非法 `mode` 回退为 `inline`。
- Test: 一个坏 Skill 不影响其他 Skill 加载。正文超过 32,000 字符会被截断。
- Test: 修改 Skill 正文后再次按名称获取，得到新内容。随后把文件改坏，仍返回上一次成功版本。

### Unit 2: 目录注入、`load_skill`、激活状态和 `/skills`

**Purpose:** 系统提示词只放轻量目录。完整 SOP 按需进入对话。用户能看到磁盘上的 Skill 和已经激活的 Skill。

**Functional Requirements:**

- 系统提示词应继续注入当前可用 Skill 的名称和说明，并提示匹配时先调用 `load_skill`。目录应包含项目级和用户级 Skill，项目级同名优先。
- `load_skill` 应保留现有工具名和返回格式。它只读，不走写文件或跑命令审批。调用时从磁盘重读，返回原文，不做 `$ARGUMENTS` 替换。成功后记录该 Skill 为已激活。
- `load_skill` 遇到未知名称时，应列出当前可用 Skill 名称。
- `/skills` 无参数时继续列出磁盘上的 Skill。若当前会话已有激活 Skill，应再增加一段「已激活」。没有激活时可以省略这一段。
- `/skills info <name>` 继续显示名称、说明和路径。`/skills reload` 继续重新扫描，并清理、重建 Skill 命令。
- 规格 07 的压缩恢复应带回已加载或已激活的 Skill 内容。通过 `/<name>` 激活的 Skill 也纳入恢复。
- 内置写文件工具继续不能改写项目 `.microcode/skills/`。

**Proof Artifacts:**

- Test: 系统提示词包含项目级和用户级 Skill 的名称与说明，并提示 `load_skill`。
- Test: `load_skill` 返回原文；未知名称时列出可用 Skill；成功后 `/skills` 出现「已激活」。
- Test: `/skills`、`/skills info`、`/skills reload` 仍可用。`reload` 后新增的 Skill 出现在列表和命令表中。
- Test: 压缩恢复块包含通过 `load_skill` 或 `/<name>` 激活过的 Skill。

### Unit 3: `inline` 执行和 `/<name>` 分发

**Purpose:** 用户或命令表仍可通过 `/<name>` 调用 Skill。`inline` 把 SOP 送进当前对话，主模型能看到此前上下文。

**Functional Requirements:**

- 启动、`/skills reload`、`/help`、补全和执行斜杠命令前，都应重新扫描 Skill，并注册当前有效的 `/<name>`。与内置命令、工具快捷方式、项目文件命令、用户文件命令同名时跳过，并给出提示。优先级保持规格 08：内置命令、工具快捷方式、项目文件命令、用户文件命令、Skill 命令。
- `/<name>` 执行时应从磁盘重读该 Skill，再按 `mode` 分发。不得继续使用启动时写入命令表的正文快照。
- `inline` 的 `/<name>` 应按下面顺序写入当前会话，然后让主模型继续本轮：
  1. 用户原文 `/<name> ...` 作为 user 消息；
  2. 一条 `load_skill` 的 `assistant_tool_call`；
  3. 替换参数后的 SOP 作为配对的 `tool_result`。
- 参数替换规则：正文含 `$ARGUMENTS` 时替换为用户参数；没有占位符但用户传了参数时，追加 `## User Request`；都没有时原样使用正文。
- `inline` 应记录激活状态。主模型随后调用的工具走现有权限审批。plan-only 下 `inline` 仍可把 SOP 送进当前对话，随后写文件和跑命令继续被 plan-only 拦住。
- `inline` 不再把整段 SOP 存成这一轮的 user 消息。规格 08 中 Skill 命令一律按 `PROMPT` 展开的行为，改为本条分发。
- 模型在普通对话中自行调用 `load_skill` 的路径保持不变：返回原文，记录激活，不做参数替换。

**Proof Artifacts:**

- Test: `/pytest focus on cli` 在 `inline` Skill 下，会话依次出现用户原文、`load_skill` 调用和带参数替换结果的工具结果。
- Test: 正文含 `$ARGUMENTS` 时被替换；无占位符但有参数时出现 `## User Request`。
- Test: 修改 Skill 正文后，不执行 `/skills reload`，下一次 `/<name>` 也使用新内容。
- Test: 名为 `review` 的 Skill 不能覆盖内置 `/review`。名为 `read` 的 Skill 不能覆盖快捷方式 `/read`。
- CLI: 在临时工作区放入一个带 frontmatter 的 `inline` Skill 后，`--mock --once` 执行 `/<name>` 会进入模型回合，且发给模型的消息含配对的工具结果。

### Unit 4: `fork` 执行、plan-only 和三端接入

**Purpose:** `fork` Skill 在独立上下文中执行，主对话只收回最终文本。三端和图路径、loop 路径行为一致。

**Functional Requirements:**

- `fork` 的 `/<name>` 应先写入用户原文 `/<name> ...` 作为 user 消息，再在独立对话中执行。主模型不为这次 `/<name>` 另跑一轮。
- `fork` 应先按同一套规则替换 `$ARGUMENTS`，再把替换后的 SOP 作为子对话的首条用户消息。
- `fork` 应按 `context` 决定带入多少主对话：
  - `none`：不带主对话消息；
  - `recent`：带最近 5 条有正文、且不是工具结果的消息；
  - `full`：把主对话消息各自截到 200 字符后拼成一段摘要，作为一条用户消息带入。
- `fork` 子 Agent 使用与主会话相同的工具，但不能再调用 `task` 或 `explore`。写文件和跑命令走现有审批。plan-only 下 `fork` 改为只读工具，写文件和跑命令继续被拦住。
- `fork` 使用当前主循环模型，不读取 Skill 的 `model` 去切换模型。
- 子 Agent 结束后，系统应把它的最终文本作为这一轮 assistant 消息展示并写入主对话。子对话中的中间工具过程不写入主对话。
- CLI `--once`、TUI、网页对同一条 Skill 斜杠命令应给出同类结果：`inline` 进入当前对话，`fork` 走子 Agent 并展示最终文本。
- 图路径和 loop 路径都应支持新的 Skill 加载、`inline` 和 `fork`。
- 现有权限、取消、超时、MCP 审批和规格 07 压缩不因技能系统改造而放宽或收紧。

**Proof Artifacts:**

- Test: `mode: fork` 且 `context: none` 时，子对话看不到主对话旧消息；主对话最终出现用户原文和子 Agent 的助手回复。
- Test: `context: recent` 只带最近 5 条有效消息。`context: full` 带入的是截断后的摘要，而不是完整原文。
- Test: `fork` 不能调用 `task` 或 `explore`。plan-only 下 `fork` 不能写文件或跑命令。
- Test: 图路径和 loop 路径对同一个 `inline` Skill 都会写入配对的工具结果。
- Test: 网页执行同一条 `inline` 或 `fork` Skill 命令时，会话消息与 CLI 同类。
- CLI: `--mock --once` 执行一个 `fork` Skill 后，能看到助手回复，且不会再为这次命令向主模型要一轮普通回答。

## Non-Goals (Out of Scope)

1. **不继续加载没有 frontmatter 的 `SKILL.md` 或单个 `.md`。**
2. **不按 Skill 的 `model` 覆盖主循环模型，也不为 `fork` 另建模型。**
3. **不把 `load_skill` 改名为 `LoadSkill`。**
4. **不取消 `/<name>` 入口。**
5. **不把 `references/` 自动拼进 SOP。**
6. **不让所有 Skill 斜杠命令继续一律走规格 08 的 `PROMPT`。**
7. **不引入 `.mewcode/` 目录。**
8. **不改网页三栏布局。**

## Design Considerations

- 跳过坏 Skill、未知 `load_skill`、重名跳过和「已激活」分段的具体措辞可以由实现选择，只要用户能看出原因和下一步。
- `/skills info` 是否附带正文可以由实现选择，但名称、说明和路径必须出现。
- `fork` 的步数上限可以由实现选择，但必须能完成一次 Skill 执行，并且不能无限循环。
- 伪造的 `load_skill` 调用 id 可以由实现生成，但必须保证与随后的工具结果配对。
- 用户可见的 `/help` 和命令说明可以继续使用现有英文风格，只要信息完整。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。loop 路径也要接到同一套 Skill 加载和执行。
- 测试继续不联网、不调用真实模型。`inline` 和 `fork` 用 `--mock` 或脚本模型证明。
- 用户级目录继续用 `MICROCODE_HOME` 指到临时目录。
- 用户可见的 SDD 说明和本规格使用中文。代码标识符、命令和路径保持现有形式。
- 项目已依赖 PyYAML，Skill frontmatter 和 `skill.yaml` 使用现有 YAML 解析，不新增依赖。
- 现有测试和示例若仍使用无 frontmatter 的 `SKILL.md`，实现时一并补上 frontmatter，否则这些 Skill 按新规则不会被加载。

## Technical Considerations

- 解析和加载不绑定某一种执行引擎。命令分发、CLI、TUI、网页负责把 `inline` 或 `fork` 接到现有回合。
- `inline` 写入成对的工具调用和工具结果，是为了满足现有消息格式和规格 07 的压缩配对。SOP 正文放在工具结果里，用户原文留在 user 消息里。
- `fork` 的隔离靠独立对话实现。`context` 只决定带入多少主对话摘要或近况，不把子对话的中间工具过程写回主对话。
- 现有 `task` 子 Agent 可继续保留。`fork` 复用“不能再开子 Agent”和审批传递，但不沿用 `general` 的固定系统提示和 15 步上限。
- `workspace/skills.py` 若暂时保留，只作为兼容入口，实际加载以 `microcode/skills/` 为准。

## Security Considerations

- Skill 加载只读取约定的项目级和用户级 Skill 目录，不得借名称读出这些根目录以外的文件。
- `inline` 和普通 `load_skill` 不能绕过写文件、跑命令和 MCP 的现有审批。
- `fork` 的写文件和跑命令继续走现有审批。plan-only 下 `fork` 只能使用只读工具。
- 用户级 Skill 目录在工作区之外。内置写文件工具继续不能写出工作区，也不能改写项目 `.microcode/skills/`。
- 证明使用临时目录、`--mock` 和本地 pytest，不读取或写入真实密钥。

## Success Metrics

1. **加载可用：** 两级目录和三种格式都能加载；坏文件、非法名称和无 frontmatter 的单文件会被跳过。
2. **按需激活仍在：** 系统提示词只列目录；`load_skill` 返回原文；未知名称会列出可用 Skill。
3. **`inline` 可演示：** `/<name>` 会留下用户原文和配对的 SOP 工具结果，主模型继续当前对话。
4. **`fork` 可演示：** `/<name>` 在独立上下文执行，主对话只增加用户原文和最终助手回复。
5. **热重载成立：** 修改 Skill 后不必重启；解析失败时仍能用上一次成功版本。
6. **三端和双引擎一致：** CLI、TUI、网页，以及图路径和 loop 路径，对同一条 Skill 命令给出同类结果。
7. **旧能力仍在：** `/skills`、重名优先级、截断、禁写、压缩恢复、权限审批和 plan-only 继续工作。

## Open Questions

1. 跳过提示、未知 Skill 列表和「已激活」分段的具体措辞可以由实现选择，只要信息完整。
2. `fork` 的步数上限可以由实现选择，但必须有上限，并且子 Agent 不能再开 `task` 或 `explore`。
3. 伪造的 `load_skill` 调用 id 格式可以由实现选择，只要与工具结果配对，压缩时不会拆散。
