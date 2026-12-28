# Spec 16 验证报告 - 记忆与提示词对齐

## 概览

- 规格：`docs/specs/16-spec-memory-alignment/16-spec-memory-alignment.md`
- 问题澄清：`docs/specs/16-spec-memory-alignment/16-questions-1-memory-alignment.md`（全部按推荐项 2A 执行）
- 任务清单：`docs/specs/16-spec-memory-alignment/16-tasks-memory-alignment.md`（单元 1.0–4.0，4 个父任务、44 项子任务已全部勾选）
- 验证日期：2026-12-28
- 结论：**通过**。全部单元证明测试与全量回归均通过；旧记忆系统与相关测试已删除；`pyproject.toml` 未新增依赖。合并前审阅发现的 3 处会话/恢复边界问题已修复并补回归测试。

## 证明测试结果

| 单元 | 证明文件 | 命令 | 结果 |
| --- | --- | --- | --- |
| 1.0 指令加载与模块化系统提示 | `16-proofs/16-task-01-proofs.md` | `pytest tests/test_instructions.py tests/test_memory.py tests/test_project_init.py -q --tb=short` | 24 passed in 2.20s |
| 2.0 SQLite 会话存档 | `16-proofs/16-task-02-proofs.md` | `pytest tests/test_session_writer.py tests/test_session_store.py tests/test_compact.py tests/test_web_sessions.py -q --tb=short -s` | 46 passed in 4.38s |
| 3.0 /resume、恢复与 30 天清理 | `16-proofs/16-task-03-proofs.md` | `pytest tests/test_resume.py tests/test_tui.py tests/test_repl.py tests/test_web_sessions.py -q --tb=short` | 66 passed in 11.27s |
| 4.0 自动笔记、旧记忆退役与三端集成 | `16-proofs/16-task-04-proofs.md` | `pytest tests/test_memory_notes.py tests/test_repl.py tests/test_tui.py tests/test_web_turns.py tests/test_status.py tests/test_project_init.py -q --tb=short` | 69 passed in 15.42s |

性能证明测试单独结果：

- 指令加载 50 个 `@include` 冷加载：经并行 include 读取优化后冷运行约 35ms（`tests/test_instructions.py::test_instruction_loading_is_fast` 通过，阈值 200ms）。
- SQLite 单步提交（`synchronous=FULL`、WAL）：中位延迟 0.599ms，低于 5ms 问题 2A 阈值（保留 2A 全部设置，未改用 `NORMAL`）。
- `/resume` 50 个会话列表查询：4.995ms，低于 100ms 阈值。

## 全量回归

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

**结果：**

```text
890 passed in 279.86s (0:04:39)
```

退出码 0，无失败、无跳过（`-q` 汇总）。

## 实现要点核对

### 单元 1.0：指令与提示词装配

- 三层 `MICROCODE.md` 加载与 `@include`：相对路径、深度上限 5、环检测、越出工作区与二进制文件拒绝并记录警告；冷加载 50 个 include 低于 200ms。
- `.microcode/INIT.md` 作为 `init` 模块单独注入，`/init` 仅写 INIT.md，不覆盖 MICROCODE.md。
- 模块化系统提示按 `base(10) → custom-instructions(80) → init(90) → long-term-memory(100) → skills(110) → deferred-mcp(120) → compact-hint(130)` 顺序装配；长期记忆只注入两级 `MEMORY.md` 索引。

### 单元 2.0：SQLite 会话持久化

- 数据位于 `<workspace>/.microcode/sessions.sqlite`，启用 WAL 与 `synchronous=FULL`；每条消息独立提交；支持按步骤追加与 compact 边界替换（写入 `type='compact'` 标记）。
- 工具结果溢出到 `.microcode/sessions/<session-id>/tool-results/`，按会话隔离并记录引用；压缩后清理过期溢出文件。
- 破坏性写入或内存更新失败场景均有回退路径；SQLite 不可用时降级为内存会话并给出告警。

### 单元 3.0：/resume、恢复与清理

- TUI `/resume` 提供交互选择器：大小写不敏感子串搜索（标题/ID/模型）、上下键导航、Enter 恢复、Esc 取消。
- 恢复会话：超过 token 阈值先压缩；清洗末尾孤立工具调用；距上次活动超过 6 小时追加暂停提示。
- 启动时后台线程清理 30 天前会话，按会话 ID 时间戳判断；清理失败只记录日志不阻塞启动。

### 单元 4.0：自动笔记与旧记忆退役

- 两级 Markdown 笔记目录：项目级 `.microcode/memory/` 与用户级 `$MICROCODE_HOME/memory/`（默认 `~/.microcode/memory/`）；四类笔记带 YAML frontmatter，文件名 `<type>_<slug>.md`；索引行 `- [<type>] <title> — <description>`。
- 索引注入按项目级在前、用户级在后，仅注入索引行；总长度超过 25KB 时按 UTF-8 字节安全截断并追加 `(index truncated)`；单级索引超 200 行或 25KB 触发一次合并请求，仍超限时截断并告警，不删除笔记文件。
- 自动更新在每 5 个成功回合或命中关键词（记住/记忆/别忘/remember/memo）时后台触发；请求不携带工具定义；使用当前会话 provider/model；失败静默不重试；与 `/compact` 并发安全。
- 旧能力已删除：`microcode/memory/vector.py`、`graph.py`、`reranker.py`、`note.py`，旧测试 `test_vector_memory.py`、`test_memory_graph.py`、`test_memory_reranker.py`、`test_session_note.py`，以及 `evaluation/recall.py`；`/memory add` 与 `/memory search` 退役；`/memory` 只读展示索引；`microcode/` 无旧模块导入。
- `README.md` 与 `docs/design.md` 已同步新能力说明；历史规格文件未回写。

## 交付文件清单（主要）

- 代码：`microcode/workspace/instructions.py`、`microcode/agent/prompt.py`、`microcode/session/writer.py`、`store.py`、`conversation.py`、`resume.py`、`microcode/tui/chrome.py`、`keys.py`、`state.py`、`app.py`、`microcode/memory/store.py`、`updater.py`、`microcode/server/app.py`、`turns.py`、`microcode/app/main.py`、`microcode/app/repl.py` 等。
- 测试：`tests/test_instructions.py`、`test_prompt.py`、`test_sqlite_session.py`、`test_session_compaction.py`、`test_resume.py`、`test_memory_notes.py` 及更新后的 TUI/Web/REPL 测试。
- 文档：本报告及 `16-proofs/` 下四份任务证明；任务清单全部勾选。

## 合并前审阅记录（2026-12-28）

合并前审阅独立复核了四个单元的实现与测试，发现并修复以下边界问题，随后重新运行全部证明命令与全量回归：

1. **网页首轮会话写入产生伪造的 compact 边界**：`_prepare_user_turn` 首次插入系统消息时未把系统消息纳入逐条追加，回合结束 `SessionStore.save` 因前缀不一致回退到 `replace`，在 `messages` 表中额外写入 `type='compact'` 标记。修复：新插入的系统消息随首条用户消息一起追加；`SessionStore.save` 识别系统提示刷新，在同一行更新系统消息并追加后续消息，不再误触发整段替换。
2. **TUI `/resume` 恢复成功后状态未复位**：Enter 恢复会话后 `state.status` 停留在 `RESUMING`。修复：`/resume` 命令处理完成后统一复位为 `Idle`，并在 `tests/test_resume.py` 增加断言。
3. **网页读取会话与运行中回合竞争恢复副作用**：`GET /api/sessions/{id}` 在回合仍写入 SQLite 时也会执行恢复流程（可能预压缩、追加暂停提示或清理 graph 线程）。修复：存在活动回合时跳过恢复副作用，仅返回当前会话与回合状态；同时增加网页首轮会话无 compact 标记及刷新不重复写入的回归测试。
4. 补强 `/resume` 选择器上下键循环导航断言，并在 `tests/test_session_store.py` 增加系统提示更新与追加不触发 compact 标记的用例。

本次审阅后复跑结果：单元 1.0 24 passed、单元 2.0 46 passed、单元 3.0 66 passed、单元 4.0 69 passed；全量回归 **890 passed in 279.86s**。审阅未发现 CRITICAL 或 HIGH 问题；工作区仍有规格 15 的未提交改动及 `.cursor/`、`evaluation/reports/`、`mcp-server.pid` 等本地未跟踪产物，合并提交时需按范围排除。
