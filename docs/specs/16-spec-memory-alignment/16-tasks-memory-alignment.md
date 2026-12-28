# 16-tasks-memory-alignment.md

对应规格：`docs/specs/16-spec-memory-alignment/16-spec-memory-alignment.md`

基线：`SPEC.md`（项目记忆与会话持久化 Spec）。差距清单：`docs/memory-alignment-checklist.md`。已拍板选择：`docs/specs/16-spec-memory-alignment/16-questions-1-memory-alignment.md`（1A、2A、3A、4A、5A）。

实现时采用以下已记录假设：

- 项目指令与目录使用 MicroCode 命名：`<project_root>/MICROCODE.md`、`<project_root>/.microcode/MICROCODE.md`、`~/.microcode/MICROCODE.md`，用户根尊重 `MICROCODE_HOME`。不识别 `MEWCODE.md` / `.mewcode/`。
- 提示模块优先级按升序拼接：`base=10`、`custom-instructions=80`、`init=90`、`long-term-memory=100`、`skills=110`、`deferred-mcp=120`、`compact-hint=130`。
- `@include` 仅识别独占行 `@include <relative_path>`；根文件为第 1 层，允许最多 5 层；同一顶层文件展开链共用一个绝对路径集合；项目级根边界为 `<project_root>`，用户级根边界为 `~/.microcode/`。
- 警告注释具体文案由实现选择，但需带原因类别：深度、环路、范围、二进制。缺失文件静默移除该行；空文件为空；二进制为前 512 字节含 `\x00`。
- 会话库固定为 `<workspace>/.microcode/sessions.sqlite`，WAL + `synchronous=FULL`；每条消息提交；若实测单条提交中位耗时稳定超过 10ms，记录实测值后在证明中说明并降为 `NORMAL`。
- session ID 为本地时间 `YYYYMMDD-HHMMSS-xxxx`（4 位随机十六进制），同秒碰撞重新生成；工具结果目录为 `.microcode/sessions/<id>/tool-results/`。
- `messages` 表 `type` 为 `message` 或 `compact`；`raw` 保存完整消息 JSON，`role / content / tool_calls / tool_results / ts / model` 为提取列。内部角色 `assistant_tool_call` / `tool_result` 原样存储。
- 旧 `.json` 会话和旧 `memory.json` / `memory-local/` / 用户旧 JSON 记忆不迁移、不展示、不清理、不注入。
- 记忆笔记文件名 `<type>_<short_slug>.md`，slug 取标题中的小写 ASCII 单词并用下划线连接；无可用 ASCII 时回退 `note_<8位哈希>`。frontmatter 用现有 `PyYAML` 读写，字段至少 `type / title / created / updated`，可加 `description`。
- 每级 `MEMORY.md` 索引上限 200 行 / 25KB；每次更新后检查，超限调用同一 LLM 返回合并/淘汰操作，一次维护后仍超限则按行和 UTF-8 字节截断并记告警。
- 记忆更新触发：成功完成的回合计数，每 5 轮一次，或用户消息含 `记住 / 记忆 / 别忘 / remember / memo`（大小写不敏感）时立即触发；取消或失败回合不触发。计数为进程内每会话计数。
- 记忆更新在异步入口使用 asyncio task，在同步入口使用后台线程；同一工作区串行写入并加锁。请求不传工具定义。
- `/resume` 在自研 TUI 内实现选择器，不引入 Textual；运行中提交 `/resume` 显示“请等待当前任务完成”；`RESUMING` 期间拒绝发起 run。
- 列表标题截断到 50 个字符且含省略号，无用户消息回退为会话 ID；模型标签为空显示 `default`；体积为人类可读单位；相对时间由实现按常见英文展示。
- 30 天清理按会话 ID 的时间部分判断本地时间，删除 SQLite 行和会话目录；旧格式 ID 和旧 `.json` 不参与。后台执行不阻塞启动。
- `/memory` 无参数保留为只读展示当前两级索引；`/memory add`、`/memory search` 退役；`/init` 继续生成 `.microcode/INIT.md` 并单独注入。
- 测试不联网、不调用真实模型，使用临时目录、临时 SQLite、`--mock` 和脚本模型。测试命令按仓库约定在根目录运行 `.\.venv\Scripts\python.exe -m pytest`。

父任务按依赖排列：先做指令加载与提示模块化，再做 SQLite 会话存档，然后做 `/resume` 恢复、清理与启动顺序，最后做自动笔记、旧能力退役和三端集成与文档更新。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；pytest 回归；`--mock` 可离线；写文件和跑命令要审批；网页三栏卡通工作台已由规格 15 完成；尚未描述 MICROCODE.md、SQLite 会话和自动笔记 | 任务 4.11 补齐文档，实现以规格 16 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录 `tests/`；已有依赖含 `PyYAML`、`langgraph-checkpoint-sqlite`；不新增依赖 | none |
| `.gitignore` | yes | `.microcode/*` 已忽略，会话库与记忆目录默认不入库 | none |
| `SPEC.md` | yes | 基线规格：F1–F47、N1–N5、AC1–AC29 | 依赖 JSONL 的条款按本规格映射为 SQLite |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页/团队/状态词已按规格 15 更新；尚未写项目指令、SQLite 会话和自动笔记 | 任务 4.11 补上，实现以规格 16 为准 |

规范置信度：中。`README.md`、`pyproject.toml`、`.gitignore`、`docs/design.md`、`SPEC.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `SPEC.md` | 基线规格、非目标与验收标准来源。 |
| `microcode/workspace/instructions.py`（新增） | 三层 `MICROCODE.md` 加载、`@include` 递归、深度/环路/逃逸/二进制限制与警告。 |
| `microcode/agent/prompt.py` | 改造为 `PromptModule` 槽位装配，接入 `custom-instructions` 与 `long-term-memory`。 |
| `microcode/workspace/init.py` | `/init` 继续生成 `.microcode/INIT.md`，去掉对旧 `ProjectMemory` 的依赖。 |
| `microcode/memory/store.py` | 重写为两级笔记管理器：索引加载、笔记 CRUD、frontmatter、索引维护和截断。 |
| `microcode/memory/updater.py`（新增） | 自动笔记触发计数、LLM 请求、JSON 操作解析、后台任务与锁。 |
| `microcode/memory/vector.py` / `graph.py` / `reranker.py` / `note.py` | 按 2A 退役并删除；移除导入、调用和旧测试。 |
| `microcode/session/store.py` | `SessionStore` / `Session` 改读写 `sessions.sqlite`，保留列表、摘要、replay 接口。 |
| `microcode/session/writer.py` 或 `store.py`（新增等价模块） | SQLite `SessionWriter`：连接、WAL/FULL、锁、append、replace、close、上下文管理。 |
| `microcode/session/conversation.py`（新增） | `Conversation` 等价封装，支持可选 `on_append` / `on_replace` 回调。 |
| `microcode/session/switch.py` | `/session list|new|delete`、CLI `--resume` 统一走 SQLite 新存储。 |
| `microcode/session/graph_store.py` | `graph.sqlite` 只保留 LangGraph 检查点；恢复时不再用线程消息覆盖会话消息。 |
| `microcode/app/repl.py` | 回合路径接入 `SessionWriter` 逐条追加、压缩 `replace`、聚合触发记忆更新；移除旧 `ProjectMemory` / session note。 |
| `microcode/app/main.py` | 启动顺序：加载指令缓存 → 加载记忆索引 → 后台启动清理 → 装配提示；CLI `--resume` 适配 SQLite。 |
| `microcode/tui/app.py`、`microcode/tui/state.py`、`microcode/tui/keys.py`、`microcode/tui/chrome.py`、`microcode/tui/transcript.py` | 新增 `/resume` 选择器、`RESUMING` 状态、列表渲染、搜索过滤与加载提示。 |
| `microcode/server/app.py`、`microcode/server/sessions.py`、`microcode/server/turns.py` | 网页会话列表/创建/恢复改走 SQLite；回合完成路径触发记忆更新；去掉旧 `ProjectMemory` 注入。 |
| `microcode/agent/graph.py`、`microcode/agent/loop.py` | 保持工具与图/loop 语义不变；确认消息写入经统一路径。 |
| `microcode/context/manager.py` | 工具结果溢写目录改为会话专用 `tool-results/`；压缩边界传入 `on_replace`。 |
| `microcode/commands/builtins.py` | 注册 `/resume`；保留 `/init`、`/memory`；移除 `/memory add` / `/memory search` 入口。 |
| `README.md`、`docs/design.md` | 更新项目指令、SQLite 会话、`/resume`、自动笔记与退役说明。 |
| `tests/test_memory.py` | 改写为新笔记与索引测试。 |
| `tests/test_memory_graph.py`、`tests/test_memory_reranker.py`、`tests/test_vector_memory.py`、`tests/test_session_note.py` | 随退役能力移除或替换。 |
| `tests/test_session_store.py` / `tests/test_session_writer.py` / `tests/test_instructions.py` / `tests/test_memory_notes.py` / `tests/test_resume.py`（新增） | 覆盖指令加载、SQLite 写入、笔记生命周期、恢复与清理。 |
| `tests/test_repl.py`、`tests/test_tui.py`、`tests/test_web_sessions.py`、`tests/test_web_turns.py`、`tests/test_context_alignment.py`、`tests/test_project_init.py`、`tests/test_status.py` | 适配新存储文件、新提示装配和 `/resume` 行为。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 证明材料只用临时目录、临时 SQLite、`--mock`、脚本模型和本地 pytest。
- 规格 15 的界面、审批、团队、MCP、Hook、权限和工具测试应继续通过；历史规格 01 到 15 的验收记录不回写。
- 本次不新增依赖；`PyYAML` 与标准库 `sqlite3` 已足够。

## Tasks

### [x] 1.0 实现项目指令加载与模块化系统提示

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_instructions.py tests/test_memory.py tests/test_project_init.py -q` 通过。三层 `MICROCODE.md` 按项目根、项目配置、用户级顺序拼接；独占行 `@include` 展开，行内 `@include` 保持原文。
- Test: 6 层 include 链第 6 层不展开并含深度警告；A → B → A 环路只展开一次并含环路警告；项目级和用户级越界 include 均被拒绝并含范围警告。
- Test: 缺失文件行被移除、空文件为空、含 `\x00` 的二进制文件被跳过并含警告；加载耗时在临时目录内 200ms 内。
- Test: 启动缓存只加载一次，进程内文件变化不改变已缓存文本；显式刷新后可重新加载。
- Test: `build_system_prompt` 将指令文本放入 `custom-instructions`（80）、索引文本放入 `long-term-memory`（100），顺序为指令在前、索引在后；`/init` 的 `INIT.md` 作为独立模块保留。
- Demo: 临时工作区放 `MICROCODE.md`、`.microcode/MICROCODE.md`、`~/.microcode/MICROCODE.md` 和 `.microcode/INIT.md`，启动 mock 会话后系统提示包含全部有效内容且顺序正确。

#### 1.0 Tasks

- [x] 1.1 新建 `microcode/workspace/instructions.py`，实现三层路径解析（`<project_root>/MICROCODE.md`、`<project_root>/.microcode/MICROCODE.md`、`~/.microcode/MICROCODE.md`，用户根尊重 `MICROCODE_HOME`），按高优先级在前拼接非空层并用空行分隔。
- [x] 1.2 实现独占行 `@include <relative_path>` 识别：仅匹配去除首尾空白后以 `@include ` 开头且路径为余下全部内容的行；行内出现 `@include` 或带额外文本时保持原文。
- [x] 1.3 实现递归展开与限制：根文件计第 1 层，深度上限 5，超限保留原 `@include` 行并追加深度警告注释；维护每个顶层文件的已访问绝对路径集合，命中环路保留原行并追加环路警告注释。
- [x] 1.4 实现路径边界和文件类型处理：项目级和用户级 `@include` 解析后必须分别位于解析后的 `<project_root>` 与用户根内，越界追加范围警告注释；缺失文件静默移除该行，空文件产出空内容，前 512 字节含 `\x00` 追加二进制警告注释，其他读取/解码错误跳过该行并保证其他文件继续加载。
- [x] 1.5 实现启动缓存：`load_instructions(...)` 默认缓存首次结果，提供显式刷新入口；加载失败整体降级为空字符串并记日志。
- [x] 1.6 改造 `microcode/agent/prompt.py`：定义 `PromptModule(name, content, priority)` 与装配函数，优先级按 `base=10`、`custom-instructions=80`、`init=90`、`long-term-memory=100`、`skills=110`、`deferred-mcp=120`、`compact-hint=130` 升序拼接；空内容模块跳过。现有技能目录、未发现 MCP 工具列表、`COMPACT_HINT`、`INIT.md` 保留为独立模块。
- [x] 1.7 把 `build_system_prompt` 改为接受 `instructions` 与 `memory` 文本参数（保留 `cwd`、`tools` 等关键字参数），不再创建或查询旧 `ProjectMemory`；同步更新所有调用点和旧测试。
- [x] 1.8 调整 `microcode/workspace/init.py` 与 `/init` 流程，只生成 `<workspace>/.microcode/INIT.md`，不写入或覆盖三层 `MICROCODE.md`，且不再依赖旧 `ProjectMemory`。
- [x] 1.9 编写并运行任务 1.0 证明，确认三层顺序、`@include` 全部限制、200ms 性能、缓存和提示槽位排序；检查 mock 会话的系统提示。

### [x] 2.0 把会话存档迁移到 SQLite

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_session_writer.py tests/test_session_store.py tests/test_compact.py tests/test_web_sessions.py -q` 通过。新会话 ID 匹配 `^\d{8}-\d{6}-[0-9a-f]{4}$`，同秒创建不重复；工具结果目录为 `.microcode/sessions/<id>/tool-results/`。
- Test: 打开 SQLite 验证 `journal_mode=wal`、`synchronous=2`（FULL）、`sessions` 与 `messages` 表和列齐全。
- Test: 追加消息后不关闭连接，另开连接即可查到行与更新后的 `updated_at` / `size_bytes`；`append` 在事务中提交。
- Test: 压缩 `replace` 在同一事务先插入 `type='compact'` 行再插入压缩后消息；注入异常后事务回滚，无 compact 行也无半批消息。
- Test: `Conversation(on_append=..., on_replace=...)` 触发对应回调；不传回调时行为与普通列表一致。
- Test: 新会话结束后 `.microcode/sessions/<id>.json` 不存在；旧 `.json` 文件留在磁盘且不被 `SessionStore` 读取。
- Test: 恢复会话不使用 `graph.sqlite` 线程消息覆盖 SQLite 消息；工具结果溢写落在会话 ID 的 `tool-results/` 目录。
- Test: SQLite 写入失败时回合不中断；无 `.microcode/` 的目录自动建库；损坏或只读库给出降级行为不崩溃。
- Test: 单条消息提交耗时实测；若中位耗时稳定超过 10ms，在证明中记录实测值并降为 `synchronous=NORMAL`。

#### 2.0 Tasks

- [x] 2.1 实现会话 ID 生成器：本地时间 `YYYYMMDD-HHMMSS-xxxx`，4 位随机十六进制，检查 SQLite 唯一性并处理同秒碰撞；保留 `Session.cwd`、时间戳和标题生成逻辑。
- [x] 2.2 新建 SQLite 会话存档模块（`microcode/session/writer.py` 或等价模块）：建立 `.microcode/sessions.sqlite`，创建 `sessions` 与 `messages` 表及索引；`sessions` 含 `id / cwd / created_at / updated_at / title / model_name / size_bytes / meta`，`messages` 含 `id / session_id / type / role / content / tool_calls / tool_results / ts / model / raw`。
- [x] 2.3 实现连接与 `SessionWriter`：`PRAGMA journal_mode=WAL`、`synchronous=FULL`、`foreign_keys=ON`、busy timeout；持连接与 `threading.Lock`；实现 `append(message)`、`append_many`、`replace(messages)`、`close()`、`__enter__ / __exit__`。
- [x] 2.4 实现 `append` 事务：插入消息行与更新 `sessions.updated_at`、`size_bytes`，随后 `commit()`；计算消息体积时包含 raw JSON 或消息内容，保证列表展示可用。
- [x] 2.5 实现 `replace` 事务：先插入 `type='compact'` 标记行（记录压缩前消息数等元数据），再插入压缩后消息，同一事务提交；异常时回滚。
- [x] 2.6 改造 `SessionStore`：`save / load / list / delete / summarize / summarize_session_list / replay` 底层改读写 SQLite；保留旧 `.json` 文件但忽略；`Session` 的其余字段序列化到 `meta` 并可往返；`list` 过滤旧格式 ID 和坏行并返回标题、模型、体积、更新时间。
- [x] 2.7 实现 `Conversation` 等价封装（`microcode/session/conversation.py`）：持有消息列表，构造接受可选 `on_append` / `on_replace` 回调；提供追加用户/助手/工具消息和替换方法，未设置回调时与普通列表行为一致。
- [x] 2.8 把回合路径接入 SQLite 写入：`_prepare_user_turn` 追加用户消息时写入，回合中新增助手/工具消息时逐条追加，压缩替换时调用 `replace`；网页 `server/turns.py` 与 CLI/TUI 共用同一逻辑，不在回合结束整文件重写。
- [x] 2.9 调整工具结果溢写目录为 `.microcode/sessions/<id>/tool-results/`，并保留现有 `[compacted] saved ...` 提示语义；检查 context manager、checkpoint 与 replay 对路径的引用。
- [x] 2.10 调整 LangGraph 恢复：`graph.sqlite` 只做检查点；`SessionStore` 不再用 `load_thread_messages` 覆盖会话消息；CLI/TUI/网页恢复以 SQLite 消息为准。
- [x] 2.11 编写并运行任务 2.0 证明，包括 WAL/FULL、逐条可见、事务回滚、压缩标记顺序、回调、旧文件忽略、失败隔离与提交耗时实测。

### [x] 3.0 实现 `/resume` 选择器、恢复流程和 30 天清理

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_resume.py tests/test_tui.py tests/test_repl.py tests/test_web_sessions.py -q` 通过。空闲时 `/resume` 进入选择器；运行时 `/resume` 输出“请等待当前任务完成”且不打断回合；`RESUMING` 时拒绝发起 run。
- Test: 列表按 `updated_at` 倒序，只来自 SQLite，不展示旧 `.json` 会话；标题截断到 50 字符含省略号，无用户消息回退 ID，相对时间、模型标签和人类可读体积正确。
- Test: 选择器支持上下键导航、字符过滤（标题/ID/模型，大小写不敏感）、退格、Enter 恢复、Esc 取消；加载中显示提示；恢复后显示“已恢复会话 `<id>`，共 `<N>` 条消息”。
- Test: 恢复从最后一个 `compact` 标记之后读取；坏 `raw` JSON 行跳过；末尾孤立工具调用从调用前截断；超 token 阈值先压缩；最后消息超过 6 小时追加暂停提醒，6 小时内不追加。
- Test: 恢复后追加消息写入同一 SQLite 会话，不新建会话 ID；磁盘其他会话和旧 `.json` 文件不被删除。
- Test: 30 天清理删除过期 SQLite 会话行和对应目录，保留 29 天内会话、旧格式 ID 和旧 `.json`；清理在后台启动不阻塞启动路径，单个失败不影响其余。
- Test: 启动顺序断言：加载指令缓存 → 初始化记忆管理器并加载两级索引 → 后台启动清理 → 提示装配拿到指令与索引文本。
- Demo: TUI 中创建 3 个会话后输入 `/resume`，搜索过滤并恢复其中一个，界面显示恢复消息数和相对时间。

#### 3.0 Tasks

- [x] 3.1 在 `microcode/commands/builtins.py` 注册 `/resume`（本地命令），在 `microcode/tui/state.py` 增加 `SessionState` 等价状态（`IDLE / RUNNING / RESUMING`）并挂到 `ScreenState`；现有忙碌判断与状态词映射保持一致。
- [x] 3.2 实现会话列表查询（`SessionStore.list` 或独立函数）：读 `sessions.sqlite`，按 `updated_at` 倒序，返回标题、ID、更新时间、模型、体积、消息数；旧格式和坏行跳过；统一供 `/resume`、`/session list`、CLI `--resume` 使用。
- [x] 3.3 实现 `/resume` 状态机：空闲输入进入 `RESUMING` 并加载列表；运行中提交显示“请等待当前任务完成”且不进入选择器；`RESUMING` 期间 `run` 拒绝；Esc 取消回 `IDLE`；加载中在界面显示加载提示。
- [x] 3.4 在 TUI 渲染选择器覆盖层：列表项显示截断到 50 字符含省略号的标题、相对时间、模型标签（空显示 `default`）和人类可读体积；显示搜索框和选中高亮；过滤按标题、ID、模型大小写不敏感子串匹配。
- [x] 3.5 在选择器挂载按键处理：上下键移动选中项并保持过滤后选中有效，可打印字符追加到搜索词，退格删除，Enter 触发恢复，Esc 取消；不干扰普通输入、审批、slash 补全和滚动。
- [x] 3.6 实现恢复读取：从最后一个 `type='compact'` 行之后读取 `messages`，解析 `raw` 失败或列损坏时跳过该条；检查末尾孤立 `assistant_tool_call` / 带 `tool_calls` 的助手消息和多余 `tool_result`，从孤立调用前的边界截断。
- [x] 3.7 实现恢复后处理：用现有 token 估算判断是否超过 `auto_compact_threshold()`，超限先执行压缩；最后消息时间早于当前时间 6 小时以上时追加暂停提醒；恢复后重建 `Session` 与 `SessionWriter`，展示“已恢复会话 `<id>`，共 `<N>` 条消息”。
- [x] 3.8 实现恢复续写：后续用户/助手/工具消息通过 `SessionWriter` 追加到同一会话 ID，压缩继续写 compact 标记；不删除任何旧会话文件和旧 `.json`。
- [x] 3.9 实现过期的会话清理：后台任务解析会话 ID 前 15 位为本地时间，删除超过 30 天的 SQLite 行（级联消息）与 `.microcode/sessions/<id>/` 目录；跳过旧格式 ID 和旧 `.json`；单会话失败跳过并记日志。
- [x] 3.10 调整启动顺序：`main.py`、TUI 入口和网页启动路径统一先加载并缓存项目指令，再初始化记忆管理器加载两级索引，再后台启动清理，最后把指令与索引传给提示装配；清理不阻塞启动。
- [x] 3.11 适配 CLI `--resume [id]` 与 `/session list|new|delete` 走 SQLite 新存储；`/session delete` 同时删除会话目录；同步更新相关测试。
- [x] 3.12 编写并运行任务 3.0 证明，包括选择器交互、搜索过滤、恢复截断与压缩、6 小时提醒、续写同一会话、30 天清理和启动顺序。

### [x] 4.0 实现自动笔记、退役旧记忆并完成三端集成

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_memory_notes.py tests/test_repl.py tests/test_tui.py tests/test_web_turns.py tests/test_status.py tests/test_project_init.py -q` 通过。四类笔记生成 `<type>_<slug>.md` 与 frontmatter，索引行符合 `- [<type>] <title> — <描述>`。
- Test: 项目级在前、用户级在后的索引注入不包含笔记正文；拼接超过 25KB 时按 UTF-8 字节截断并追加 `(index truncated)`。
- Test: 第 5 个成功回合触发记忆更新并重置计数；关键词“记住 / 记忆 / 别忘 / remember / memo”立即触发；取消或失败回合不触发。
- Test: LLM 返回 `create / update / delete` JSON 数组后文件、frontmatter、索引同步变化；空数组无写入；非法 JSON 或非法 action 静默记日志、不影响主会话。
- Test: 更新请求不包含工具定义，使用当前会话同一 provider/model；LLM 抛错不重试、不中断主回合、后台任务退出后无异常泄漏。
- Test: 索引超过 200 行或 25KB 时触发合并/淘汰；一次维护后仍超限则截断到 200 行与 25KB 内。
- Test: 记忆更新与 `/compact` 并发时只读取传入快照、只写 memory 目录，SQLite 会话和当前消息列表不被修改。
- Test: `/memory add`、`/memory search` 命令不再存在；旧 `memory.json` 存在时不注入、不被读取；`/memory` 展示新索引；`/init` 只写 `.microcode/INIT.md`。
- Test: 向量、图、精排、session note 模块和对应旧测试已移除或替换；全仓运行时代码不再引用它们；`pyproject.toml` 不新增依赖（可移除不再使用的 embeddings 可选依赖说明但需保持现有依赖解析）。
- Test: CLI、TUI、网页三端同一回合都触发同类记忆更新；全量 `pytest` 通过；README 与 design 文档包含新能力说明。
- Demo: 在临时工作区通过 mock 脚本模型完成一次含“记住”的对话，检查生成的项目级/用户级笔记、`MEMORY.md` 索引，以及下一次系统提示包含索引而不包含正文。

#### 4.0 Tasks

- [x] 4.1 重写 `microcode/memory/store.py` 为两级笔记管理器：项目级 `<workspace>/.microcode/memory/`、用户级 `~/.microcode/memory/`（尊重 `MICROCODE_HOME`）；提供索引读取、笔记读写删、frontmatter 解析/生成、级别与类型校验。
- [x] 4.2 实现笔记文件名 slug：标题转小写 ASCII 单词并用下划线连接，限制长度；无可用 ASCII 回退 `note_<8位哈希>`；拒绝路径分隔符、`..` 和越出 memory 目录的路径。
- [x] 4.3 实现 `MEMORY.md` 索引读写：行格式 `- [<type>] <title> — <一句话描述>`；项目级索引在前、用户级在后拼接；写索引使用临时文件加原子替换；读取时容忍缺失文件并返回空。
- [x] 4.4 实现索引截断：拼接结果超过 25KB 时按 UTF-8 字节截断到 25KB、不切断多字节字符并追加 `(index truncated)`；每次更新后检查单级索引超过 200 行或 25KB，触发维护请求。
- [x] 4.5 实现操作应用：解析 LLM 返回 JSON 数组的 `create / update / delete`，校验 `action / level / type / filename`；`create` 写入文件和索引，`update` 保留 `created` 更新 `updated`，`delete` 删除文件和索引行；同名 create 按 update 处理；非法项忽略并记日志。
- [x] 4.6 新建 `microcode/memory/updater.py`：维护每会话回合计数与关键词触发；在回合完成后收集本轮最近消息快照和两级索引，构造不传工具定义的请求，调用当前会话同一 provider/model；异步入口用 asyncio task，同步入口用后台线程；同一工作区加锁串行，失败静默记日志不重试。
- [x] 4.7 实现超限维护：索引超出上限时调用同一 LLM 通道返回合并/淘汰操作并应用；一次维护后仍超限时按行和字节截断保证上限并记录告警，不删除未淘汰的笔记文件。
- [x] 4.8 把触发点接到 CLI、TUI、网页共用的回合完成路径（`run_user_turn` / `arun_user_turn` 或等价完成回调）：成功完成才触发并传入会话快照；取消或异常不触发；确保不修改会话消息、不碰 SQLite。
- [x] 4.9 退役旧能力：删除 `microcode/memory/vector.py`、`graph.py`、`reranker.py`、`note.py` 及其导入、注入、退出收尾和 `/memory add`、`/memory search` 分支；保留 `/memory` 无参数展示新索引；移除 `ProjectMemory` 的向量/稀疏/图谱/精排/usage_count/JSON 存储逻辑。
- [x] 4.10 移除或改写旧测试：`tests/test_memory_graph.py`、`tests/test_memory_reranker.py`、`tests/test_vector_memory.py`、`tests/test_session_note.py` 随能力退役删除或替换；`tests/test_memory.py`、`tests/test_context_alignment.py`、`tests/test_project_init.py`、`tests/test_status.py`、`tests/test_repl.py`、`tests/test_tui.py`、`tests/test_web_*` 适配新存储、新提示与新命令。
- [x] 4.11 更新 `README.md` 和 `docs/design.md`：写明三层 `MICROCODE.md` 与 `@include` 规则、SQLite 会话库与工具结果目录、`/resume` 与 30 天清理、两级自动笔记和索引注入、旧记忆能力退役；历史规格 01 到 15 不回写。
- [x] 4.12 编写并运行任务 4.0 证明，包括三端触发、请求无工具定义、并发 `/compact` 安全、旧能力退役、全量 `pytest` 和文档检查。

## 需求到测试对照

| 规格要求 | 任务 | 计划证明 |
| --- | --- | --- |
| 三层 `MICROCODE.md` 加载与优先级 | 1.1、1.9 | `tests/test_instructions.py` |
| 独占行 `@include` 展开、行内保持原文 | 1.2 | `tests/test_instructions.py` |
| 深度上限 5、环路检测、越界拒绝 | 1.3、1.4 | `tests/test_instructions.py` |
| 缺失静默、空文件、二进制跳过与警告 | 1.4 | `tests/test_instructions.py` |
| 启动缓存与加载失败降级 | 1.5 | `tests/test_instructions.py` |
| 模块槽位与优先级：`custom-instructions=80`、`long-term-memory=100` | 1.6、1.7 | `tests/test_instructions.py`、`tests/test_memory.py` |
| 现有模块独立保留；`/init` 只写 `INIT.md` | 1.6、1.8 | `tests/test_project_init.py` |
| `build_system_prompt(instructions, memory)` 参数化 | 1.7 | `tests/test_instructions.py` |
| session ID `YYYYMMDD-HHMMSS-xxxx`、唯一、工具结果目录 | 2.1、2.9 | `tests/test_session_writer.py` |
| SQLite 布局、WAL/FULL、锁和 commit | 2.2、2.3、2.4 | `tests/test_session_writer.py` |
| 逐条追加、压缩先标记再写消息且同事务 | 2.4、2.5 | `tests/test_session_writer.py`、`tests/test_compact.py` |
| `Conversation` `on_append` / `on_replace` 回调 | 2.7、2.8 | `tests/test_session_writer.py` |
| `SessionStore` 读写 SQLite，旧 `.json` 忽略 | 2.6、2.11 | `tests/test_session_store.py` |
| 写入失败不中断回合、自动建库、损坏降级 | 2.4、2.10、2.11 | 失败注入测试 |
| graph 只做检查点，不覆盖会话消息 | 2.10 | `tests/test_session_store.py`、`tests/test_async_graph.py` |
| `/resume` 命令、`RESUMING` 状态、互斥与提示 | 3.1、3.3 | `tests/test_resume.py`、`tests/test_tui.py` |
| 列表按更新时间倒序、只读 SQLite、统一数据源 | 3.2、3.11 | `tests/test_resume.py`、`tests/test_web_sessions.py` |
| 选择器上下键、过滤、退格、Enter、Esc | 3.4、3.5 | `tests/test_resume.py` |
| 列表标题 50 字符、相对时间、模型标签、体积 | 3.4 | `tests/test_resume.py` |
| 从最后 compact 后读取、坏行跳过、孤立调用截断 | 3.6 | `tests/test_resume.py` |
| token 超限预压缩、6 小时暂停提醒 | 3.7 | `tests/test_resume.py` |
| 恢复后同库续写、显示消息数、旧文件保留 | 3.7、3.8 | `tests/test_resume.py` |
| 30 天清理后台执行、跳过旧格式、单点失败隔离 | 3.9 | `tests/test_resume.py` |
| 启动顺序与提示拿到指令和索引 | 3.10 | 启动顺序测试 |
| 四类笔记、独立文件、frontmatter、slug | 4.1、4.2 | `tests/test_memory_notes.py` |
| 两级存放、索引格式、项目在前用户在后 | 4.1、4.3 | `tests/test_memory_notes.py` |
| 仅注入索引、>25KB 截断并标注 | 4.3、4.4 | `tests/test_memory_notes.py` |
| 每 5 轮或关键词触发、成功回合才触发 | 4.6、4.8 | `tests/test_memory_notes.py`、三端测试 |
| 异步不阻塞、无工具定义、失败静默不重试 | 4.6、4.8 | `tests/test_memory_notes.py` |
| JSON 操作 create/update/delete 与索引同步 | 4.4、4.5 | `tests/test_memory_notes.py` |
| 索引超 200 行/25KB 由 LLM 合并淘汰 | 4.4、4.7 | `tests/test_memory_notes.py` |
| 与 `/compact` 并发只读快照、只写 memory | 4.8 | `tests/test_memory_notes.py` |
| 旧向量/图谱/精排/session note/命令退役 | 4.9、4.10 | 全仓引用检查、全量 pytest |
| 三端一致、文档更新、历史规格不回写 | 4.8、4.11、4.12 | 三端测试、文档检查、全量 pytest |
| N1 性能与同步级别记录 | 1.9、2.11、3.12 | 计时测试、证明记录 |
| N3 旧数据兼容、N5 错误隔离 | 1.5、2.4、3.6、4.6 | 各单元失败注入测试 |
