# 记忆与会话持久化对照清单（基线：SPEC.md）

> 说明：飞书两篇文档在未登录状态下读不到正文，本轮不再使用 `MiniCode-Python` 或本地 `memory_theory.md` 作为基线，改用仓库根目录的 `SPEC.md`（“项目记忆与会话持久化 Spec”）逐条对照 MicroCode 当前实现。下文条目编号（G / F / N / AC）均来自 `SPEC.md`。
>
> 命名差异：`SPEC.md` 使用 `mewcode`、`.mewcode/`、`MEWCODE.md`、`SessionState`、`prompt.Module` 等名称；MicroCode 现有代码使用 `.microcode/`、纯字符串拼装的系统提示、`ScreenState`、`SessionStore`。下表先按 `SPEC.md` 原文列差距，是否改名 / 适配以及如何处理与现有能力的冲突，见第五节待澄清问题。
>
> 已收口（2026-12-28）：会话继续使用 SQLite（勾选 4.5），其余项目指令 / 恢复 / 清理 / 自动笔记 / 提示集成全部按 `SPEC.md` 对齐，JSONL 专属条款改写为 SQLite 等价条款。5 个关键点已由用户勾选确认：1A（MicroCode 命名）、2A（旧记忆系统全量替换）、3A（单库 + 先 FULL）、4A（旧数据不迁移）、5A（新增 `/resume` 并保留旧入口）。正式规格见 `docs/specs/16-spec-memory-alignment/16-spec-memory-alignment.md`，设计见 `docs/memory-system-design.md`。本次只整理文档，不改代码。

## 填写结果

- **会话存储**：使用 SQLite 单库 `<workspace>/.microcode/sessions.sqlite`，WAL + `synchronous=FULL`，逐条提交；详见规格 16。
- **其余范围**：F1–F47、N1–N5、AC1–AC29 全部对齐 `SPEC.md`（SQLite 相关验收按规格 16 的等价条款改写）；向量 / 图谱 / 精排检索与旧 session note 按 2A 退役。
- **拍板结果**：5 题均已勾选，见 `16-questions-1-memory-alignment.md`；后续实现按规格 16、任务 16 与设计文档执行。

## 勾选区

### A. 对齐原则

- [ ] (A) 严格按 `SPEC.md` 原文实现，使用 `mewcode` / `.mewcode/` / `MEWCODE.md` 等命名与目录结构
- [ ] (B) 行为按 `SPEC.md` 实现，命名适配 MicroCode 现有风格（`.microcode/` 等，具体见后面问题 1）
- [ ] (C) 只补其中一部分
- [ ] (D) 其他（请说明）

**推荐：** (B) 或 (A) 先二选一，推荐 (B) 保持仓库命名一致；选 (C) 的话请在下面逐项勾选。

### B. 待做范围（逐项勾选，未勾选的本次不做）

**第 1 层：项目指令（F1–F8）**

- [ ] F1 三层加载项目指令文件（项目根 / 项目配置 / 用户级，高优先级在前，空行分隔）
- [ ] F2 独占行 `@include <relative_path>` 展开，支持递归；非独占行保持原文
- [ ] F3 嵌套深度上限 5 层，超限保留原文并追加深度警告注释
- [ ] F4 环路检测（同一绝对路径只加载一次），命中追加环路警告注释
- [ ] F5 路径逃逸检测（项目级根边界 `<project_root>`，用户级根边界 `~/.mewcode/`），越界追加范围警告注释
- [ ] F6 缺失文件静默跳过；空文件产出空内容；二进制文件（前 512 字节含 `\x00`）跳过并追加警告
- [ ] F7 注入系统提示 `custom-instructions` 模块槽位（priority 80），`build_system_prompt` 接受指令文本和记忆文本两个参数
- [ ] F8 启动时加载一次并缓存，进程生命周期内不变

**第 2 层：会话存档 JSONL（F9–F16）**

- [ ] F9 session ID 改为 `YYYYMMDD-HHMMSS-xxxx`（本地时间 + 4 位随机十六进制），同时用于工具结果目录和 JSONL 存档
- [ ] F10 `SessionContext.session_dir`、`spill_dir = session_dir/tool-results`、`conversation.jsonl` 路径
- [ ] F11 每条消息一行 JSON（`role / content / tool_calls / tool_results / ts`，首条消息带 `model`）
- [ ] F12 压缩后先追加 `{"type":"compact","ts":...}` 标记行，再追加压缩后消息；恢复从最后一个标记之后开始
- [ ] F13 `Conversation` 消息追加动作通过回调触发写入
- [ ] F14 只追加写不重写，崩溃最多丢最后一行
- [ ] F15 `session.Writer` 持文件句柄和锁，每次 append 后 `flush()` + `fsync()`
- [ ] F16 `Writer.close()` 和 `__enter__ / __exit__`

**第 3 层：会话恢复（F17–F24）**

- [ ] F17 TUI 新增 `/resume` 内置命令，仅空闲状态可用
- [ ] F18 扫描 `sessions/` 下含 `conversation.jsonl` 的会话目录，按最后修改时间倒序
- [ ] F19 会话列表 UI：上下键导航、输入搜索过滤、Enter 选择、Esc 取消，新增 `RESUMING` 状态
- [ ] F20 列表项展示标题（首条 user 消息截断 50 字符）、相对时间、模型标签、文件大小
- [ ] F21 恢复流程：从最后 compact 标记后读取、跳过坏行、截断末尾孤立 `tool_calls`、token 超限先压缩、超 6 小时追加暂停提醒
- [ ] F22 恢复后重建会话、重新以追加模式打开 `Writer`、替换 `SessionContext`，后续消息追加到同一 JSONL
- [ ] F23 恢复中显示加载提示，完成后显示“已恢复会话 `<id>`，共 `<N>` 条消息”
- [ ] F24 原来的新会话 JSONL 保留在磁盘，不删除

**会话清理（F25–F26）**

- [ ] F25 启动时删除 session ID 时间戳超过 30 天的会话目录（含 JSONL 与 tool-results）
- [ ] F26 清理在后台 asynchronous task 执行，不阻塞启动；单个目录失败跳过

**第 4 层：自动笔记（F27–F42）**

- [ ] F27 四类笔记：`user_preference / correction_feedback / project_knowledge / reference_material`
- [ ] F28 每条笔记独立 Markdown 文件 + YAML frontmatter（`type / title / created / updated`）
- [ ] F29 两级存放：项目级 `.mewcode/memory/`、用户级 `~/.mewcode/memory/`，由 LLM 判断级别
- [ ] F30 每级 `MEMORY.md` 索引格式 `- [<type>] <title> — <一句话描述>`，不超过 200 行 / 25KB，超出由 LLM 合并或淘汰
- [ ] F31 笔记文件名 `<type>_<short_slug>.md`，slug 全小写、下划线分隔
- [ ] F32 启动时和每次笔记更新后读取两级索引（项目级在前、用户级在后），注入 `long-term-memory` 模块槽位（priority 100）
- [ ] F33 注入索引纯文本而非笔记全文，详情由模型用文件读取工具读取
- [ ] F34 拼接超过 25KB 截断到 25KB 并追加 `(index truncated)` 标注
- [ ] F35 `Agent.run` 结束后自动触发记忆更新：每 5 轮或用户消息含“记住 / 记忆 / 别忘 / remember / memo”
- [ ] F36 更新在独立 asyncio task 中异步执行，不阻塞下一次输入
- [ ] F37 更新输入为本轮最近消息 + 两级现有索引，发给当前会话同一 provider
- [ ] F38 更新请求不传工具定义，不允许调用工具
- [ ] F39 LLM 返回 JSON 数组 `create / update / delete` 操作；空数组表示无需更新
- [ ] F40 执行 create / update / delete：独立文件、frontmatter、`MEMORY.md` 索引行同步增删改
- [ ] F41 去重完全交给 LLM（更新请求包含完整索引）
- [ ] F42 更新失败静默记日志、不影响主会话、不重试

**集成与生命周期（F43–F47）**

- [ ] F43 `build_system_prompt(instructions, memory)` 参数化，非空分别填入 `custom-instructions`（80）和 `long-term-memory`（100）
- [ ] F44 `Conversation` 构造接受可选 `on_append` / `on_replace` 回调；未设置时行为不变
- [ ] F45 启动流程：加载项目指令 → 初始化记忆管理器并加载索引 → 后台启动会话清理 → 传入 TUI 组装提示
- [ ] F46 `/resume` 与 Agent 主循环互斥：`RESUMING` 期间不允许 run；run 期间 `/resume` 返回“请等待当前任务完成”
- [ ] F47 记忆更新与 `/compact` 可并发：更新只读 conversation 快照、只写 memory 目录

**非功能与验收**

- [ ] N1 性能要求（指令加载 ≤200ms、JSONL append ≤10ms、50 个会话列表 ≤500ms）
- [ ] N2 并发安全（Writer append 无竞态、memory 写操作用锁保护）
- [ ] N3 向后兼容（无指令文件 / 无 memory 目录 / 旧格式 session ID 不影响启动和列表）
- [ ] N4 核心逻辑可脱离 provider 单测，更新 LLM 可 mock
- [ ] N5 错误隔离（指令降级为空、JSONL 写失败不中断、更新失败静默、恢复单点错误降级）
- [ ] AC1–AC29 全部验收标准纳入规格（详细对应见第八节）
- [ ] 只补差距，不动 `SPEC.md` 列出的非目标能力（向量数据库 / 笔记全文搜索 / 自动恢复最近会话 / 会话合并 / 指令热更新 / 团队记忆同步 / 清理旧格式 ID）

### C. 需要你拍板的问题

**1. 命名适配**

- [ ] 1.1 严格按 `SPEC.md` 原文命名（`MEWCODE.md`、`.mewcode/`、`SessionState`、`prompt.Module`）
- [ ] 1.2 沿用 MicroCode 现有命名（`.microcode/`、`INIT.md` 等），行为对齐 SPEC
- [ ] 1.3 其他（请说明）

**2. 现有检索能力去留**（SPEC 明确不做向量数据库 / RAG / 笔记全文搜索，注入索引而非全文；MicroCode 已有 BM25 / 稀疏 / 稠密 / 图谱 / 精排）

- [ ] 2.1 按 SPEC 收敛：注入只注入索引，保留 `/memory search` 作为手动检索入口
- [ ] 2.2 按 SPEC 收敛：去掉检索注入与 `/memory search`，只保留索引直注
- [ ] 2.3 保留现有检索，只补 SPEC 的指令 / JSONL / `/resume` / 清理等差异
- [ ] 2.4 其他（请说明）

**3. 记忆存储结构**（SPEC 是项目 + 用户两级独立 md + frontmatter + 索引；MicroCode 是三 scope + JSON 条目 + 冷热分层）

- [ ] 3.1 按 SPEC 新建两级独立 md 存储并替换现有实现
- [ ] 3.2 保留现有 `memory.json` + 分层，在其上兼容支持独立 md / 索引格式
- [ ] 3.3 两套并存（新 SPEC 笔记与现有项目记忆各自独立）
- [ ] 3.4 其他（请说明）

**4. 会话存储迁移**（SPEC 要 `sessions/<id>/conversation.jsonl` 追加写 + Writer + compact 标记 + 30 天清理；现有 `.microcode/sessions/<id>.json` 快照与 `.microcode/graph.sqlite` 线程库）

- [ ] 4.1 替换为 `sessions/<id>/conversation.jsonl`，现有 JSON 会话视为旧格式保留不删（符合 N3）
- [ ] 4.2 替换为 JSONL 并迁移现有 JSON 会话
- [ ] 4.3 JSONL 与现有 JSON 并存，JSONL 只负责新会话
- [ ] 4.4 其他（请说明）
- [x] 4.5 会话继续使用 SQLite：新建会话数据库（`sessions` + `messages` 表）实现逐条消息追加、compact 事件、恢复、列表和 30 天清理；工具结果仍在会话目录；现有 JSON 会话按旧格式保留。JSONL 专属验收改为 SQLite 等价断言（详见「附：会话继续使用 SQLite 的可行性」）

**5. `/resume` 入口形态**

- [ ] 5.1 新增独立 TUI `/resume` 命令（带 `OptionList` 选择器、搜索过滤、`RESUMING` 状态）
- [ ] 5.2 扩展现有 `/session` 命令族，让 `/session` 支持交互选择
- [ ] 5.3 两者都保留，保留 CLI `--resume [id]`
- [ ] 5.4 其他（请说明）

**6. 自动笔记更新与现有记忆的关系**

- [ ] 6.1 按 F35–F42 完整实现 LLM 异步抽取，替换现有 session note / `/init` / `/memory add` 写入路径
- [ ] 6.2 完整实现自动笔记，但保留现有 session note、`/init`、`/memory add`
- [ ] 6.3 只做自动笔记的存储 / 注入，不做 LLM 自动提取
- [ ] 6.4 其他（请说明）

**7. 提示模块化**

- [ ] 7.1 引入 `prompt.Module` + priority 槽位（`custom-instructions` 80 / `long-term-memory` 100），替换当前 `build_system_prompt` 拼接
- [ ] 7.2 只新增参数和槽位内容拼接，不引入 `Module` 框架
- [ ] 7.3 保持现有 `build_system_prompt` 签名和拼接方式，仅调整注入内容
- [ ] 7.4 其他（请说明）

**8. 待做范围**

- [ ] 8.1 全部实现（F1–F47、N1–N5、AC1–AC29）
- [ ] 8.2 只做上面 B 节勾选的项
- [ ] 8.3 分阶段实施（请写明先做哪几层）

## 一、结论速览

| 目标 | SPEC 要求 | MicroCode 现状 | 判定 |
|---|---|---|---|
| G1 | 新会话启动时自动加载项目指令和记忆索引 | 有系统提示注入，但只加载 `.microcode/INIT.md` 与记忆正文（检索或全量），不是 `MEWCODE.md` 三层指令，也不是 `MEMORY.md` 索引 | 部分对应 |
| G2 | 对话历史以 JSONL 追加写盘，崩溃最多丢最后一行 | 每个会话一个 JSON 快照，整文件覆盖写；无追加、无 fsync、无 compact 标记 | 未满足 |
| G3 | `/resume` 从历史列表中选择恢复，上下键 + 搜索过滤 | 有 CLI `--resume [id]` 与 `/session list|resume <index|id>`，纯文本列表，无交互选择 / 搜索 / 相对时间 / 模型 / 大小 | 部分对应 |
| G4 | 每轮自然停下后自动提取值得记住的信息并分类存储 | 无 LLM 自动提取；只有手工 `/memory add`、`/init` 一行摘要、退出时一行式 session note | 未实现 |
| G5 | 项目指令支持 `@include`，有深度限制和环路检测 | 项目指令文件本身不存在；`agents/parser.py` 的 `@include` 只服务 subagent 定义 | 未实现 |
| G6 | 对主循环影响最小，指令 / 记忆注入发生在请求组装阶段，笔记更新异步不阻塞 | 注入在每回合 `build_system_prompt` 时完成；无异步笔记更新；会话快照在回合结束时同步落盘 | 部分对应 |
| G7 | 启动时自动清理 30 天以上过期会话 | 无任何会话清理逻辑（只有 worktree 清理） | 未实现 |
| G8 | session ID 统一为 `YYYYMMDD-HHMMSS-xxxx`，覆盖工具结果目录与 JSONL | session ID 为 `YYYYMMDD-HHMMSS`（同秒冲突加 `-2`），缺 4 位随机十六进制；工具结果不在会话目录下 | 部分对应 |

## 二、MicroCode 当前相关实现

- **系统提示装配**：`microcode/agent/prompt.py:10-47` 的 `build_system_prompt(base, cwd, *, query=None, memory=None, tools=None)` 依次拼接 `base`、`ProjectMemory.inject()` 的 `## Project memory` 段、`.microcode/INIT.md`（`# Workspace init`）、skill 目录、未发现 MCP 工具列表、`COMPACT_HINT`。没有 `custom-instructions` / `long-term-memory` 模块槽位和优先级，也没有 `MEWCODE.md` 三层加载。
- **项目指令 / 工作区说明**：`microcode/workspace/init.py:10-11, 121-140` 只读写 `<workspace>/.microcode/INIT.md`（`/init` 生成），上限 4000 字符，超出追加 `... (init truncated)`；每次 `build_system_prompt` 都会重新读取，没有进程级缓存。
- **会话存储**：`microcode/session/store.py` 使用 `<workspace>/.microcode/sessions/<session_id>.json` 每会话一个完整 JSON 快照，含 `messages / checkpoint / checkpoints / undone / model_name / usage / plan` 等字段；`_new_id()` 为 UTC 时间 `%Y%m%d-%H%M%S`（`store.py:22-27`），同秒冲突用 `-2`、`-3` 后缀（`store.py:136-145`）；`save()` 用 `target.write_text` 覆盖写并写 `latest` 指针（`store.py:153-162`）；`load()` 整文件 `json.loads`（`store.py:170-180`）。
- **会话恢复**：
  - CLI 参数 `--resume [session_id]`（`microcode/app/main.py:177-183, 328-348`）直接恢复指定或最新会话，并用 `.microcode/graph.sqlite` 中 LangGraph 线程消息覆盖 `session.messages`（`main.py:335-339`）。
  - `/session` 命令族（`microcode/app/repl.py:200-276`，`microcode/session/switch.py:52-83`）：`/session list` 打印 `index. id turns=.. messages=.. updated_at`；`/session resume <index|id>` 加载 JSON 快照并切换。
  - TUI 没有 `/resume` 命令（`microcode/commands/builtins.py:15` 只有 `/session`），没有 `SessionState.IDLE / RESUMING` 枚举（`microcode/tui/state.py:43-67` 只有 `ScreenState.is_busy`）；运行中回车被直接忽略（`microcode/tui/keys.py:210-211`），不会返回“请等待当前任务完成”。
- **压缩**：`microcode/context/manager.py` 的 Layer 1 / Layer 2 压缩在 `microcode/agent/graph.py:500, 585` 和 `microcode/agent/loop.py:210, 278` 内执行；手动 `/compact` 在 `microcode/app/repl.py:578-594` 执行后调用 `store.save_snapshot(session, current)` 覆盖整个会话 JSON。没有 JSONL 压缩标记行。
- **工具结果落盘**：`microcode/context/manager.py:21, 455-477` 写到工作区级 `.microcode/tool-results/<toolUseId>.txt`，不在会话目录下。`microcode/agent/tape.py:14, 29` 的 `.microcode/turns.jsonl` 是模型决策 / 工具结果审计带，只记裁剪后的摘要，不是对话存档。
- **记忆**：`microcode/memory/store.py` 分 `user / project / local` 三范围（`store.py:43-47, 216-231`），项目级在 `.microcode/MEMORY.md` + `memory.json`，本地级在 `.microcode/memory-local/`，用户级在 `~/.microcode/memory/`（或 `MICROCODE_HOME/memory/`）。每个范围有 200 条上限（`store.py:35`），四层冷热分层（`working / short_term / long_term / archival`）。
  - 分类由关键词规则 `classify_content` 给出 `architecture / testing / configuration / workflow / security / performance / convention / code-pattern / general`（`microcode/memory/vector.py:50-59, 476-489`），不是 `user_preference / correction_feedback / project_knowledge / reference_material`。
  - `MEMORY.md` 由 JSON 条目生成，格式为 `# <Scope> memory` + `## <category>` + `- <内容>`（`store.py:152-180`）；JSON 缺失时会从 Markdown 按 bullet / 段落解析回条目（`store.py:257-270`）。
  - 注入：`relevant_markdown` 在 query 非空且总条数大于 `top_k` 时用 BM25 + 稀疏向量 + 可选 MiniLM + 可选图谱 + 可选 LLM 精排检索，否则按 tier 排序输出全部条目（`store.py:342-428, 463-500`）；上限 `DEFAULT_MAX_CHARS = 8_000`（`store.py:32`），截断标注 `... (memory truncated)`（`store.py:496`），拼接顺序为 `local → project → user`。
  - 写入：手工 `/memory add [user:|project:|local:]`（`repl.py:596-621`）、`/init` 一行摘要（`workspace/init.py:130-142`）、退出时一行式 session note（`microcode/memory/note.py:58-104`）。`finish_session_memory` 只在 `main.py:447`、`repl.py:1128, 1166`、`tui/app.py:824` 调用，网页服务不调用；无定时 / 关键词触发的自动笔记更新。
- **现有测试**：`tests/test_session.py`、`tests/test_session_note.py`、`tests/test_project_init.py`、`tests/test_memory.py`、`tests/test_memory_graph.py`、`tests/test_memory_reranker.py`、`tests/test_vector_memory.py`、`tests/test_web_sessions.py`；没有针对 `SPEC.md` 中 JSONL / Writer / `/resume` 选择列表 / 自动笔记的测试。

## 三、逐条差距

### 1. 第 1 层：项目指令文件（F1–F8，对应 AC1–AC6）

| 编号 | SPEC 要求 | MicroCode 现状 | 差距 |
|---|---|---|---|
| F1 | 按 `<project_root>/MEWCODE.md`、`<project_root>/.mewcode/MEWCODE.md`、`~/.mewcode/MEWCODE.md` 顺序加载，高优先级在前、空行分隔 | 没有 `MEWCODE.md` 加载；只有单层 `<workspace>/.microcode/INIT.md`（`workspace/init.py:10, 121-128`） | 未实现。路径、文件名、三层合并、优先级顺序都不同 |
| F2 | 独占一行的 `@include <relative_path>` 替换为引用文件完整内容，可递归；非独占行保持原文 | `workspace/init.py` 无 `@include`；`agents/parser.py:17, 76-89` 的 `@include` 仅用于 subagent 定义文件，非独占行也会匹配，且不是指令文件，缺失直接抛 `AgentParseError` | 未实现 |
| F3 | 嵌套深度上限 5 层，超限保留原文并追加 `<!-- @include 超过最大嵌套深度，已跳过: <path> -->` | 无 | 未实现 |
| F4 | 同一绝对路径在展开链上只加载一次，环路跳过并追加 `<!-- @include 检测到环路，已跳过: <path> -->` | 无（agents `@include` 也不做 visited 集合与环路检测） | 未实现 |
| F5 | 路径逃逸检测：项目级根边界为 `<project_root>`，用户级为 `~/.mewcode/`；越界跳过并追加 `<!-- @include 路径超出允许范围，已跳过: <path> -->` | 无（agents `@include` 有 `relative_to` 检查但直接抛异常，不是警告注释） | 未实现 |
| F6 | 找不到的文件静默跳过；空文件产出空内容；前 512 字节含 `\x00` 视为二进制跳过并追加警告注释 | `load_init_markdown` 只读 UTF-8（`errors="replace"`），缺失返回空串，无二进制检测，无警告注释，超 4KB 截断并加 `... (init truncated)` | 部分对应，规则不完整 |
| F7 | 指令文本注入系统提示 `custom-instructions` 模块槽位（priority 80）；`build_system_prompt` 接受指令文本和记忆文本两个参数 | `build_system_prompt` 签名是 `base, cwd, *, query, memory, tools`（`prompt.py:10-17`）；INIT.md 追加为普通文本段 `# Workspace init`（`prompt.py:22-23`）；无 `Module` / priority / 槽位概念 | 未实现 |
| F8 | 进程启动时加载一次并缓存到 `prompt.Module.content`，生命周期内不变 | `build_system_prompt` 每次装配系统提示时都调用 `load_init_markdown(cwd)`（`prompt.py:22`；每回合 `repl.py:952-955` 都会调用），实际每次刷新；无缓存 | 与要求相反（逐回合重读） |

### 2. 第 2 层：会话存档 JSONL（F9–F16，对应 AC7–AC10）

| 编号 | SPEC 要求 | MicroCode 现状 | 差距 |
|---|---|---|---|
| F9 | session ID 为 `YYYYMMDD-HHMMSS-xxxx`（本地启动时刻 + 4 位随机十六进制后缀），同时用于工具结果落盘目录和 JSONL 存档 | `_new_id()` 返回 `%Y%m%d-%H%M%S`（取 `datetime.now(timezone.utc)`，`store.py:22-24`），同秒冲突用 `-2`、`-3` 递增后缀（`store.py:136-145`）；只用于会话 JSON 文件名，工具结果仍在工作区 `.microcode/tool-results/` | 部分对应：格式缺 `-xxxx`，时间基准不是本地时间，未用于工具结果目录 |
| F10 | `SessionContext.session_dir = <workspace>/.mewcode/sessions/<session_id>`，`spill_dir = session_dir + "/tool-results"`，存档 `session_dir + "/conversation.jsonl"` | 无 `SessionContext`；会话是 `.microcode/sessions/<id>.json` 单文件（`store.py:131, 133`）；工具结果在 `<workspace>/.microcode/tool-results/<toolUseId>.txt`（`context/manager.py:21, 459-477`） | 未实现 |
| F11 | 每消息一行 JSON：`role`（user/assistant/tool）、`content`、`tool_calls`、`tool_results`、`ts`（Unix 秒）、首条消息 `model` | 存储为整份会话 JSON，`messages` 数组沿用 MicroCode 内部角色 `system / user / assistant / assistant_tool_call / tool_result`（`types.py:6-22`，`session/store.py:306-320`）；无逐消息 `ts`，`model_name` 在会话顶层；字段名与角色都不同 | 未实现 |
| F12 | `replace_messages` 时先追加 `{"type":"compact","ts":<unix_ts>}` 再追加压缩后消息；恢复从最后一个 compact 标记之后开始 | `/compact` 和自动压缩只在内存里替换消息列表；`/compact` 后整份覆盖会话 JSON（`repl.py:578-594`，`store.py:164-168`）；无 compact 标记行，也无“从标记之后恢复”的概念 | 未实现 |
| F13 | `add_user / add_assistant / add_assistant_with_tool_calls / add_tool_results / replace_messages` 每次执行后通过回调追加写入 | 无 `Conversation` 类与回调；消息只在回合结束后随整份 `session.messages` 在 `_finish_user_turn` 保存（`repl.py:1020-1037`），或在命令中显式 `store.save` | 未实现 |
| F14 | 只追加写，不重写已有内容；崩溃最多丢失最后一行不完整的写入 | `store.save` 用 `target.write_text` 整文件覆盖（`store.py:153-162`），无临时文件 + 原子替换，也无追加；写入中崩溃可能丢失整份会话或破坏 JSON | 未满足 |
| F15 | `session.Writer` 持有文件句柄 + `asyncio.Lock` / `threading.Lock`，每次 append 后 `flush()` + `fsync()` | 无 `Writer`，无锁，无 `flush` / `fsync` | 未实现 |
| F16 | 进程退出时 `Writer.close()`，并实现 `__enter__ / __exit__` | 无 `Writer`；会话在每次 save 时开关文件 | 未实现 |

### 3. 第 3 层：会话恢复（F17–F24，对应 AC11–AC18）

| 编号 | SPEC 要求 | MicroCode 现状 | 差距 |
|---|---|---|---|
| F17 | TUI 新增 `/resume` 内置命令，仅 `SessionState.IDLE` 可用 | 无 `/resume` 命令（`commands/builtins.py:6-50`）；只有 CLI `--resume [id]`（`main.py:177-183`）和 `/session resume <index|id>`（`repl.py:227-243`）；TUI 无 `SessionState`，只有 `ScreenState.is_busy`（`tui/state.py:43-67`） | 未实现 |
| F18 | 扫描 `.mewcode/sessions/` 下含 `conversation.jsonl` 的子目录，按最后修改时间倒序 | `SessionStore.list_sessions` 扫描 `.microcode/sessions/*.json`，按文件 mtime 倒序，默认只取 10 条（`store.py:191-201`，`switch.py:52-53`） | 部分对应：扫描对象与目录结构不同，上限不同 |
| F19 | 复用 Textual `OptionList`（或 `SelectionList`）：上下键、输入搜索过滤、Enter 选择、Esc 取消；新增 `SessionState.RESUMING` | 无会话选择界面；`/session list` 是纯文本（`switch.py:56-65`）；TUI 有斜杠命令补全列表，但没有会话选择器、搜索过滤、Esc 取消和 RESUMING 状态 | 未实现 |
| F20 | 列表项展示：首条 user 消息标题截断 50 字符、相对时间、模型标签、`conversation.jsonl` 文件大小 | `format_session_candidates` 只显示序号、id、user 轮数、消息数、ISO `updated_at`（`switch.py:56-65`）；网页 `server/sessions.py:27-43` 有首条 user 标题，但不是 TUI 列表，且没有相对时间 / 模型 / 文件大小 | 未实现 |
| F21 | 恢复流程：从最后 compact 标记后读取；跳过坏行；截断末尾孤立 `tool_calls`；估算 token 超限先压缩；最后消息超过 6 小时追加 `[系统提示] 本会话已暂停 ...` | 整份 JSON `json.loads`，坏文件直接失败（`store.py:170-180`）；无坏行概念；无孤立工具调用截断；恢复时不做 token 估算和压缩；无 6 小时时间跨度提醒 | 未实现 |
| F22 | 恢复后重建 `Conversation`、重开该会话 `Writer`（追加模式）、替换 `SessionContext`，后续消息追加到同一 JSONL | `/session resume` 保存当前会话后 `store.save(target)`，返回目标会话给 TUI / CLI 切换（`repl.py:238-243`，`tui/app.py:343-349`）；`--resume` 还会用 `.microcode/graph.sqlite` 线程消息覆盖 `session.messages`（`main.py:335-339`）；后续仍是整份 JSON 覆盖写，没有 Writer | 部分对应：能切换会话，但不是追加写、无 Writer / SessionContext，且存在 JSON 与 graph.sqlite 两个消息来源 |
| F23 | 恢复过程显示加载提示，完成后显示 `已恢复会话 <session_id>，共 <N> 条消息` | 只打印 `session: resumed <id>`（`main.py:334`，`repl.py:243`），无加载提示和消息条数 | 未实现 |
| F24 | 原来的新会话 JSONL 保留在磁盘，不删除 | `/clear`、`/session new`、`/session resume` 都保留旧会话文件（`repl.py:180-189, 238-241`，`tests/test_session.py:194`）；`--resume` 直接加载目标会话不产生新文件 | 行为基本满足（载体是 JSON 而非 JSONL） |

### 4. 会话清理（F25–F26，对应 AC19–AC20）

| 编号 | SPEC 要求 | MicroCode 现状 | 差距 |
|---|---|---|---|
| F25 | 启动时扫描 `.mewcode/sessions/`，删除 session ID 时间戳超过 30 天的会话目录（含 JSONL 与 tool-results） | 无会话清理代码；`main.py:236` 只调用 `cleanup_stale_worktrees(cwd)`（worktree 清理，与会话无关）；`.microcode/sessions/` 只增不减 | 未实现 |
| F26 | 清理在后台 asyncio task 执行，不阻塞启动；单目录失败跳过不影响其他 | 无 | 未实现 |

### 5. 第 4 层：自动笔记（F27–F42，对应 AC21–AC26）

| 编号 | SPEC 要求 | MicroCode 现状 | 差距 |
|---|---|---|---|
| F27 | 四类笔记：`user_preference / correction_feedback / project_knowledge / reference_material` | `MemoryEntry.category` 来自 `classify_content` 的 8 个启发式类别 + `general`（`vector.py:50-59, 476-489`），无这四类 | 未实现 |
| F28 | 每条笔记一个独立 Markdown 文件，带 YAML frontmatter（`type / title / created / updated`） | 所有条目存单个 `memory.json`，生成单个 `MEMORY.md`（按 category 分组的 bullet），无独立文件、无 YAML frontmatter（`store.py:82-180, 273-283`；`agents/parser.py:17-37` 的 frontmatter 解析只用于 subagent 定义） | 未实现 |
| F29 | 两级存放：项目级 `.mewcode/memory/`，用户级 `~/.mewcode/memory/`；由 LLM 判断级别 | 三个 scope：`project` 在 `<workspace>/.microcode/`，`local` 在 `<workspace>/.microcode/memory-local/`，`user` 在 `~/.microcode/memory/`（`store.py:43-47, 216-231`）；无 LLM 判级，多出 `local` 级，目录名不同 | 部分对应：有项目 / 用户两级，但多一层 local，命名和级别判定不同 |
| F30 | 每级 `MEMORY.md` 索引每行 `- [<type>] <title> — <一句话描述>`，不超过 200 行 / 25KB，超出由 LLM 合并或淘汰 | `MEMORY.md` 是 `# <Scope> memory` + `## <category>` + `- <content>`（`store.py:152-164`）；上限是每范围 200 条条目（`MAX_SCOPE_ENTRIES`，`store.py:35, 182-190`）并按 tier / 最近访问淘汰，不是 200 行 / 25KB，也没有 LLM 合并淘汰 | 未实现 |
| F31 | 文件名 `<type>_<short_slug>.md`，slug 全小写、下划线分隔 | 无独立笔记文件 | 未实现 |
| F32 | 启动时和每次笔记更新后读取两级索引，项目级在前用户级在后，注入 `long-term-memory` 模块槽位（priority 100） | 记忆通过 `ProjectMemory.inject` 追加为系统提示里的 `## Project memory` 段（`store.py:676-696`）；每回合 `build_system_prompt` 时刷新（`repl.py:952-955`）；无模块槽位 / 优先级；拼接顺序是 `local → project → user`（`store.py:476-498`）；且不是“索引更新后触发”，而是每回合重新组装 | 未实现 |
| F33 | 注入的是索引纯文本而非笔记全文；模型需要详情时用文件读取工具 | 注入的是检索命中或全量 `entry.prompt_text()`（正文或 archival 摘要，`store.py:166-180, 463-500`），不是索引；模型不需要读笔记文件 | 与要求相反 |
| F34 | 拼接后总大小超过 25KB 截断到 25KB 并追加 `(index truncated)` | 上限 `DEFAULT_MAX_CHARS = 8_000`（`store.py:32`，`inject` 也有 8000 截断），截断标注 `... (memory truncated)`（`store.py:496, 685`）；无 25KB 与 `(index truncated)` | 未实现 / 阈值与标注不同 |
| F35 | `Agent.run` 完整结束后异步触发自动笔记更新：每 5 轮（`turn_count % 5 == 0`）或用户消息含“记住 / 记忆 / 别忘 / remember / memo”，二者为或 | 每回合结束后无自动笔记更新；无 `turn_count` 统计与关键词触发；只在进程 / 对话退出时调用同步的 `finish_session_memory`（`main.py:447`、`repl.py:1128, 1166`、`tui/app.py:824`），网页服务不调用，且写的是固定一行式 session note（`note.py:58-103`） | 未实现 |
| F36 | 更新在独立 asyncio task 中运行，不阻塞下一次输入 | 无自动更新，`finish_session_memory` 同步执行 | 未实现 |
| F37 | 更新输入 = 本轮最近消息（最后一条 user 到最终 assistant）+ 两级现有索引，发给当前会话同一 provider | 无此请求逻辑 | 未实现 |
| F38 | 更新请求不传工具定义，不允许调用工具 | 无 | 未实现 |
| F39 | LLM 返回 JSON 数组：`create / update / delete` 操作；空数组表示无需更新 | 无 | 未实现 |
| F40 | 执行 create / update / delete：创建或重写独立 md 文件与 frontmatter，同步更新对应级别 `MEMORY.md` 索引行，删文件删索引行 | 无；现有的 `add / upsert_tagged / maintain` 操作 JSON + 整份 `MEMORY.md` | 未实现 |
| F41 | 去重完全交给 LLM，更新请求带完整索引 | 无；现有去重只是 `upsert_tagged` 按 tag 覆盖（`store.py:316-340`） | 未实现 |
| F42 | 更新失败（LLM 错误、JSON 解析失败、文件写入失败）静默记日志，不影响主会话，不重试 | 无更新流程；`build_system_prompt` 的 `load_init_markdown` 对 `OSError` 静默返回空 | 不适用 / 未实现 |

### 6. 集成与生命周期（F43–F47，对应 AC27–AC29）

| 编号 | SPEC 要求 | MicroCode 现状 | 差距 |
|---|---|---|---|
| F43 | `build_system_prompt(instructions: str, memory: str)` 接受两个新参数，非空时分别填入 `custom-instructions`（priority 80）和 `long-term-memory`（priority 100）模块的 content | 签名是 `build_system_prompt(base, cwd, *, query=None, memory=None, tools=None)`（`prompt.py:10-17`）；无 `instructions` 参数，无模块槽位与优先级，调用方传的是 `SYSTEM_PROMPT` 字符串与 `ProjectMemory` 对象 | 未实现 |
| F44 | `Conversation` 构造接受可选 `on_append` / `on_replace` 回调；未设置回调时行为与 ch08 一致 | 无 `Conversation` 类，消息是 `list[ChatMessage]`；持久化靠回合结束 `store.save(session)`，没有逐消息回调 | 未实现 |
| F45 | `cli.py` 启动流程插入：加载项目指令 → 初始化记忆管理器并加载索引 → 后台启动会话清理 → 把指令文本和记忆文本传入 TUI 组装系统提示 | `main.py:230-290` 启动：绑定命令、hooks、清理 stale worktree、创建工具、连接 MCP、创建 SessionStore / ProjectMemory / reranker、`build_system_prompt` 得到单个 `system` 字符串传 TUI；无项目指令加载、无后台会话清理 | 未实现 |
| F46 | `/resume` 与 Agent 主循环互斥：`RESUMING` 期间不允许新 run；`Agent.run` 期间不响应 `/resume`，返回“请等待当前任务完成” | 无 `/resume` 和 `RESUMING`；TUI 在 `is_busy` 时忽略回车（`tui/keys.py:210-211`），既不执行也不提示；CLI `--resume` 只在启动时 | 未实现 |
| F47 | 记忆更新与 `/compact` 可并发：更新只读 conversation 快照、只写 memory 目录，不改 conversation | 无自动记忆更新；`/compact` 直接修改当前消息并覆盖会话快照 | 不适用 / 未实现 |

### 7. 非功能需求（N1–N5）

| 编号 | SPEC 要求 | MicroCode 现状 | 差距 |
|---|---|---|---|
| N1 | 指令加载含 `@include` 展开 ≤200ms；JSONL 单次 append（序列化 + 写入 + fsync）≤10ms；扫描 50 个会话提取首行标题 ≤500ms | 无指令加载 / JSONL / 会话列表首行扫描；`list_sessions` 读整份 JSON 且默认限 10 条；无对应性能测试 | 未实现 / 无基准 |
| N2 | session Writer append 在 TUI 与主循环并发时无竞态；memory 目录写操作用锁保护防止两次连续更新的读-写冲突 | `SessionStore.save` 无锁、直接 `write_text`；`MemoryManager._save_scope` 用 `_atomic_write` 但进程内无锁（`store.py:273-283`） | 未实现 |
| N3 | 没有指令文件 / memory 目录 / 旧格式 session ID 目录都不影响启动；旧格式目录不出现在 `/resume` 列表、不被自动清理 | 没有 `MEWCODE.md` 或 `memory` 目录时现有实现可正常启动（`load_init_markdown` 返回空、`_load_scope` 为空）；无旧格式 ID 解析与保护逻辑（因为根本没有清理） | 部分对应 |
| N4 | `@include`、JSONL 解析恢复、索引拼接、会话列表构建可脱离 provider 单测；记忆更新 LLM 可通过 provider mock | 现有测试覆盖记忆存储、会话 JSON 存取、INIT.md；无 `@include`、JSONL、索引拼接、自动笔记更新相关测试 | 未实现 |
| N5 | 指令加载失败降级空指令；JSONL 写入失败记日志不中断对话；记忆更新失败静默；恢复中的坏行 / 孤立调用 / 压缩失败都有降级 | `load_init_markdown` 读失败返回空；`SessionStore.load` 的损坏 JSON 在 `--resume` 只捕获 `FileNotFoundError`（`main.py:328-333`），损坏 JSON 会抛 `JSONDecodeError`；`resolve_session_ref` 捕获 `ValueError` 后按“找不到会话”处理；无 JSONL 写入与自动更新 | 部分对应 |

### 8. 验收标准对照（AC1–AC29）

| 验收 | 现状 | 说明 |
|---|---|---|
| AC1 三层 MEWCODE.md 加载、根目录在前 | 未通过 | 无 `MEWCODE.md` 三层加载（F1） |
| AC2 只有项目根文件时只含其内容 | 未通过 | 无该文件机制 |
| AC3 `@include rules/style.md` 展开 | 未通过 | 无指令 `@include`（F2） |
| AC4 6 层嵌套第 6 层不展开并警告 | 未通过 | 无嵌套深度控制（F3） |
| AC5 A↔B 环路检测警告 | 未通过 | 无环路检测（F4） |
| AC6 `../../etc/passwd` 越界警告 | 未通过 | 无逃逸检测（F5） |
| AC7 session ID 形如 `20260601-143022-a1b2`，目录存在 | 未通过 | 现有为 `%Y%m%d-%H%M%S` + `-2` 后缀，且是 `.json` 文件不是目录（F9） |
| AC8 `conversation.jsonl` user + assistant 两行，首行含 model | 未通过 | 存的是整份会话 JSON，无 conversation.jsonl（F11） |
| AC9 压缩出现 compact 标记行 | 未通过 | 覆盖写整份 JSON（F12） |
| AC10 Writer 写入中断后旧行仍可解析 | 未通过 | 无追加写 / fsync，整文件覆盖（F14） |
| AC11 TUI 输入 `/resume` 进入选择列表，Esc 返回空闲 | 未通过 | 无 `/resume` 命令、无选择列表（F17、F19） |
| AC12 列表展示标题、相对时间、模型标签、文件大小 | 未通过 | `/session list` 只显示 id / 轮数 / 消息数 / updated_at（F20） |
| AC13 输入关键词过滤会话 | 未通过 | 无列表过滤交互（F19） |
| AC14 注入坏行 JSON 后恢复跳过 | 未通过 | 整份 JSON 解析，坏文件直接失败（F21） |
| AC15 末尾孤立 tool_calls 恢复时截断 | 未通过 | 无该逻辑（F21） |
| AC16 恢复时 token 超限自动压缩 | 未通过 | 恢复时不压缩（F21） |
| AC17 最后消息超过 6 小时追加暂停提醒 | 未通过 | 无该逻辑（F21） |
| AC18 恢复后新消息追加到同一 JSONL、行号递增 | 未通过 | 切到目标会话可继续写，但为整份 JSON 覆盖写（F22） |
| AC19 31 天前时间戳 session 目录启动后被删除 | 未通过 | 无过期清理（F25） |
| AC20 旧格式 session ID 目录不被删除、不显示 | 未通过 / 被动成立于“不清理” | 现有 JSON 会话都不清理也不区分格式；无新格式清理与旧格式保护实现（N3、F25） |
| AC21 表达偏好后生成对应类型 md 文件与 frontmatter | 未通过 | 无自动笔记（F27、F28、F35–F40） |
| AC22 创建笔记后 `MEMORY.md` 出现摘要行 | 未通过 | 无索引行格式与自动更新（F30、F40） |
| AC23 启动新会话时系统提示 `long-term-memory` 模块含索引 | 未通过 | 记忆会注入但走 `## Project memory` 段、注入的是条目正文不是索引（F32、F33） |
| AC24 记忆更新进行中下一条消息立即处理 | 未通过 | 无异步记忆更新（F36） |
| AC25 mock provider 对记忆更新报错不影响主会话且记日志 | 未通过 | 无记忆更新调用（F42） |
| AC26 超过 25KB 的索引注入时截断并出现 truncated 标注 | 未通过 | 现为 8KB 上限、`... (memory truncated)`（F34） |
| AC27 `build_system_prompt` 参数化并正确共享优先级；空串跳过 | 未通过 | 签名与模块机制不同（F7、F43） |
| AC28 `Conversation` 回调次数与参数正确；无回调行为不变 | 未通过 | 无 `Conversation` 与回调（F44） |
| AC29 Agent.run 期间输入 `/resume` 返回提示；RESUMING 期间不能 run | 未通过 | 无 `/resume`、无 `RESUMING`；busy 时回车被忽略无提示（F46） |

## 四、与 `SPEC.md` “不做的事” 的冲突

| SPEC 非目标 | MicroCode 现状 | 冲突与影响 |
|---|---|---|
| 不做向量数据库或 RAG 检索，记忆索引直接注入上下文 | 已有稀疏 TF-IDF + 可选 MiniLM 稠密向量 + 图谱 + LLM 精排（`store.py:342-428`），注入按 query 检索命中条目（`store.py:463-500`） | 直接冲突：与 F33“只注入索引纯文本”相反。需要决定保留现有检索还是改为 SPEC 的索引直注模式 |
| 不做笔记全文搜索，模型需要详情时用文件读取工具 | `/memory search` 用 BM25 / 向量 / 精排（`store.py:342-428`，`repl.py:615`），且每回合检索注入 | 直接冲突：需要决定是否保留搜索能力，或仅在 `/memory search` 保留、注入改为索引 |
| 不做记忆质量反馈优化（固定更新 prompt） | 无 A/B 测试 / 用户评分回流；但检索命中会 `usage_count += 1`（`store.py:419-426`），`maintain` 按使用次数升降级（`store.py:581-595`） | 机制不同但都存在“使用计数影响排序 / 分层”；如严格对齐 SPEC，需确认是否保留分层与 usage 逻辑 |
| 不做指令文件热更新（进程启动加载一次） | `build_system_prompt` 每回合重新调用 `load_init_markdown`（`prompt.py:22`，`repl.py:952-955`），改了 `INIT.md` 下一回合立即生效 | 行为相反；若实现 F8 缓存，需在启动时加载一次 |
| 不做团队记忆同步 | 记忆只在本机读写，Team / Worktree 成员不共享 memory 目录 | 一致，无冲突 |
| 不做启动时自动恢复最近会话 | 默认启动新会话；CLI 需显式 `--resume` 才恢复，且 `--resume` 不带 id 时取最新会话（`main.py:328-334`） | 基本一致；需确认 `--resume` 是否视为“手动恢复”，还是按 SPEC 只提供 `/resume` |
| 不做会话合并 | 无会话合并 | 一致 |
| 不清理旧格式 session ID 的目录 | 当前没有会话清理；现有会话文件全是 `YYYYMMDD-HHMMSS` 格式 `.json`，不是 SPEC 的旧格式（如 `1717000000-abc12345`） | 实现 F25 时现有 `.json` 会话将全部属于“无法解析为 SPEC 新格式”的旧数据；需要决定是否迁移或保留 |

## 五、待拍板的关键问题

已整理为独立的澄清文档：`docs/specs/16-spec-memory-alignment/16-questions-1-memory-alignment.md`，共 5 题，每题已给推荐项：

1. 项目指令文件与目录命名（推荐适配 `.microcode/` + `MICROCODE.md`）
2. 现有记忆系统处置（推荐全量按 SPEC 替换，退役向量 / 图谱 / 精排检索与 session note）
3. SQLite 会话布局与耐久级别（推荐单库 + WAL + 先 `synchronous=FULL`）
4. 旧会话与旧记忆数据处置（推荐不迁移，旧数据保留只读）
5. `/resume` 与现有入口（推荐自研 TUI 选择器 + 保留 `/session` 与 CLI `--resume`）

其余细节（`/init` 独立注入、SQLite 验收改写、自动笔记触发范围、提示模块保留项等）已在澄清文档中按推荐确定。

## 六、参考文件

| 主题 | 文件 |
|---|---|
| 对照基线 | `SPEC.md` |
| 系统提示装配 | `microcode/agent/prompt.py`、`microcode/workspace/init.py` |
| 会话存储 / 恢复 / 切换 | `microcode/session/store.py`、`microcode/session/switch.py`、`microcode/session/graph_store.py` |
| CLI / TUI / 网页入口 | `microcode/app/main.py`、`microcode/app/repl.py`、`microcode/tui/app.py`、`microcode/tui/state.py`、`microcode/tui/keys.py`、`microcode/server/app.py`、`microcode/server/sessions.py` |
| 上下文压缩与工具结果落盘 | `microcode/context/manager.py`、`microcode/agent/graph.py`、`microcode/agent/loop.py` |
| 记忆存储 / 检索 / 注入 / 笔记 | `microcode/memory/store.py`、`microcode/memory/vector.py`、`microcode/memory/graph.py`、`microcode/memory/reranker.py`、`microcode/memory/note.py` |
| subagent `@include`（仅参考，不是项目指令） | `microcode/agents/parser.py` |
| 现有测试 | `tests/test_session.py`、`tests/test_session_note.py`、`tests/test_project_init.py`、`tests/test_memory.py`、`tests/test_memory_graph.py`、`tests/test_memory_reranker.py`、`tests/test_vector_memory.py`、`tests/test_web_sessions.py` |

## 附：会话继续使用 SQLite 的可行性（已确认采用，布局与耐久级别见澄清文档问题 3）

结论：**可以实现**，会话层的核心能力都能用 SQLite 等价实现，且崩溃一致性、列表查询、过期清理比 JSONL 更直接；需要接受的是偏离 `SPEC.md` 中“`conversation.jsonl` 逐行 JSON”这一介质要求，并把相关验收改成 SQLite 等价断言。

当前实际存储是两套：会话元数据与 `messages` 快照在 `.microcode/sessions/<id>.json`（`microcode/session/store.py:131-168`），LangGraph 检查点在 `.microcode/graph.sqlite`（`microcode/session/graph_store.py:23-26`），且 `--resume` 会用 `graph.sqlite` 的线程消息覆盖 JSON 里的 `messages`（`microcode/app/main.py:335-339`）。继续使用 SQLite 时应顺手把“单一事实来源”定下来。

### 建议的表结构

- 单库 `<workspace>/.microcode/sessions.sqlite`（或每会话一个库 `sessions/<id>/conversation.sqlite`；推荐单库，列表和清理都是一次查询，避免扫 50 个库文件）。
- `sessions`：`id TEXT PRIMARY KEY`、`cwd`、`created_at`、`updated_at`、`title`（首条 user 消息截断 50 字符）、`model_name`、`size_bytes`、其余 `Session` 字段（`checkpoint / checkpoints / undone / usage / permission_mode / permission_rules / plan_only / plan / plan_decision / activated_skills / once_hooks` 等）存 JSON 列。
- `messages`：`seq INTEGER PRIMARY KEY AUTOINCREMENT`、`session_id`、`type`（`message` / `compact`）、`role`、`content`、`tool_calls` JSON、`tool_results` JSON、`ts`（Unix 秒）、`model`（仅首条或会话表）、`raw` JSON；索引 `(session_id, seq)`。
- 工具结果落盘仍可放 `<workspace>/.microcode/sessions/<id>/tool-results/`，与消息库分开。

恢复时从最后一个 `type='compact'` 的 `seq` 之后读取 `ORDER BY seq`；压缩时在同一事务里先插 compact 行再插压缩后的消息。`graph.sqlite` 仍可保留给 LangGraph 检查点，但恢复时不再覆盖会话库里的消息，避免双来源冲突。

### `SPEC.md` 条目到 SQLite 的对应

| SPEC 编号 | JSONL 原文要求 | SQLite 等价实现 |
|---|---|---|
| F9 | `YYYYMMDD-HHMMSS-xxxx` + 会话目录 + 工具结果目录 | 保持不变（只改存储介质，不影响 ID 与目录） |
| F10 | `session_dir/conversation.jsonl` | 改为 `sessions.sqlite` 的 `sessions` / `messages` 行；`tool-results` 仍按会话目录 |
| F11 | 每消息一行 JSON（`role/content/tool_calls/tool_results/ts/model`） | `messages` 表一列一字段，一行一条消息；内部角色 `assistant_tool_call/tool_result` 原样存，读出时再映射 |
| F12 | 追加 `{"type":"compact","ts":...}` 标记行 | 插入 `type='compact'` 的消息行，同一事务提交 |
| F13 | 各 `add_* / replace_messages` 回调追加写入 | 回调改为 `SessionWriter` 的 `INSERT`，不再整份重写 |
| F14 | 只追加、崩溃最多丢最后一行 | SQLite 事务 + WAL：崩溃回滚未提交事务，已提交消息不丢；等价为“最多丢最后一条未提交消息” |
| F15 | 文件句柄 + 锁 + 每次 `flush()` + `fsync()` | `SessionWriter` 持连接 + `threading.Lock` / `asyncio.Lock`，每次 `commit()`；`PRAGMA journal_mode=WAL`，`synchronous` 取 `FULL` 或 `NORMAL`（见下） |
| F16 | `close()` + 上下文管理 | 关闭连接，同样实现 `__enter__ / __exit__` |
| F17–F24 | `/resume`、选择列表、恢复流程 | UI 与恢复步骤不变；列表改一条 `SELECT ... ORDER BY updated_at DESC`；标题 / 模型 / 大小取会话表列，大小可用 `size_bytes` 或 `SUM(length(...))`；坏 JSON 列按行跳过，末尾孤立 `tool_calls` 截断、token 超限压缩、6 小时提醒照做 |
| F25–F26 | 启动时清理 30 天前会话目录 | 后台任务按 ID 时间戳删除 `sessions` 行（`ON DELETE CASCADE` 清 `messages`）和对应 `tool-results` 目录；单条失败跳过；旧格式 ID 不删 |
| N1 | append（序列化 + 写入 + fsync）≤10ms | 需实测 SQLite `commit`：WAL + `NORMAL` 通常很快，WAL + `FULL` 在慢盘可能超过 10ms，需选定耐久级别后测 |
| N2 | Writer 并发无竞态 | 单连接 + 锁；`check_same_thread=False`，写事务用 `BEGIN IMMEDIATE` / 串行写 |
| N3 | 旧格式会话不受影响 | 旧 `.json` 会话与旧格式 ID 保持只读、不清理；新会话只走 SQLite |
| N4 | 核心逻辑可脱离 provider 单测 | 用 `tmp_path` 建临时 SQLite 库即可，比 JSONL 更易测 |
| AC7–AC10、AC14、AC18–AC20 | 针对 `conversation.jsonl` 的行 / 文件断言 | 改为针对 `messages` 表、事务提交、compact 行、坏 JSON 列、清理 SQL 的断言 |

### 需要接受或拍板的点

1. **验收措辞偏离 SPEC**：AC8 / AC9 / AC10 / AC14 / AC18 等明确写的是 `conversation.jsonl` 与行解析，继续用 SQLite 时这些条款需要改写成数据库等价验收；`SPEC.md` 的“不做向量数据库或 RAG”针对记忆检索，不影响会话用 SQLite。
2. **耐久级别与 10ms 目标**：`PRAGMA synchronous=FULL` 更接近“每次 fsync”，进程被杀和崩溃都安全，但单次提交可能 >10ms；`WAL + NORMAL` 对进程崩溃安全且很快，但断电可能丢最近提交。需要选一个写进规格。
3. **单库还是每会话一库**：单库列表 / 清理快、连接少，但有跨会话写锁竞争；每会话一库隔离好、映射 `session_dir` 自然，但列表要开多个库文件。清单 4.5 默认按单库写。
4. **与 `graph.sqlite` 的关系**：推荐 `sessions.sqlite` 作为会话消息的唯一事实来源，`graph.sqlite` 只服务 LangGraph 检查点；否则恢复时仍会出现“JSON / 会话库被 graph 线程消息覆盖”的双来源问题。
5. **现有 `.json` 会话**：按旧格式保留只读（不进新 `/resume` 列表、不被清理），还是提供一次性迁移脚本导入 `sessions.sqlite`；默认按 N3 保留不迁移。
6. **角色模型**：SPEC F11 用 `assistant(tool_calls)` + `tool`，MicroCode 内部是 `assistant_tool_call` + `tool_result`；建议库内保留 MicroCode 原始结构，对外导出 / 验收时再映射，避免恢复时丢失字段。
