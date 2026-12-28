# 16-spec-memory-alignment.md

## Introduction/Overview

本规格以仓库根目录 `SPEC.md`（“项目记忆与会话持久化 Spec”）为基线，逐项补齐 MicroCode 在项目指令、会话持久化、会话恢复、自动笔记和提示模块化上的差距。差距清单见 `docs/memory-alignment-checklist.md`，已拍板的 5 个关键点见 `docs/specs/16-spec-memory-alignment/16-questions-1-memory-alignment.md`：

- 命名适配 MicroCode：项目指令文件为 `MICROCODE.md`，目录为 `.microcode/` 和 `~/.microcode/`（问题 1A）。
- 旧记忆系统按 SPEC 全量替换：保留两级独立 Markdown 笔记和 `MEMORY.md` 索引直注，退役向量、稀疏、图谱、精排、`usage_count` 分层、一行式 session note、`/memory add` 和 `/memory search`（问题 2A）。
- 会话继续使用 SQLite：新建 `<workspace>/.microcode/sessions.sqlite`，`sessions` 与 `messages` 两张表，WAL + `synchronous=FULL`，每条消息提交（问题 3A）。
- 旧 `.json` 会话和旧记忆文件不迁移，保留磁盘但只读且不展示（问题 4A）。
- TUI 新增 `/resume` 交互选择器，同时保留 `/session list|new|delete` 和 CLI `--resume [id]`（问题 5A）。

规格 15 已经完成界面重塑；本规格不改网页三栏、卡通外观、审批、团队、MCP、Hook 和工具语义。规格 16 只改动项目指令加载、系统提示装配、会话存储、恢复交互、过期清理和长期记忆。`SPEC.md` 中依赖 `conversation.jsonl` 文件的条款在本规格中改写为 SQLite 等价条款，验收按 SQLite 行为断言。

## Goals

- 启动时按项目根、项目配置、用户级三层加载 `MICROCODE.md`，支持独占行 `@include` 递归，并严格限制深度 5、环路、路径逃逸和二进制文件。
- 系统提示改为模块槽位装配：`custom-instructions`（priority 80）和 `long-term-memory`（priority 100）按优先级排序，现有基础人设、`/init` 笔记、技能目录、未发现 MCP 工具和压缩提示作为独立模块保留。
- 会话存档改用 SQLite，session ID 为本地时间 `YYYYMMDD-HHMMSS-xxxx`，消息逐条提交，压缩边界写 `type='compact'` 标记，工具结果落在会话专用目录。
- TUI 新增 `/resume` 选择器，支持搜索过滤、相对时间、模型标签、体积展示、坏行跳过、孤立工具调用截断、token 超限预压缩和 6 小时暂停提醒；启动时后台清理 30 天前会话。
- 记忆改为项目级和用户级两层独立 Markdown 笔记，四类分类，每级 `MEMORY.md` 索引注入提示；回合结束后按需异步调用 LLM 执行 `create / update / delete`，并维护 200 行 / 25KB 索引上限。
- 保持 CLI、TUI、网页三端对同一条会话、同一次恢复和同一次记忆更新行为一致，不新增第三方依赖。

## User Stories

- **作为维护项目的工程师**，我想在 `MICROCODE.md` 里写项目约定，并用 `@include` 复用仓库内规则文件，这样每次启动无需重复交代上下文。
- **作为担心规则泄露到仓库外的人**，我想让 `@include` 禁止逃出项目根或用户记忆根，并在深层嵌套、环路和二进制文件上安全降级，这样配置错误不会拖垮启动。
- **作为长期使用 MicroCode 的开发者**，我想会话按条写入 SQLite、压缩边界明确、崩溃不丢已提交内容，这样随时能恢复到可继续工作的状态。
- **作为在 TUI 中继续旧任务的人**，我想输入 `/resume` 搜索并选择历史会话，看到标题、相对时间、模型和体积，这样不用记住 session ID。
- **作为希望助手记住偏好的人**，我想系统自动把偏好、纠错、项目知识和参考资料沉淀为独立笔记，只把索引放进提示，这样既省上下文又能按需读取详情。
- **作为维护 MicroCode 的工程师**，我想移除与 SPEC 非目标冲突的向量、图谱、精排和 session note 链路，并用测试锁定新的最小闭环，这样减少双轨状态。

## Demoable Units of Work

### Unit 1: 项目指令加载与模块化系统提示

**Purpose:** 启动时把三层 `MICROCODE.md` 和 `@include` 内容安全地装配进提示，并把提示拆成可排序的模块槽位。

**Functional Requirements:**

- 系统应新增独立加载模块（建议 `microcode/workspace/instructions.py`），按高优先级在前依次读取 `<project_root>/MICROCODE.md`、`<project_root>/.microcode/MICROCODE.md`、`~/.microcode/MICROCODE.md`（用户根尊重 `MICROCODE_HOME`）。存在且内容非空的层用空行分隔拼接。`SPEC` F1。
- 仅当一行去除首尾空白后以 `@include <relative_path>` 独占一行时展开，读取对应文件内容替换该行；行内出现 `@include` 或后接额外文本时保持原文。`SPEC` F2。
- `@include` 路径相对于当前文件所在目录解析。根文件计第 1 层；展开得到的文件层级加 1。达到深度上限 5 后再展开第 6 层时，不读取该文件，保留原 `@include` 行并追加深度警告注释。`SPEC` F3。
- 同一顶层文件展开链上维护已解析绝对路径集合；目标文件已在集合中时不重复展开，保留原行并追加环路警告注释。`SPEC` F4。
- 项目级三层文件的 `@include` 根边界是解析后的 `<project_root>`；用户级文件的根边界是解析后的 `~/.microcode/`（或 `MICROCODE_HOME`）。解析结果不在对应根内时拒绝读取，保留原行并追加范围警告注释。`SPEC` F5。
- 被引用文件缺失时静默跳过并移除该行；空文件产出空内容；文件前 512 字节含 `\x00` 时视为二进制，跳过并追加警告注释；其他读取或解码错误降级为跳过该行，不影响其他层和其他文件。`SPEC` F6、N5。
- 系统提示改为 `prompt.Module` 槽位模型：每个模块有 `name`、`content`、`priority`，非空模块按优先级升序拼接。`custom-instructions` 优先级 80，放入三层项目指令文本；`long-term-memory` 优先级 100，放入两级记忆索引。现有基础人设、`/init` 的 `INIT.md`、技能目录、未发现 MCP 工具列表、`COMPACT_HINT` 各自作为独立模块保留，不合并成字符串拼接。`SPEC` F7、F32、F33、F43。
- `microcode/agent/prompt.py` 的 `build_system_prompt` 接受 `instructions` 与 `memory` 两个文本参数（可保留 `cwd`、`tools` 等关键字参数），非空时分别进入 `custom-instructions` 与 `long-term-memory` 槽位；未传入时行为与原启动流程等价，但不读取旧记忆库。`SPEC` F43。
- 项目指令文本在进程启动时加载一次并缓存；进程生命周期内不因文件变化重新读取。记忆索引在启动时加载，并在每次自动笔记更新后刷新。`SPEC` F8、F32。
- `/init` 继续生成 `<workspace>/.microcode/INIT.md` 并作为独立模块注入，不写入也不覆盖任何一层 `MICROCODE.md`。`SPEC` F45 适配项。

**Proof Artifacts:**

- Test: 临时项目根放置三层 `MICROCODE.md`，加载结果按根、`.microcode`、用户级顺序排列，空层被忽略；项目根优先于项目配置，项目配置优先于用户级。
- Test: 独占行 `@include docs/rules.md` 被替换为其内容；行内 `see @include docs/rules.md` 保持原文。
- Test: 构造 6 层 include 链，第 6 层文件内容不出现，结果包含深度警告注释；构造 A → B → A 环路，A 只出现一次并包含环路警告注释。
- Test: 项目级 `@include ../outside.md` 与用户级 `@include ../../outside.md` 均不读取越界文件并含范围警告注释；缺失文件、空文件和含 `\x00` 的二进制文件分别静默跳过、产出空内容、含警告注释。
- Test: 加载在临时目录 200ms 内完成；同一进程第二次调用使用缓存，新增指令文件不改变已缓存结果，显式刷新后改变。
- Test: `build_system_prompt(instructions, memory, ...)` 输出包含 `custom-instructions` 文本和 `long-term-memory` 索引文本，二者顺序为指令在前、索引在后；空值时对应槽位不出现；`/init` 仍单独注入。
- Demo: 在临时工作区放 `MICROCODE.md` 与 `.microcode/INIT.md`，启动 mock 会话后系统提示包含两者且不包含旧记忆正文。

### Unit 2: SQLite 会话存档与写入器

**Purpose:** 用 SQLite 取代 `.json` 会话文件作为唯一会话存储，提供逐条提交、压缩标记、崩溃一致性和会话元数据查询。

**Functional Requirements:**

- session ID 使用本地时间 `YYYYMMDD-HHMMSS-xxxx`，`xxxx` 为 4 位随机十六进制；同秒碰撞时重新生成随机后缀，直到在会话库中唯一。ID 同时用于 `<workspace>/.microcode/sessions/<id>/tool-results/` 工具结果目录。`SPEC` F9、F10 适配项。
- 会话库固定为 `<workspace>/.microcode/sessions.sqlite`。`sessions` 表至少保存 `id / cwd / created_at / updated_at / title / model_name / size_bytes / meta`；`messages` 表至少保存 `id / session_id / type / role / content / tool_calls / tool_results / ts / model / raw`。`type` 取 `message` 或 `compact`；`raw` 保存完整消息 JSON 以无损重建 `ChatMessage`，其余列为可查询的提取列。`SPEC` F11、F16 适配项。
- 连接启用 `PRAGMA journal_mode=WAL`、`PRAGMA synchronous=FULL`、`PRAGMA foreign_keys=ON` 和 busy timeout。`SessionWriter` 持有连接、锁和 session ID，每次追加消息在单个事务内插入 `messages` 行并更新 `sessions.updated_at` 与 `size_bytes`，随后 `commit()` 落盘。`SPEC` F14、F15 适配项。
- `SessionWriter.append(message)` 原子追加一条消息；`replace(messages)` 先写入 `type='compact'` 标记行（记录压缩前消息数等元数据），再写入压缩后的消息，全部在同一事务内完成；未提交前失败应回滚，不得留下半个压缩结果。`SPEC` F12、F13 适配项。
- `sessions` 元数据列和 `meta` 覆盖现有 `Session` 字段：`title` 取首条用户消息截断值，`model_name` 记录会话模型，`size_bytes` 记录该会话消息数据体积，其余字段（权限模式、plan、checkpoint、usage、最后回合状态、摘要等）保存在 `meta` 并在 `Session.from_dict` / `to_dict` 语义下可往返。`SPEC` 适配项。
- 会话写入通过回调接入消息列表变更：提供 `Conversation` 等价封装，构造函数接受可选 `on_append` 与 `on_replace` 回调；未设置时行为与普通列表容器一致；设置后新增消息触发 `on_append`，整体替换触发 `on_replace`。回合执行路径在追加用户消息、追加助手/工具消息和压缩替换时调用对应写入动作，不得只在回合结束时整文件重写。`SPEC` F13、F44。
- `SessionStore` 对外保留现有加载、保存、列表、删除、摘要、replay 等方法名，但底层读写 `sessions.sqlite`；新写会话不再生成 `.microcode/sessions/<id>.json`。`load_thread_messages`（或等价图线程恢复）不再把 LangGraph 线程消息覆盖到会话消息上；`graph.sqlite` 只继续服务 LangGraph 检查点。`SPEC` F10、F16 适配项。
- 写入失败（磁盘错误、锁超时、损坏库）不得中断当前回合或进程；错误记日志并让后续恢复仍能读到已提交消息。`SPEC` N5。
- 只读或不可写的会话库上启动应给出明确错误或降级为空列表，不崩溃；非 Git 目录和不存在 `.microcode/` 的目录可自动创建并使用 SQLite。`SPEC` N3、N5。

**Proof Artifacts:**

- Test: 新会话 ID 匹配 `^\d{8}-\d{6}-[0-9a-f]{4}$`；同秒内多次创建 ID 不重复；工具结果目录为 `.microcode/sessions/<id>/tool-results/`。
- Test: 打开 SQLite 检查 `journal_mode` 为 `wal`、`synchronous` 为 `2`（FULL）；`sessions` 与 `messages` 表存在且列完整。
- Test: 追加一条用户消息后不关闭连接，另开只读连接即可查到该行和更新后的 `updated_at`/`size_bytes`，证明逐条提交。
- Test: 追加消息后触发压缩替换，`messages` 中出现 `type='compact'` 行且位于压缩后消息之前；查询最后 compact 标记之后的消息等于压缩结果。
- Test: 在 `replace` 的压缩消息插入阶段注入异常，事务回滚，库中既没有 compact 行也没有半批消息。
- Test: `Conversation(on_append=..., on_replace=...)` 的追加和替换各触发对应回调一次；不传回调时消息操作与普通列表一致。
- Test: 工具结果溢写在会话 ID 目录下创建 `tool-results/` 文件；恢复会话时不再用 graph 线程消息覆盖 SQLite 中的消息。
- Test: SQLite 写入抛错时回合仍返回结果，不抛到主循环；无 `.microcode/` 的临时目录启动会话可自动建库。
- Test: 新会话结束后 `<workspace>/.microcode/sessions/<id>.json` 不存在。

### Unit 3: 会话恢复、`/resume` 选择器和 30 天清理

**Purpose:** 让用户能从 SQLite 列出并恢复历史会话，TUI 有可搜索的选择器，旧会话按时间戳自动清理。

**Functional Requirements:**

- TUI 新增内置命令 `/resume`，在 `ScreenState` 增加 `SessionState` 等价状态（至少 `IDLE`、`RUNNING`、`RESUMING`）。`/resume` 仅在 `IDLE` 可用；运行中提交 `/resume` 显示“请等待当前任务完成”，不得进入选择器也不得静默忽略；`RESUMING` 期间不允许发起新的 run。`SPEC` F17、F46 适配项。
- `/resume` 从 `sessions.sqlite` 读取会话列表，按 `updated_at` 倒序；只列出 SQLite 中的会话，不列出旧 `.json` 文件。列表同时供 `/session list` 和 CLI `--resume` 使用，数据源统一。`SPEC` F18 适配项。
- 选择器在自研 raw-mode TUI 内实现，不引入 Textual：上下方向键移动选中项，直接输入字符作为搜索词过滤，退格删除过滤字符，Enter 选择，Esc 取消。过滤按标题、会话 ID、模型标签做大小写不敏感子串匹配。`SPEC` F19。
- 每个列表项显示标题（首条 user 消息截断到 50 个字符且含省略号；无用户消息时回退会话 ID）、相对时间（如 `3 minutes ago`）、模型标签（为空时显示 `default`）、消息体积（字节数转换为人类可读单位）。`SPEC` F20。
- 恢复流程：读取会话消息，从最后一个 `type='compact'` 标记之后的消息开始；逐条解析 `raw`，坏 JSON 或坏列跳过该条并继续；若末尾是孤立工具调用（存在 `assistant_tool_call` 或带 `tool_calls` 的助手消息，但没有对应工具结果，或尾部 `tool_result` 缺少前置调用），从该助手调用前的边界截断。`SPEC` F21。
- 恢复后估算消息 token：超过自动压缩阈值（现有 `auto_compact_threshold()` 等价常量）时先对恢复消息执行压缩，再进入可继续对话状态；不把未压缩的超限消息直接作为上下文。`SPEC` F21。
- 最后一条消息时间早于当前时间 6 小时以上时，恢复后追加一条暂停提醒（说明会话已暂停超过 6 小时，可继续或新开），不修改原始消息时间戳。`SPEC` F21。
- 恢复成功后重建会话对象和 `SessionWriter`，后续消息追加到同一 SQLite 会话；显示“已恢复会话 `<id>`，共 `<N>` 条消息”（N 为恢复后消息数），选择或加载期间显示加载提示。`SPEC` F22、F23。
- 恢复到旧会话或新建会话都不删除磁盘上已有的其他会话和旧 `.json` 文件。`SPEC` F24。
- 启动流程按以下顺序：加载项目指令并缓存 → 初始化记忆管理器并加载两级 `MEMORY.md` 索引 → 后台启动会话清理任务 → 把指令文本和索引文本传入 TUI / CLI / 网页的提示装配。`SPEC` F45。
- 会话清理在后台执行，不阻塞启动：扫描 `sessions.sqlite` 中 `id` 前 15 位解析为 `YYYYMMDD-HHMMSS` 的本地时间，删除超过 30 天的会话行（级联删除消息）并删除对应 `.microcode/sessions/<id>/` 目录；旧格式 ID 和旧 `.json` 会话不参与清理；单个会话清理失败跳过并记日志，不影响其他会话。`SPEC` F25、F26、N3。

**Proof Artifacts:**

- Test: 插入 3 个不同 `updated_at` 的会话，`/resume` 列表和 `/session list` 均按倒序返回且不包含磁盘上的旧 `.json` 会话；ID 超过 30 天的会话被删除，29 天的保留，旧格式 ID 即使很旧也保留。
- Test: TUI 空闲输入 `/resume` 进入 `RESUMING` 状态并渲染列表；输入过滤词后仅匹配项可见；上下键移动选中；Esc 取消回到 `IDLE`；Enter 恢复会话并显示“已恢复会话 `<id>`，共 `<N>` 条消息”。
- Test: 运行中提交 `/resume`，界面输出“请等待当前任务完成”，不进入选择器、不打断当前回合；`RESUMING` 状态下发起 run 被拒绝。
- Test: 列表项标题截到 50 字符含省略号、无用户消息回退 ID、相对时间、模型标签和人类可读体积均正确渲染。
- Test: 构造 `messages` 表中包含坏 `raw` JSON、末尾孤立 `assistant_tool_call` 和 `tool_result` 的会话，恢复后坏行被跳过、孤立调用及其之前边界被截断，恢复消息数等于预期。
- Test: 构造超过压缩阈值的会话消息，恢复后触发压缩且消息数减少；最后消息时间早于 6 小时前时恢复后追加暂停提醒，6 小时内不追加。
- Test: 恢复后追加一条用户消息，SQLite 中同一 `session_id` 的消息数增加且没有新建会话 ID；`.json` 文件未被删除。
- Test: 启动清理使用 mock 时钟执行，清理任务不阻塞启动路径；单个会话目录删除失败时其余会话仍被清理。
- Test: 启动顺序可通过注入的加载器和清理调度器断言：指令缓存加载一次，索引加载一次，清理在后台启动，提示装配拿到两者文本。

### Unit 4: 自动笔记、生命周期集成与旧记忆退役

**Purpose:** 用两级独立 Markdown 笔记和索引直注替代旧记忆检索系统，并在回合结束与压缩并发场景下安全更新。

**Functional Requirements:**

- 记忆笔记分为四类：`user_preference`、`correction_feedback`、`project_knowledge`、`reference_material`。每条笔记独立 Markdown 文件，文件头包含 YAML frontmatter，至少含 `type / title / created / updated`（可含 `description`）。`SPEC` F27、F28。
- 两级存放：项目级 `<workspace>/.microcode/memory/`，用户级 `~/.microcode/memory/`（尊重 `MICROCODE_HOME`）。笔记级别由 LLM 在操作中指定；项目级索引排在用户级索引之前。`SPEC` F29、F32。
- 笔记文件名格式 `<type>_<short_slug>.md`；slug 由标题转为小写 ASCII 字符并用下划线连接，去掉连续分隔符和首尾分隔符，限制长度；标题无可用 ASCII 时回退为 `note_<8位哈希>`。文件名不得包含路径分隔符或 `..`。`SPEC` F31。
- 每级根目录维护 `MEMORY.md` 索引，每行格式 `- [<type>] <title> — <一句话描述>`。索引不超过 200 行且不超过 25KB；每次更新后检查，超出时调用同一 LLM 通道执行合并或淘汰（返回同格式操作数组），应用后重建索引。若一次维护后仍超限，按行截断和 25KB 字节截断保证上限并记录告警，不静默删除笔记文件。`SPEC` F30。
- 启动时和每次笔记更新后读取两级索引，按项目级在前、用户级在后拼接为索引文本；只注入索引文本，不注入笔记全文，模型需要详情时用文件读取工具读取对应 Markdown。`SPEC` F32、F33。
- 拼接后的索引文本超过 25KB 时，按 UTF-8 字节截断到 25KB（不截断半个字符）并在末尾追加 `(index truncated)` 标注。`SPEC` F34。
- 回合结束后触发记忆更新判断：每个会话自上次更新起每完成 5 轮触发一次；或用户消息包含关键词 `记住`、`记忆`、`别忘`、`remember`、`memo`（大小写不敏感）时立即触发。触发点位于 CLI、TUI、网页共用的回合完成路径，取消或发生错误的回合不触发。`SPEC` F35。
- 记忆更新在后台执行，不阻塞下一次输入：同步入口使用后台线程/任务，异步入口使用独立 asyncio task；同一工作区同一时刻只允许一个更新任务写入，写操作受锁保护。`SPEC` F36、F47、N2。
- 更新请求输入为本轮最近消息快照与两级现有索引拼接文本；使用当前会话同一 provider 和模型，不传任何工具定义，不允许调用工具。请求失败（网络、解析、权限、超时）只记日志、不重试、不影响主会话和当前提示。`SPEC` F37、F38、F42、N4。
- LLM 返回 JSON 数组操作，每项含 `action`（`create / update / delete`）、`level`（`project / user`）、`type`（仅 create/update 必需）、`filename`、`title`、`description`、`content`。空数组表示无需更新；非数组、未知 action、越界文件名或非法 type 的操作忽略该条并记日志。`SPEC` F39、F40、F41。
- `create` 写入独立笔记文件和 frontmatter 并更新对应级 `MEMORY.md` 索引行；`update` 保留原 `created` 更新 `updated`、标题、描述、正文和索引行；`delete` 删除笔记文件并移除索引行。同文件名的 `create` 按 `update` 处理以避免重复。写文件与写索引使用临时文件加原子替换。`SPEC` F40、F41。
- 记忆更新与 `/compact` 可并发：更新只读取传入的 conversation 消息快照，不读写会话 SQLite，不修改当前消息列表，只写两级 memory 目录和索引。`SPEC` F47。
- 旧能力退役：删除 `microcode/memory/vector.py`、`microcode/memory/graph.py`、`microcode/memory/reranker.py`、一行式 session note（`microcode/memory/note.py`）和 `memory.json` 存储；移除 `ProjectMemory` 的检索注入、向量/稀疏/图谱/精排投票、`usage_count` 分层、退出时 session note、`/memory add` 和 `/memory search`。`/memory` 无参数保留为只读展示当前两级索引；`/init` 保留且只产出 `.microcode/INIT.md`。旧 `memory.json`、`memory-local/`、`~/.microcode/memory/` 中旧 JSON 文件不导入、不注入、不自动清理。`SPEC` 问题 2A、4A。
- 对应旧测试（`tests/test_memory_graph.py`、`tests/test_memory_reranker.py`、`tests/test_vector_memory.py`、`tests/test_session_note.py`）随退役能力移除或改写；`tests/test_memory.py` 等改为覆盖新笔记、索引、触发、更新和截断。

**Proof Artifacts:**

- Test: 临时工作区与临时用户目录初始化记忆管理器，启动索引为空；创建四类笔记后每类生成 `<type>_<slug>.md`，frontmatter 含 `type/title/created/updated`，`MEMORY.md` 行符合 `- [<type>] <title> — <描述>`。
- Test: 项目级与用户级索引同时存在时，注入文本先项目后用户，且不包含任何笔记正文；超过 25KB 时输出不超过上限并以 `(index truncated)` 结尾。
- Test: 连续完成 4 轮不触发更新，第 5 轮触发一次并重置计数；用户消息含“记住”或“remember”时立即触发；取消或失败回合不触发。
- Test: 模拟 LLM 返回含 `create / update / delete` 的 JSON 数组，文件、frontmatter 和索引按操作增删改；空数组不写任何文件；非法 JSON 或非法 action 静默记日志且不影响会话。
- Test: 更新请求体不包含 `tools` 字段；使用当前会话同一 provider/model；LLM 抛错时主回合结果不变，后台任务结束后没有重试和异常泄漏。
- Test: 索引超过 200 行或 25KB 时调用合并/淘汰，应用返回操作后索引回到上限内；若仍超限则索引不超 200 行、不超 25KB。
- Test: 更新任务与模拟 `/compact` 同时执行：更新读取的是传入快照，SQLite 会话和当前消息列表不被修改，只有 memory 目录被写入。
- Test: `/memory add`、`/memory search` 不再作为内置命令；旧 `memory.json` 存在时不注入提示、不被新管理器读取；`/memory` 输出新索引；`/init` 只写 `.microcode/INIT.md`，不改写任何 `MICROCODE.md`。
- Test: 向量、图、精排、note 模块不再被导入，旧测试已移除或替换；全仓 `rg` 不再出现对它们的运行时代码引用。

## Non-Functional Requirements

- **N1 性能**：项目指令三层加载加 `@include` 展开在临时目录 200ms 内完成；SQLite 单条消息提交的中位耗时在测试机上尽量不超过 10ms，若实测稳定超过则记录实测值并将 `synchronous` 降为 `NORMAL`（需在规格实现证明中记录后执行）；50 个会话的 `/resume` 列表查询不超过 500ms。`SPEC` N1。
- **N2 并发安全**：`SessionWriter` 的追加和替换在锁和事务内串行；记忆笔记与索引写入使用锁与原子替换；后台更新与 `/compact`、主会话互不阻塞、互不覆盖。
- **N3 向后兼容**：没有 `MICROCODE.md`、没有 memory 目录、旧格式 session ID、旧 `.json` 会话和旧 `memory.json` 存在时均不影响启动、列表和提示；旧 `.json` 会话不被 `/resume` 展示也不被清理。
- **N4 可测试**：指令加载、SQLite 写入/恢复、清理和笔记操作可脱离真实 provider 测试；LLM 更新和压缩可通过脚本模型或 mock 验证，不联网、不调用真实模型。
- **N5 错误隔离**：指令读取失败降级为空或跳过单文件；SQLite 写入失败不中断回合；记忆更新失败静默记日志；恢复时坏行、坏列、坏 JSON 单点跳过，不拖垮整个恢复。

## Non-Goals

- 不引入 JSONL `conversation.jsonl` 会话存档，不把 SQLite 改回文件追加模式。
- 不引入 `mewcode` / `.mewcode/` 命名，也不双读 `MEWCODE.md`。
- 不迁移旧 `.json` 会话或旧 `memory.json` 记忆，不做兼容导入界面和自动清理旧文件。
- 不做向量数据库、全文搜索、RAG、稀疏向量、事实图谱、LLM 精排或 `usage_count` 分层；不提供 `/memory search` 和 `/memory add`。
- 不把笔记全文注入系统提示，不让记忆更新请求调用工具或重试。
- 不引入 Textual 或新的第三方依赖；不重做网页三栏、卡通外观、审批、团队、MCP、Hook、权限和工具语义。
- 不改写历史规格 01 到 15 的验收记录；不回填旧记忆文件的分类和标签语义。

## 已确定假设与边界

- 警告注释文案由实现选择，但必须包含原因类别（深度 / 环路 / 范围 / 二进制）；测试只断言对应警告存在和文件未被读取。
- 新增模块名由实现决定，建议 `microcode/workspace/instructions.py`、`microcode/session/conversation.py`，不强制固定文件名；对外入口和验收行为以本规格为准。
- 提示模块优先级按升序拼接：基础人设 `base=10`、`custom-instructions=80`、`init=90`、`long-term-memory=100`、`skills=110`、`deferred-mcp=120`、`compact-hint=130`。其中 `custom-instructions` 必须在 `long-term-memory` 之前，二者数值按 SPEC 固定为 80 和 100。
- 回合计数为进程内每会话计数，重启后重置；仅成功完成的回合计数。
- 记忆更新在异步入口用 asyncio task，同步入口用后台线程，二者都满足不阻塞输入和串行写入要求。
- `/memory` 无参数保留为只读索引视图，`/memory add`、`/memory search` 退役；`/init` 保留并只写 `INIT.md`。
