# 记忆与会话持久化对齐设计（规格 16）

> 基线：仓库根目录 `SPEC.md`。已拍板选择见 `docs/specs/16-spec-memory-alignment/16-questions-1-memory-alignment.md`：命名适配 MicroCode（1A）、旧记忆系统全量替换（2A）、SQLite 单库 + 先 FULL（3A）、旧数据不迁移（4A）、新增 `/resume` 并保留旧入口（5A）。正式规格与任务见 `16-spec-memory-alignment.md` 和 `16-tasks-memory-alignment.md`。本文只做设计说明，不替代规格。

## 1. 总体结构

规格 16 把记忆与会话持久化拆成四条相互独立的链路：

1. **项目指令**：`microcode/workspace/instructions.py` 在启动时读取三层 `MICROCODE.md`，展开 `@include`，产出纯文本，交给提示装配缓存。
2. **提示装配**：`microcode/agent/prompt.py` 改为按优先级排序的 `PromptModule` 槽位；项目指令进入 `custom-instructions`（80），两级记忆索引进入 `long-term-memory`（100）。
3. **会话存档与恢复**：`microcode/session/writer.py` 写 `.microcode/sessions.sqlite`；`microcode/session/store.py` 对外保持原接口；`microcode/tui/` 新增 `/resume` 选择器；启动后台清理 30 天前会话。
4. **长期记忆**：`microcode/memory/store.py` 管理两级独立 Markdown 笔记与 `MEMORY.md` 索引；`microcode/memory/updater.py` 在回合完成后异步调用 LLM 应用 `create / update / delete`。

旧向量、稀疏、图谱、精排、`usage_count` 分层、一行式 session note 和 `memory.json` 存储全部退役，不再作为提示或查询来源。

## 2. 项目指令加载

### 2.1 文件与优先级

按高优先级在前读取：

1. `<project_root>/MICROCODE.md`
2. `<project_root>/.microcode/MICROCODE.md`
3. `<user_root>/MICROCODE.md`，其中 `<user_root>` 默认 `~/.microcode`，尊重 `MICROCODE_HOME`

每层展开后的非空内容用空行拼接。空层、缺失层忽略。

### 2.2 `@include` 语义

- 仅当一行 `line.strip()` 以 `@include ` 开头且余下内容为单个路径时展开；行内出现或后接其他文本时保持原文。
- 路径相对当前文件所在目录解析，使用 `Path.resolve()` 后校验根边界：项目级三层根为 `<project_root>`，用户级根为 `<user_root>`。
- 根文件层级为 1；展开目标层级加 1。目标层级超过 5 时不读取，保留原 `@include` 行并追加深度警告注释。
- 每个顶层文件维护已访问绝对路径集合；目标已在集合中时保留原行并追加环路警告注释。
- 缺失文件静默移除该行；空文件贡献空内容；读取前 512 字节含 `\x00` 视为二进制，跳过并追加警告注释；其他读取或解码失败跳过该行并记日志。
- 警告注释采用 HTML 注释，包含原因类别（深度、环路、范围、二进制），避免进入 Markdown 渲染正文。
- 加载结果由启动层缓存，进程生命周期内不重读；提供显式刷新入口给测试和后续手动重载使用。

## 3. 提示模块化

`microcode/agent/prompt.py` 定义：

- `PromptModule(name, content, priority)`
- 装配函数按 `priority` 升序拼接非空模块，块之间空两行。

| 模块 | 优先级 | 来源 |
| --- | --- | --- |
| `base` | 10 | 现有基础人设 `SYSTEM_PROMPT` |
| `custom-instructions` | 80 | 三层 `MICROCODE.md` 加载结果 |
| `init` | 90 | `.microcode/INIT.md`（`/init` 生成） |
| `long-term-memory` | 100 | 两级 `MEMORY.md` 拼接后的索引文本 |
| `skills` | 110 | 现有技能目录 |
| `deferred-mcp` | 120 | 现有未发现 MCP 工具列表 |
| `compact-hint` | 130 | 现有 `COMPACT_HINT` |

`build_system_prompt(instructions="", memory="", *, base=..., cwd=..., tools=...)` 接受指令文本和记忆索引文本两个核心参数，不再构造旧记忆库。调用点由启动流程或回合路径传入已缓存的指令文本与当前索引文本。

## 4. SQLite 会话存档

### 4.1 文件与 ID

- 库路径：`<workspace>/.microcode/sessions.sqlite`
- 工具结果：`<workspace>/.microcode/sessions/<id>/tool-results/`
- session ID：本地时间 `YYYYMMDD-HHMMSS-xxxx`，`xxxx` 为 4 位随机十六进制；插入前查重，同秒碰撞重新生成。

### 4.2 表结构

```sql
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    cwd TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    model_name TEXT NOT NULL DEFAULT '',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    meta TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    type TEXT NOT NULL CHECK(type IN ('message', 'compact')),
    role TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    tool_calls TEXT,
    tool_results TEXT,
    ts REAL NOT NULL DEFAULT 0,
    model TEXT,
    raw TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
```

- `sessions.meta` 保存其余 `Session` 字段（权限模式、plan、checkpoint、usage、最后回合状态、摘要等），JSON 序列化。
- `messages.raw` 是完整消息 JSON；`role / content / tool_calls / tool_results / ts / model` 是提取列，便于列表、恢复筛选和验收查询。
- 压缩标记行 `type='compact'` 的 `raw` 记录压缩前消息数和边界元数据；恢复从最后一个 `compact` 行之后开始。

### 4.3 连接与写入

`SessionWriter`：

- 持有 `sqlite3.Connection`、`threading.Lock`、session ID。
- 连接时设置 `journal_mode=WAL`、`synchronous=FULL`、`foreign_keys=ON`、`busy_timeout`。
- `append(message)`：事务内插入一条 `type='message'` 行，更新 `sessions.updated_at` 与 `size_bytes`，`commit()`。
- `replace(messages)`：同一事务先插入 `type='compact'` 标记行，再批量插入压缩后消息，更新元数据并提交；异常回滚。
- `close()`、`__enter__`、`__exit__` 负责提交/关闭。
- 写入失败记日志并吞掉，不中断回合；已提交数据仍可恢复。

`Conversation` 等价封装持有消息列表和可选 `on_append` / `on_replace` 回调。回合路径在追加用户消息、追加助手/工具消息、压缩替换时分别调用写入动作，不整文件重写。

### 4.4 恢复与兼容

- `SessionStore` 保留原方法名，内部改走 SQLite；不读取 `.json`，不生成新 `.json`。
- `graph.sqlite` 只继续做 LangGraph 检查点；恢复时不再用图线程消息覆盖 SQLite 消息。
- 启动后台清理：解析 ID 前 15 位本地时间，删除超过 30 天的会话行与对应目录；旧格式 ID 和旧 `.json` 不参与清理。

## 5. `/resume` 交互

- TUI `ScreenState` 增加会话状态枚举（`IDLE / RUNNING / RESUMING`）。
- `/resume` 仅在空闲可用；运行中提交显示“请等待当前任务完成”；`RESUMING` 期间拒绝发起 run。
- 选择器数据来自 SQLite `sessions` 表按 `updated_at` 倒序，展示标题（首条 user 消息截断 50 字符含省略号，无则 ID）、相对时间、模型标签（空则 `default`）、人类可读体积。
- 交互：上下键移动、可打印字符过滤（标题/ID/模型大小写不敏感）、退格、Enter 恢复、Esc 取消。
- 恢复读取最后 compact 之后的消息；跳过坏 `raw`；截断末尾孤立工具调用；按现有 token 估算超过自动压缩阈值时先压缩；最后消息早于 6 小时前追加暂停提醒；恢复后显示“已恢复会话 `<id>`，共 `<N>` 条消息”并继续写同一会话库。

## 6. 自动笔记

### 6.1 存储

- 项目级：`<workspace>/.microcode/memory/`
- 用户级：`<user_root>/memory/`（默认 `~/.microcode/memory/`）
- 笔记文件：`<type>_<short_slug>.md`，四类 `type`：`user_preference / correction_feedback / project_knowledge / reference_material`。
- frontmatter：`type / title / created / updated`，可含 `description`；用现有 `PyYAML` 读写。
- slug：标题转小写 ASCII 单词、下划线连接并限长；无可用 ASCII 时回退 `note_<8位哈希>`；拒绝路径分隔符、`..` 和越界路径。

### 6.2 索引

每级根目录的 `MEMORY.md` 每行：

```text
- [<type>] <title> — <一句话描述>
```

读取时项目级在前、用户级在后；注入只含索引，不含笔记正文。拼接超过 25KB 按 UTF-8 字节截断并追加 `(index truncated)`。每次更新后单级超过 200 行或 25KB 时调用同一 LLM 合并/淘汰；一次维护后仍超限则按行和字节截断并记录告警。

### 6.3 触发与更新

- CLI、TUI、网页共用回合完成路径触发；成功回合每 5 轮触发一次，或用户消息含 `记住 / 记忆 / 别忘 / remember / memo` 立即触发；取消或失败不触发。
- 输入为本轮最近消息快照和两级现有索引；请求使用当前会话同 provider/model，不传工具定义。
- 异步入口用 asyncio task，同步入口用后台线程；同一工作区加锁串行。失败静默记日志、不重试、不影响主会话。
- 请求输出 JSON 数组，操作 `create / update / delete`：

```json
[
  {
    "action": "create",
    "level": "project",
    "type": "project_knowledge",
    "title": "SQLite 会话布局",
    "description": "会话库在 .microcode/sessions.sqlite",
    "content": "Markdown 正文"
  }
]
```

- 空数组无操作；非法项忽略并记日志；同名 `create` 按 `update` 处理；`update` 保留 `created`、更新 `updated`；`delete` 删除文件与索引行。文件与索引都使用临时文件加原子替换。
- 与 `/compact` 并发时更新只读快照、只写 memory 目录，不访问会话 SQLite 和当前消息列表。

## 7. 退役能力

- 删除 `microcode/memory/vector.py`、`graph.py`、`reranker.py`、`note.py`。
- 移除 `ProjectMemory` 检索注入、BM25/稀疏/稠密/图谱融合、精排、`usage_count` 分层、`memory.json` 持久化、退出时 session note。
- 移除 `/memory add`、`/memory search`；保留 `/memory` 无参数只读展示新索引；`/init` 继续只写 `.microcode/INIT.md`。
- 旧 `.json` 会话、`memory.json`、`memory-local/`、用户旧 JSON 记忆保留磁盘但不读取、不迁移、不清理、不注入。
- 移除或替换旧测试：`test_memory_graph.py`、`test_memory_reranker.py`、`test_vector_memory.py`、`test_session_note.py`。

## 8. 三端一致性与测试

- CLI、TUI、网页都通过共享的 `run_user_turn` / `arun_user_turn` 完成路径写会话、触发记忆更新；会话列表都读 SQLite。
- 启动顺序统一：加载指令缓存 → 初始化记忆管理器加载索引 → 后台启动会话清理 → 装配提示。
- 测试只用临时目录、临时 SQLite、`--mock` 和脚本模型；不联网、不新增依赖。证明命令在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
