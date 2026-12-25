# 09 澄清问题第 1 轮 - 技能系统对齐

请直接在本文件中回答下面每一题（勾选一项或多项，或在题目下补充说明）。保存后告诉我即可继续写规格。

对照文档是 [Python源码解析：技能加载与执行模式](https://my.feishu.cn/wiki/OWC4w9lJ5i69ePk9lKLco9w1nJ6)。你已在 `docs/skill-alignment-checklist.md` 确认：以文档为准；新增独立 `skills/` 模块和 `SkillDef`；扫描用户级和项目级目录；支持 `skill.yaml` + `prompt.md`、带 frontmatter 的 `SKILL.md`、目录下单个 `.md`；`SKILL.md` 必须带 frontmatter；名称校验；实现 `inline` 和 `fork`；`$ARGUMENTS`；激活状态；热重载。同时保留 `load_skill`、`/skills`、`/<name>`、重名优先级、截断、禁写、压缩恢复和三端入口。解析 `model` 字段，但不覆盖主循环模型。下面几题是清单没有收口、但会改变规格写法的事项。

## 1. `inline` 的 `/<name>` 写进会话的是哪段文字

规格 08 里，Skill 斜杠命令会把构造后的提示词存成这一轮的 user 消息，主模型接着跑，随后工具调用走现有审批。文档的 `inline` 是替换参数、记录激活，完整 SOP 作为工具结果进入对话。你勾选了保留 `/<name>`，也勾选了激活状态，但没有再要求所有 Skill 都走 `PROMPT`。

- [ ] (A) 继续按规格 08：会话保存替换参数后的 SOP，作为这一轮 user 消息发给主模型。同时记录激活状态
- [x] (B) 按文档：`/<name>` 只记录激活，并把 SOP 作为一条工具结果写入会话，再让主模型继续
- [ ] (C) 会话里两条都留：先记用户输入的 `/<name> ...`，再记构造后的 SOP
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 保住规格 08 刚验收的会话、`/replay` 和压缩行为，也符合「SOP 送进当前对话」。
- `(B)` 更接近文档的 `LoadSkill` 路径，但用户主动输入的 `/<name>` 会变成一条伪造的工具结果。
- `(C)` 最完整，但会重复占用上下文。

## 2. `fork` 子 Agent 能用哪些工具

文档只说 `fork` 另起子 Agent，执行完把文本交回主对话，没有写工具范围。MicroCode 现有 `task` 子 Agent 分只读的 `explore` / `plan`，以及可写的 `general`。`general` 的写文件和跑命令沿用父会话审批。

- [x] (A) `fork` 使用与主会话相同的工具，但不能再开子 Agent。写文件和跑命令走现有审批
- [ ] (B) `fork` 一律只读，只能搜索和读文件
- [ ] (C) `fork` 复用现有 `general` 子 Agent，步数和提示词也沿用 `task`
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` Skill SOP 经常要改代码或跑测试；审批仍在，也不会套娃开子 Agent。
- `(B)` 最安全，但很多 Skill 会做不完。
- `(C)` 实现最快，但 `general` 的系统提示和 15 步上限不是为 Skill SOP 准备的。

## 3. `fork` 的结果怎样回到主对话

文档说子 Agent 把收集到的文本返回给主对话。没有写要不要再交给主模型总结，也没有写会话里保存什么。

- [x] (A) 把子 Agent 的最终文本作为这一轮的助手回复直接展示并写入会话。主模型不再为这次 `/<name>` 另跑一轮
- [ ] (B) 把子 Agent 的最终文本作为 user 或工具结果交给主模型，由主模型再回复用户
- [ ] (C) 会话里同时保存子 Agent 全文和主模型的总结
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 对得上「隔离执行，把结果交回主对话」，也少一次模型调用。
- `(B)` 用户能看到主模型口吻的总结，但 `fork` 的隔离意义变弱，也更慢。
- `(C)` 历史最完整，但展示和压缩都要处理两份文本。

## 4. `/skills` 怎样同时列出磁盘 Skill 和已激活 Skill

当前 `/skills` 列出磁盘上的 Skill。文档里 `/skills` 用来查看已激活 Skill。你勾选了保持现有 `/skills` / `info` / `reload`，也勾选了能看到已激活 Skill。

- [x] (A) `/skills` 仍列出磁盘 Skill；另外增加一段「已激活」。没有激活时这段可以省略
- [ ] (B) `/skills` 改成只显示已激活 Skill。磁盘列表改到 `/skills list`
- [ ] (C) `/skills` 保持只列磁盘 Skill。已激活列表用 `/skills active`
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 现有 `/skills` 习惯还在，也能看到激活状态。
- `(B)` 更接近文档，但会改掉已经验收的 `/skills` 输出。
- `(C)` 语义最清楚，但要多记一个子命令。

## 5. 目录下单个 `.md` 要不要强制 frontmatter

你勾选了 `SKILL.md` 必须带 frontmatter。文档扫描时也接受目录下的单个 `.md`，并用同一套 `parse_skill_file`，缺 frontmatter 会解析失败。`skill.yaml` + `prompt.md` 的元数据在 YAML 里，不依赖 `SKILL.md`。

- [x] (A) 单个 `.md` 也必须带 frontmatter，缺了就跳过。`skill.yaml` + `prompt.md` 不要求再写 `SKILL.md`
- [ ] (B) 单个 `.md` 可以没有 frontmatter，名称用文件名，说明用正文第一行
- [ ] (C) 本次不扫描单个 `.md`，只做目录型两种格式
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 和已勾选的强制 frontmatter、以及文档的单文件解析一致。
- `(B)` 对随手丢进去的 Markdown 更宽容，但和 `4.5` 不一致。
- `(C)` 范围更小，但和已勾选的 `4.3` 冲突。

## 6. plan-only 下怎样执行 Skill

规格 02 的 plan-only 会拦截非只读工具。`inline` 的 `/<name>` 会把 SOP 发给主模型，随后写操作仍被拦住。`fork` 若按第 2 题使用可写工具，就会在计划阶段改仓库。

- [x] (A) plan-only 下 `inline` 仍可把 SOP 发给主模型；`fork` 改成只读工具。写文件和跑命令继续被 plan-only 拦住
- [ ] (B) plan-only 下允许 `inline`，直接拒绝 `fork`
- [ ] (C) plan-only 下 `inline` 和 `fork` 都按非计划模式执行
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 计划阶段仍能阅读和遵循 Skill，又不会在批准前改仓库。
- `(B)` 更严，但用户在计划阶段无法跑 `fork` Skill。
- `(C)` 会打破规格 02 已验收的 plan-only。

## 7. 图路径和 loop 路径做到哪一边

当前默认引擎是 LangGraph。`MICROCODE_AGENT_ENGINE=loop` 仍可走旧循环。`fork` 要跑一轮隔离子对话，`inline` 要改 Skill 命令的分发。

- [x] (A) 图路径和 loop 路径都支持新的 Skill 加载、`inline` 和 `fork`
- [ ] (B) 只改默认图路径。loop 引擎继续用现在的项目级 `SKILL.md` 和 `PROMPT` 行为
- [ ] (C) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` Skill 文件、`load_skill` 和 `/<name>` 是共用入口，两条路径结果应一致。加载和解析本来就不绑引擎。
- `(B)` 改动更小，但切到 loop 后强制 frontmatter、用户级目录和 `fork` 都会消失。
