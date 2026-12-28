# 16 澄清文档 - 记忆与会话持久化对齐（新基线：SPEC.md）

> 基线：仓库根目录 `SPEC.md`（“项目记忆与会话持久化 Spec”）。差距清单见 `docs/memory-alignment-checklist.md`。
>
> 已确定：
> - 会话继续使用 SQLite，不走 `conversation.jsonl` 追加文件，`SPEC.md` 中依赖 JSONL 文件的条款与验收改写为 SQLite 等价条款。
> - 其余项目指令、`@include`、自动笔记、`/resume` 交互、过期清理、提示模块化、异步更新等全部按 `SPEC.md` 对齐。
>
> 下面只列 **5 个需要你拍板的点**，其余细节已按推荐收口。请直接在对应选项前勾选（`- [ ]` 改为 `- [x]`），或直接回复“全部按推荐”。未改动的题按每题标注的推荐项执行。

## 需要你拍板的 5 个点

### 1. 项目指令文件与目录命名

`SPEC.md` 原文使用 `MEWCODE.md` / `.mewcode/`；MicroCode 现有仓库统一使用 `.microcode/`。

- [x] **1A（推荐）适配 MicroCode 命名**：三层加载为 `<project_root>/MICROCODE.md`、`<project_root>/.microcode/MICROCODE.md`、`~/.microcode/MICROCODE.md`；其余行为（优先级、`@include`、深度 / 环路 / 逃逸 / 二进制检测、启动缓存）严格按 SPEC
- [ ] 1B 严格按 SPEC 原文：文件名 `MEWCODE.md`，目录 `.mewcode/`
- [ ] 1C 两套都识别：优先 MicroCode 命名，找不到再回退 `MEWCODE.md` / `.mewcode/`
- [ ] 1D 其他（请说明）

**推荐 1A。** 项目级 / 用户级的 `@include` 根边界对应为 `<project_root>` 与 `~/.microcode/`。

### 2. 现有记忆系统如何按 SPEC 替换

现状：`.microcode/memory.json` + 三范围（user / project / local）+ 冷热分层 + BM25 / 稀疏 / 可选稠密向量 / 图谱 / LLM 精排 + `usage_count`；注入的是检索命中的条目正文；退出时写一行式 session note；有 `/memory add`、`/memory search`、`/init`。
SPEC 要求：两级独立 Markdown 笔记（`user_preference / correction_feedback / project_knowledge / reference_material`）+ YAML frontmatter + `MEMORY.md` 索引直注（不注入全文、不做向量 / RAG / 全文搜索）+ 自动 LLM 笔记更新 + 25KB 索引上限。

- [x] **2A（推荐）全量按 SPEC 替换**：提示只注入两级 `MEMORY.md` 索引；笔记写入自动 LLM 提取（`create / update / delete`）；退役现有向量 / 稀疏 / 图谱 / 精排投票注入、`usage_count` 分层、一行式 session note、`/memory search`、`/memory add`；相关旧代码与旧测试一并移除或替换；`/init` 保留但只产出 `.microcode/INIT.md` 单独注入
- [ ] 2B 替换提示注入与自动笔记写入，但保留旧 `/memory search` 与旧存储代码仅作手动查询，不参与提示
- [ ] 2C 新旧两套并存，保留现有记忆系统与 `/memory` 命令，同时新增 SPEC 笔记
- [ ] 2D 其他（请说明）

**推荐 2A。** 只有 2A 与 SPEC“不做向量数据库或 RAG、不做笔记全文搜索、注入索引而非全文”完全一致；选 2B / 2C 会在规格里保留一条与 SPEC 非目标冲突的能力。

### 3. SQLite 会话存储布局与耐久级别

- [x] **3A（推荐）单库 + 先 FULL**：新建 `<workspace>/.microcode/sessions.sqlite`，`sessions` + `messages` 两张表，`PRAGMA journal_mode=WAL`、`synchronous=FULL`，每条消息 `commit()`；若实测单次提交稳定超过 SPEC N1 的 10ms，在规格中记录后降为 `synchronous=NORMAL`
- [ ] 3B 单库 + `synchronous=NORMAL`：性能更稳，进程崩溃安全，但断电可能丢最后一次提交
- [ ] 3C 每会话一个库：`sessions/<id>/conversation.sqlite` + WAL + `FULL`，会话之间隔离更好，但会话列表与清理需打开多个库
- [ ] 3D 其他（请说明）

**推荐 3A。** 同时确定：`graph.sqlite` 只继续服务 LangGraph 检查点，恢复时不再用 graph 线程消息覆盖会话库的消息；工具结果落盘改为 `<workspace>/.microcode/sessions/<id>/tool-results/`。

### 4. 旧会话与旧记忆数据处置

现状：会话是 `.microcode/sessions/<id>.json`（`YYYYMMDD-HHMMSS` 格式，同秒冲突带 `-2` 后缀）；记忆有 `.microcode/MEMORY.md`、`memory.json`、`memory-local/`、`~/.microcode/memory/`。

- [x] **4A（推荐）不迁移**：现有 `.json` 会话保留在磁盘但只读，不进新的 `/resume` 列表、不参与 30 天清理；旧记忆文件不导入新两级笔记结构、不注入提示
- [ ] 4B 一次性迁移：启动时把现有 `.json` 会话导入 `sessions.sqlite`，把旧记忆条目导入新的两级独立 md + 索引
- [ ] 4C 只迁移旧会话，不迁移旧记忆
- [ ] 4D 只迁移旧记忆，不迁移旧会话
- [ ] 4E 其他（请说明）

**推荐 4A。** 与 SPEC N3“旧格式 session ID 目录不展示、不自动清理”一致，也避免导入旧记忆时丢失分类 / 标签语义。

### 5. `/resume` 与现有入口

SPEC 写 Textual `OptionList`，但 MicroCode TUI 是自研 raw-mode 界面，项目没有 Textual 依赖；现有入口有 `/session list|resume|new|delete` 和 CLI `--resume [id]`。

- [x] **5A（推荐）新增 `/resume` + 保留旧入口**：在现有自研 TUI 中实现等效选择器（上下键导航、输入搜索过滤、Enter 选择、Esc 取消，新增 `RESUMING` 状态）；保留 `/session list|new|delete` 与 CLI `--resume [id]`
- [ ] 5B 不新增 `/resume`，只把现有 `/session` 扩展成交互选择器
- [ ] 5C 新增 `/resume`，移除 `/session` 与 CLI `--resume`
- [ ] 5D 其他（请说明）

**推荐 5A。** 不引入 Textual 依赖；`/resume` 与 `/session` 的列表数据统一读 `sessions.sqlite`。

## 已按推荐确定、无需逐项勾选的适配

如对下面任一项有异议，可在回复中直接指出。

- **会话 SQLite 映射**：`messages` 表一行一条消息，字段保留 `type`（`message` / `compact`）、`role`、`content`、`tool_calls`、`tool_results`、`ts`、`model`、`raw`；内部角色 `assistant_tool_call` / `tool_result` 原样存储，对外导出时再映射为 SPEC 的 `assistant(tool_calls)` / `tool`。`SessionWriter` 持连接 + 锁，`commit()` 落盘，实现 `close()` 与上下文管理；压缩时在同一事务先插 compact 行再插压缩后消息。
- **SQLite 专属验收改写**：AC8 / AC9 / AC10 / AC14 / AC18 等改为查 `messages` 表、事务提交、compact 行、坏 JSON 列跳过、清理 SQL 的等价断言；会话列表的“文件大小”改为会话消息数据体积（`size_bytes` 或 `SUM(length(...))`），标题 / 模型 / 更新时间从 `sessions` 表读取。
- **session ID 与目录**：仍按 SPEC F9 使用本地时间 `YYYYMMDD-HHMMSS-xxxx`（4 位随机十六进制），覆盖工具结果目录 `<workspace>/.microcode/sessions/<id>/tool-results/`；30 天过期清理按 ID 时间戳删除 SQLite 行并删除对应会话目录，后台异步执行，旧 `.json` 会话不清理。
- **TUI 状态与互斥**：在 `ScreenState` 上增加 `RESUMING` 等价状态；`/resume` 仅在空闲可用；运行中提交 `/resume` 显示“请等待当前任务完成”，不再静默忽略回车；`RESUMING` 期间不允许发起新的 run。恢复流程保留坏行 / 坏列跳过、末尾孤立 `tool_calls` 截断、token 超限先压缩、最后消息超过 6 小时追加暂停提醒、恢复后追加到同一会话库。
- **提示模块化**：在 `microcode/agent/prompt.py` 引入 `prompt.Module` 槽位与优先级，`custom-instructions`（80）与 `long-term-memory`（100）按 SPEC 注入；现有技能目录、MCP 未发现工具列表、`COMPACT_HINT`、`.microcode/INIT.md` 各自作为独立模块保留；项目指令文本启动加载一次并缓存，记忆索引启动加载并在每次笔记更新后刷新。
- **自动笔记**：在公共回合结束路径（CLI / TUI / 网页）触发；满足每 5 轮或用户消息含“记住 / 记忆 / 别忘 / remember / memo”时异步执行；请求不传工具定义；LLM 返回 JSON 数组 `create / update / delete`，空数组跳过；单个笔记文件 `<type>_<slug>.md` + frontmatter，同步更新对应级 `MEMORY.md`；索引每行 `- [<type>] <title> — <一句话描述>`，超过 200 行 / 25KB 由 LLM 合并淘汰，注入总大小超 25KB 截断并追加 `(index truncated)`；更新失败只记日志、不重试、不影响主会话；与 `/compact` 并发时只读 conversation 快照、只写 memory 目录。
- **`/init` 与项目指令关系**：`/init` 继续生成 `.microcode/INIT.md` 并作为独立模块注入，不写入、不覆盖三层 `MICROCODE.md`。
- **旧能力退役范围**（按 2A 推荐）：`microcode/memory/vector.py`、`graph.py`、`reranker.py` 及其注入链、`memory.json` 存储、session note、`/memory search`、`/memory add` 退役；`tests/test_memory_graph.py`、`tests/test_memory_reranker.py`、`tests/test_vector_memory.py`、`tests/test_session_note.py` 相应移除或替换为新笔记测试。
- **其它 SPEC 条款**：三层指令加载与 `@include` 限制（深度 5、环路、逃逸、二进制）、启动缓存、`/resume` 列表展示（标题 50 字符、相对时间、模型标签、体积）、`build_system_prompt(instructions, memory)` 参数化、`Conversation` 等价 `on_append` / `on_replace` 回调、N1–N5 性能 / 并发 / 兼容 / 可测 / 错误隔离全部纳入 16 号规格验收。
