# 09-tasks-skill-alignment.md

对应规格：`docs/specs/09-spec-skill-alignment/09-spec-skill-alignment.md`

实现时采用以下已记录假设：

- 跳过坏 Skill、未知 `load_skill`、重名跳过和「已激活」分段的具体措辞由实现选择，只要用户能看出原因和下一步。
- `/skills info` 缺少名称时显示用法。输出必须包含名称、说明和路径；可以附带正文。
- `fork` 步数上限固定为 20。子 Agent 不能调用 `task` 或 `explore`。
- 伪造的 `load_skill` 调用 id 使用 `skill-inline-<name>-<序号>`，必须与随后的工具结果配对。
- `microcode/workspace/skills.py` 可留作兼容入口，实际加载以 `microcode/skills/` 为准。
- Skill 命令继续注册到命令表，供 `/help` 和补全使用。分发按 `mode` 走 `inline` 或 `fork`，不再按规格 08 把 SOP 当 `PROMPT` 提示词展开。
- 现有测试和示例里无 frontmatter 的 `SKILL.md` 一并补上 frontmatter。
- 用户级目录：设置了 `MICROCODE_HOME` 时用 `$MICROCODE_HOME/skills/`，否则用 `~/.microcode/skills/`。
- 测试不联网、不调用真实模型。`inline` 和 `fork` 用 `--mock` 或脚本模型证明。
- 网页保持三栏布局。
- 权限、取消、超时、plan-only、MCP 审批和规格 07 压缩保持现有语义。

父任务按依赖排列：先做模块、格式和两级加载，再接目录、`load_skill`、激活和 `/skills`，然后做 `inline` 分发，最后做 `fork`、plan-only 和三端 / 双引擎接入。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；用 pytest 回归；默认图路径；`--mock` 可离线运行；Skill 目前写成项目级 `SKILL.md` 并注册为 `PROMPT` | 与规格 09 冲突：README 仍写 Skill 一律 `PROMPT`，且未写用户级目录、frontmatter 和 `fork`。以规格 09 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；开发依赖为 pytest；已依赖 PyYAML | none |
| `web/package.json` | yes | 网页用 Vite + React；`npm run build` 产出静态文件；`oxlint` 做前端检查 | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏布局；对得上的斜杠行不经过模型；`PROMPT` 命令先构造提示词再进入普通模型回合 | 与规格 09 部分冲突：`inline` Skill 不再把 SOP 当 `PROMPT` 提示词发给模型。以规格 09 为准 |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json` 和 `docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/skills/__init__.py` | 新建：导出解析、加载、执行和目录格式化入口。 |
| `microcode/skills/parser.py` | 新建：`SkillDef`、frontmatter、`skill.yaml`、名称和字段校验、`$ARGUMENTS` 替换。 |
| `microcode/skills/loader.py` | 新建：两级扫描、缓存、热重载和失败回退。 |
| `microcode/skills/executor.py` | 新建：`inline` 消息拼装和 `fork` 子对话执行。 |
| `microcode/workspace/skills.py` | 改为兼容入口，转调新模块。 |
| `microcode/tools/load_skill.py` | 改接新加载器；未知名称列出可用 Skill；成功后记录激活。 |
| `microcode/agent/prompt.py` | 系统提示词目录改用两级发现结果。 |
| `microcode/commands/catalog.py` | Skill 命令重扫、按 `mode` 注册，执行时不依赖正文快照。 |
| `microcode/commands/loader.py` | Skill 参数替换改走新模块；不再把 Skill 当规格 08 的 `PROMPT` 展开。 |
| `microcode/commands/review.py` | `expand_prompt_command` 不再把 Skill 正文扩成 user 提示词。 |
| `microcode/app/repl.py` | `/skills` 增加「已激活」；`/<name>` 按 `inline` / `fork` 分发。 |
| `microcode/app/main.py` | `--once` 和启动扫描改接新模块。 |
| `microcode/agent/graph.py` | 图路径接入 `inline` 消息和 `fork` 子对话。 |
| `microcode/agent/loop.py` | loop 路径接入同一套 Skill 执行。 |
| `microcode/tools/task.py` | `fork` 复用不能再开子 Agent 的工具集，但不沿用 `general` 固定提示。 |
| `microcode/tools/__init__.py` | `fork` 使用主会话工具并排除 `task` / `explore`。 |
| `microcode/context/manager.py` | 压缩恢复纳入 `/<name>` 激活过的 Skill。 |
| `microcode/server/turns.py` | 网页回合走同一套 `inline` / `fork` 分发。 |
| `microcode/server/app.py` | `/api/commands` 继续列出当前 Skill 命令。 |
| `README.md` | 更新 Skill 目录、格式、`inline` / `fork` 和 `load_skill` 说明。 |
| `docs/design.md` | 必要时只改 Skill 不再一律走 `PROMPT` 的那一句。 |
| `tests/test_skills.py` | 加载、格式、热重载、目录、`load_skill`、`/skills`。 |
| `tests/test_command_skills.py` | `inline` / `fork` 分发、重名跳过、热重载。 |
| `tests/test_web_commands.py` | 网页 Skill 命令与 CLI 同类。 |
| `tests/test_context_alignment.py` | 压缩恢复含激活 Skill。 |
| `tests/test_permission_alignment.py` | 技能目录禁写回归；现有无 frontmatter 样例补 frontmatter。 |
| `tests/test_plan_only.py` | plan-only 下 `inline` 可注入、`fork` 只读。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 新增测试放在 `tests/`，与现有 `test_*.py` 命名一致。
- 证明材料只用临时目录、`--mock`、脚本模型和本地 pytest，不写入真实密钥，也不读写真实用户主目录里的 Skill 文件。
- 现有权限、取消、超时、plan-only、MCP 审批和规格 07 压缩测试应继续通过。
- `README.md` 和 `docs/design.md` 里 Skill 一律 `PROMPT` 的句子以规格 09 为准。

## Tasks

### [x] 1.0 建立 Skill 模块、定义格式和两级加载

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_skills.py -q` 通过。项目级同名 Skill 覆盖用户级。设置 `MICROCODE_HOME` 时用户目录走 `$MICROCODE_HOME/skills/`。
- Test: `skill.yaml` + `prompt.md`、带 frontmatter 的 `SKILL.md`、带 frontmatter 的单个 `.md` 都能加载。缺少 frontmatter 的 `SKILL.md` 或单个 `.md` 被跳过。
- Test: 仓库根目录的 `README.md` 不会被当成 Skill。非法名称被跳过。非法 `mode` 回退为 `inline`。
- Test: 一个坏 Skill 不影响其他 Skill 加载。正文超过 32,000 字符会被截断。
- Test: 修改 Skill 正文后再次按名称获取，得到新内容。随后把文件改坏，仍返回上一次成功版本。

#### 1.0 Tasks

- [x] 1.1 新建 `microcode/skills/`，拆出 `parser.py`、`loader.py`、`executor.py`。`SkillDef` 含 `name`、`description`、`prompt_body`、`mode`、`model`、`context`、`source_path`、`is_directory`。`mode` 默认 `inline`，`context` 默认 `full`。`model` 解析并保存，执行时不使用。
- [x] 1.2 实现两级扫描：项目 `<cwd>/.microcode/skills/`，用户目录 `$MICROCODE_HOME/skills/` 或 `~/.microcode/skills/`。同名保留项目级。只看 Skill 目录的直接子项。
- [x] 1.3 目录型优先 `skill.yaml` + `prompt.md`，否则读 `SKILL.md`。`skill.yaml` 缺 `name` 用目录名，缺 `description` 用正文第一行非空非标题行。目录型标记 `is_directory`，不拼接 `references/`。
- [x] 1.4 `SKILL.md` 和单个 `.md` 必须带 frontmatter，读取 `name`、`description`、`mode`、`model`、`context`。缺 frontmatter 或解析失败时跳过并提示。单文件缺 `name` 时用去掉后缀的文件名。
- [x] 1.5 名称只接受小写字母、数字和连字符。路径必须留在对应 Skill 根目录内。非法 `mode` 回退 `inline`，非法 `context` 回退 `full`。正文超过 32,000 字符截断。
- [x] 1.6 加载器按名称缓存成功结果。按名称获取时重读 `source_path`。重读失败时返回上一次成功版本。
- [x] 1.7 把 `microcode/workspace/skills.py` 改成兼容入口。现有无 frontmatter 的测试样例补上 frontmatter。
- [x] 1.8 编写并运行 `tests/test_skills.py` 中任务 1.0 的证明。确认仓库根目录 `README.md` 不会被加载。

### [x] 2.0 接上目录注入、`load_skill`、激活状态和 `/skills`

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_skills.py -q` 通过。系统提示词包含项目级和用户级 Skill 的名称与说明，并提示 `load_skill`。
- Test: `load_skill` 返回原文；未知名称时列出可用 Skill；成功后 `/skills` 出现「已激活」。
- Test: `/skills`、`/skills info`、`/skills reload` 仍可用。`reload` 后新增的 Skill 出现在列表和命令表中。
- Test: 压缩恢复块包含通过 `load_skill` 激活过的 Skill。
- Test: 内置写文件工具仍不能改写项目 `.microcode/skills/`。

#### 2.0 Tasks

- [x] 2.1 系统提示词继续注入名称和说明，并提示先 `load_skill`。目录包含项目级和用户级，项目级同名优先。
- [x] 2.2 `load_skill` 保留现有工具名和返回格式。只读，不走写文件或跑命令审批。调用时从磁盘重读，返回原文，不做 `$ARGUMENTS` 替换。成功后记录激活。
- [x] 2.3 未知名称时列出当前可用 Skill。
- [x] 2.4 `/skills` 继续列出磁盘 Skill；有激活时增加「已激活」一段。`/skills info` 和 `/skills reload` 保持现有语义。
- [x] 2.5 压缩恢复继续带回 `load_skill` 加载过的 Skill。`/<name>` 激活后的恢复放到任务 3.0 和 4.0。
- [x] 2.6 内置写文件工具继续不能改写项目 `.microcode/skills/`。
- [x] 2.7 更新 `microcode/agent/prompt.py`、`microcode/tools/load_skill.py`、`microcode/app/repl.py`、`microcode/context/manager.py` 和相关测试。
- [x] 2.8 运行 `tests/test_skills.py`、`tests/test_context_alignment.py` 和 `tests/test_permission_alignment.py` 中与本任务相关的证明。

### [x] 3.0 实现 `inline` 执行和 `/<name>` 分发

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_command_skills.py -q` 通过。`/pytest focus on cli` 在 `inline` Skill 下，会话依次出现用户原文、`load_skill` 调用和带参数替换结果的工具结果。
- Test: 正文含 `$ARGUMENTS` 时被替换；无占位符但有参数时出现 `## User Request`。
- Test: 修改 Skill 正文后，不执行 `/skills reload`，下一次 `/<name>` 也使用新内容。
- Test: 名为 `review` 的 Skill 不能覆盖内置 `/review`。名为 `read` 的 Skill 不能覆盖快捷方式 `/read`。
- Test: 通过 `/<name>` 激活的 `inline` Skill 会出现在压缩恢复块中。
- CLI: 在临时工作区放入一个带 frontmatter 的 `inline` Skill 后，`--mock --once` 执行 `/<name>` 会进入模型回合，且发给模型的消息含配对的工具结果。证明中不出现真实密钥。

#### 3.0 Tasks

- [x] 3.1 启动、`/skills reload`、`/help`、补全和执行斜杠命令前重扫 Skill 并注册 `/<name>`。重名优先级保持：内置命令、工具快捷方式、项目文件命令、用户文件命令、Skill 命令。
- [x] 3.2 `/<name>` 执行时从磁盘重读，再按 `mode` 分发。不再使用命令表里的正文快照，也不再把 Skill 当 `PROMPT` 展开。
- [x] 3.3 实现 `$ARGUMENTS` 替换：有占位符则替换；无占位符但有参数则追加 `## User Request`；都没有则原样使用。
- [x] 3.4 `inline` 按顺序写入：用户原文 user 消息、`load_skill` 的 `assistant_tool_call`、替换后的 SOP `tool_result`。然后让主模型继续。记录激活。
- [x] 3.5 plan-only 下 `inline` 仍注入 SOP。主模型随后调用的工具走现有审批；写文件和跑命令继续被 plan-only 拦住。
- [x] 3.6 普通对话中的 `load_skill` 仍返回原文，不做参数替换。
- [x] 3.7 更新 `microcode/commands/catalog.py`、`microcode/commands/review.py`、`microcode/app/repl.py`、`microcode/app/main.py` 和 `tests/test_command_skills.py`。
- [x] 3.8 做 `inline` 的 CLI `--mock --once` 证明。

### [x] 4.0 实现 `fork`、plan-only 限制和三端 / 双引擎接入

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_command_skills.py tests/test_web_commands.py -q` 通过。`mode: fork` 且 `context: none` 时，子对话看不到主对话旧消息；主对话最终出现用户原文和子 Agent 的助手回复。
- Test: `context: recent` 只带最近 5 条有效消息。`context: full` 带入的是截断后的摘要，而不是完整原文。
- Test: `fork` 不能调用 `task` 或 `explore`。plan-only 下 `fork` 不能写文件或跑命令。
- Test: 图路径和 loop 路径对同一个 `inline` Skill 都会写入配对的工具结果。
- Test: 网页执行同一条 `inline` 或 `fork` Skill 命令时，会话消息与 CLI 同类。
- Test: `.\.venv\Scripts\python.exe -m pytest -q` 全部通过。
- CLI: `--mock --once` 执行一个 `fork` Skill 后，能看到助手回复，且不会再为这次命令向主模型要一轮普通回答。证明中不出现真实密钥。
- 检查：权限、取消、超时、plan-only、MCP 审批和规格 07 压缩回归仍通过。网页三栏布局保持不变。

#### 4.0 Tasks

- [x] 4.1 `fork` 先写入用户原文 user 消息，再开独立对话。先替换 `$ARGUMENTS`，再把 SOP 作为子对话首条用户消息。主模型不为这次命令另跑一轮。
- [x] 4.2 实现 `context`：`none` 不带主对话；`recent` 带最近 5 条有正文且不是工具结果的消息；`full` 把各条消息截到 200 字符后拼成摘要。
- [x] 4.3 `fork` 使用与主会话相同的工具，排除 `task` 和 `explore`。写文件和跑命令走现有审批。使用当前主循环模型，步数上限 20。
- [x] 4.4 plan-only 下 `fork` 改为只读工具。子 Agent 最终文本作为主对话 assistant 消息。中间工具过程不写入主对话。记录激活，压缩恢复能带回该 Skill。
- [x] 4.5 图路径和 loop 路径都接入 `inline` 和 `fork`。CLI、TUI、网页共用同一套分发。
- [x] 4.6 更新 `README.md` 的 Skill 说明。必要时只改 `docs/design.md` 里 Skill 一律 `PROMPT` 的那一句。
- [x] 4.7 更新网页回合和 `tests/test_web_commands.py`、`tests/test_plan_only.py`。
- [x] 4.8 运行全量 pytest。做 `fork` 的 CLI `--mock --once` 证明。确认权限、取消、超时、plan-only、MCP 审批和压缩回归仍通过。

## 需求到测试对照

| 规格要求 | 任务 | 计划证明 |
| --- | --- | --- |
| 新建 `microcode/skills/`，调用方改接新模块 | 1.1、1.7、2.7 | `tests/test_skills.py` |
| `SkillDef` 字段；`model` 只保存不切换 | 1.1、4.3 | `tests/test_skills.py`、`tests/test_command_skills.py` |
| 两级目录，项目级覆盖用户级，`MICROCODE_HOME` | 1.2 | `tests/test_skills.py` |
| 只扫 Skill 目录直接子项；根目录 `README.md` 不是 Skill | 1.2、1.8 | `tests/test_skills.py` |
| `skill.yaml` + `prompt.md` 默认名和说明 | 1.3 | `tests/test_skills.py` |
| `SKILL.md` 和单个 `.md` 必须带 frontmatter | 1.4 | `tests/test_skills.py` |
| 名称校验和路径不逃出根目录 | 1.5 | `tests/test_skills.py` |
| 非法 `mode` / `context` 回退 | 1.5 | `tests/test_skills.py` |
| `is_directory`，不拼接 `references/` | 1.3 | `tests/test_skills.py` |
| 坏 Skill 跳过并提示；目录不存在视为空 | 1.4、1.8 | `tests/test_skills.py` |
| 正文 32,000 字符截断 | 1.5 | `tests/test_skills.py` |
| 热重载和失败回退缓存 | 1.6 | `tests/test_skills.py` |
| 系统提示词注入两级目录 | 2.1 | `tests/test_skills.py` |
| `load_skill` 原文、只读、重读、记录激活 | 2.2 | `tests/test_skills.py` |
| 未知 `load_skill` 列出可用名称 | 2.3 | `tests/test_skills.py` |
| `/skills` 列出磁盘 Skill 并显示已激活 | 2.4 | `tests/test_skills.py` |
| `/skills info`、`/skills reload` | 2.4 | `tests/test_skills.py` |
| 压缩恢复含 `load_skill` 与 `/<name>` 激活 | 2.5、3.5、4.4 | `tests/test_context_alignment.py`、`tests/test_command_skills.py` |
| 项目技能目录禁写 | 2.6 | `tests/test_permission_alignment.py` |
| 重扫 Skill 命令和重名优先级 | 3.1 | `tests/test_command_skills.py` |
| `/<name>` 执行时重读磁盘 | 3.2 | `tests/test_command_skills.py` |
| `inline` 写入原文、调用和配对工具结果 | 3.4 | `tests/test_command_skills.py`、CLI `--mock --once` |
| `$ARGUMENTS` 与 `## User Request` | 3.3 | `tests/test_command_skills.py` |
| `inline` 激活、审批和 plan-only | 3.4、3.5 | `tests/test_command_skills.py`、`tests/test_plan_only.py` |
| `inline` 不再把 SOP 存成 user 消息 | 3.2、3.4 | `tests/test_command_skills.py` |
| 普通 `load_skill` 仍返回原文 | 3.6 | `tests/test_skills.py` |
| `fork` 留下原文，主模型不再跑一轮 | 4.1 | `tests/test_command_skills.py`、CLI `--mock --once` |
| `fork` 替换参数后作为子对话首条消息 | 4.1 | `tests/test_command_skills.py` |
| `context` 的 `none` / `recent` / `full` | 4.2 | `tests/test_command_skills.py` |
| `fork` 工具集、审批和 plan-only 只读 | 4.3、4.4 | `tests/test_command_skills.py`、`tests/test_plan_only.py` |
| `fork` 使用当前主循环模型 | 4.3 | `tests/test_command_skills.py` |
| `fork` 只把最终文本写回主对话 | 4.4 | `tests/test_command_skills.py` |
| CLI、TUI、网页同类结果 | 4.5 | `tests/test_web_commands.py` |
| 图路径和 loop 路径都支持 | 4.5 | `tests/test_command_skills.py` |
| 权限、取消、超时、MCP、压缩不放宽 | 4.8 | 全量 pytest |
