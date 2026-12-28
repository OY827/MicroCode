# 任务 02 证明 - SQLite 会话存档与写入器

## 任务摘要

本任务把会话存储改为 `<workspace>/.microcode/sessions.sqlite`，包含 `sessions` 与 `messages` 两张表及索引。连接启用 `journal_mode=WAL`、`synchronous=FULL`、`foreign_keys=ON` 和 busy timeout。`SessionWriter` 持有连接与锁，`append` / `append_many` 在单事务内插入消息行并刷新 `sessions.updated_at`、`size_bytes`、标题和模型；`replace` 在同一事务内先写入 `type='compact'` 标记行，再写入压缩后的消息；异常时回滚。

会话 ID 使用本地时间 `YYYYMMDD-HHMMSS-xxxx`（4 位随机十六进制），创建时检查 SQLite 唯一性与会话目录碰撞。`SessionStore` 保留保存、加载、列表、摘要与 replay 接口但只读写 SQLite，旧 `.json` 会话保留磁盘且被忽略。新增 `Conversation` 容器，支持可选的 `on_append` / `on_replace` 回调，回调异常不会中断消息列表。工具结果溢写目录改为 `.microcode/sessions/<id>/tool-results/`。`graph.sqlite` 仅保留 LangGraph 检查点，恢复时不覆盖 SQLite 会话消息。

## 本任务证明了什么

- 新会话 ID 匹配 `^\d{8}-\d{6}-[0-9a-f]{4}$`；连续创建 20 个会话 ID 不重复；工具结果目录为 `.microcode/sessions/<id>/tool-results/`。
- 新建数据库的 `journal_mode` 为 `wal`、`synchronous` 为 `2`（FULL）；`sessions` 与 `messages` 表列完整。
- `append` / `append_many` 提交后，不关闭写连接，另开连接即可查到已提交行和更新后的统计字段，证明逐条提交落盘。
- `append` 与 `append_many` 注入异常后事务回滚，不留下半批消息。
- `replace` 生成的 `compact` 标记行位于压缩后消息之前；在压缩消息插入阶段注入异常后事务回滚，无新增 compact 行也无半批消息。
- `Conversation` 的追加和替换各触发对应回调一次；不传回调时行为与普通列表一致；回调抛错不影响列表操作。
- `SessionStore` 元数据字段（权限模式、plan、checkpoint、usage、激活技能、once hooks、状态/原因等）可经 `meta` 往返；`list_summaries` 按 `updated_at` 倒序，过滤旧格式 ID 与坏行。
- 坏 `raw` JSON 行和缺失 `role` 行被跳过；末尾孤立 `assistant_tool_call` / `tool_result` 被截断，完整调用与结果对保留。
- 新写会话不生成 `.microcode/sessions/<id>.json`；旧 `.json` 文件仍留在磁盘且不被列表或加载读取。
- 损坏的会话库列出返回空列表，保存不抛到主循环，加载给出明确 `ValueError`；无 `.microcode/` 的目录自动建库。
- 恢复不采用 `graph.sqlite` 线程消息覆盖 SQLite 消息。
- SQLite 单条消息提交中位耗时实测 **0.599 ms**，低于 10ms 门槛，因此保持 `synchronous=FULL`，未降为 `NORMAL`。

## 证据：任务 2.0 证明测试

**证明内容：** 会话 ID、SQLite 布局、WAL/FULL、逐条可见、事务回滚、compact 标记顺序、回调、旧文件忽略、失败隔离与提交耗时实测。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_session_writer.py tests/test_session_store.py tests/test_compact.py tests/test_web_sessions.py -q --tb=short -s
```

**结果摘要：** 46 个测试全部通过；`test_commit_latency_is_recorded` 输出单条提交中位耗时 `0.599 ms`。

```text
...........median append commit: 0.599 ms
............
46 passed in 4.38s
```

**同步级别结论：** 实测中位耗时 0.599ms（15 次追加测量），稳定低于 10ms，按要求保留 `PRAGMA synchronous=FULL`。
