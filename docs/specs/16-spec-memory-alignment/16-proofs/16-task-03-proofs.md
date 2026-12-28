# 任务 03 证明 - `/resume` 选择器、恢复流程和 30 天清理

## 任务摘要

本任务注册本地命令 `/resume`，在 `ScreenState` 上增加 `SessionState`（`IDLE / RUNNING / RESUMING`）及选择器状态字段。空闲时 `/resume` 进入 `RESUMING` 并从 SQLite 读取 `list_summaries()`；运行中提交 `/resume` 输出“请等待当前任务完成”且不打断回合；`RESUMING` 期间拒绝发起新 run 和其他命令；Esc 取消回到 `IDLE`。TUI 覆盖层显示搜索框、选中高亮和会话项：标题截断到 50 字符含省略号，无用户消息回退会话 ID，展示相对时间、模型标签（空显示 `default`）和人类可读体积；过滤对标题、ID、模型做大小写不敏感匹配，支持上下键、退格、Enter 和 Esc。

恢复流程从最后一个 `type='compact'` 标记之后读取消息，跳过坏 `raw` JSON 行，截断末尾孤立工具调用与多余工具结果；估算 token 超过 `auto_compact_threshold()` 时先压缩；最后消息早于当前时间 6 小时以上时追加暂停提醒；恢复后显示“已恢复会话 `<id>`，共 `<N>` 条消息”，后续消息追加到同一 SQLite 会话。30 天清理在后台线程按会话 ID 前 15 位本地时间判断，删除过期 SQLite 行和会话目录，跳过旧格式 ID 与旧 `.json`，单会话失败隔离。启动顺序统一为加载并缓存指令 → 初始化记忆管理器并加载索引 → 后台启动清理 → 提示装配。

## 本任务证明了什么

- `/resume` 空闲进入 `RESUMING`，列表仅来自 SQLite，按 `updated_at` 倒序；旧 `.json` 不展示。
- 标题截断、`default` 模型标签、相对时间、体积格式和大小写不敏感过滤（标题/ID/模型）正确；选择器按键支持上下移动、字符输入、退格、Enter 恢复、Esc 取消。
- 运行中 `/resume` 输出“请等待当前任务完成”，不进入选择器、不打断当前回合；`RESUMING` 状态拒绝发起 run。
- 恢复从最后 compact 之后读取，坏行被跳过，末尾孤立工具调用与多余工具结果被移除；恢复后追加消息写入同一会话，不删除其他会话与旧 `.json`。
- 超过 token 阈值时恢复触发预压缩；6 小时内不追加暂停提醒，超过 6 小时追加包含“暂停”和小时数的提醒，并保留原始消息。
- 30 天清理删除 31 天前会话行和目录，保留 29 天内会话、旧格式 ID 和旧 `.json`；单个会话删除抛错时其他会话仍被清理；后台清理线程为 daemon 且可等待结束。
- 恢复后不再用 `graph.sqlite` 线程消息覆盖 SQLite 消息。
- 启动顺序断言前 5 个事件严格为 `instructions → memory → index → cleanup → prompt`，提示装配拿到指令与索引文本。
- N1 性能：50 个会话的 `/resume` 列表查询实测 **4.995 ms**，低于 500ms 门槛。

## 证据：任务 3.0 证明测试

**证明内容：** `/resume` 命令、状态互斥、选择器交互与过滤、列表展示、恢复截断与压缩、6 小时提醒、同库续写、30 天清理、启动顺序与 50 会话列表性能。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_resume.py tests/test_tui.py tests/test_repl.py tests/test_web_sessions.py -q --tb=short
```

**结果摘要：** 66 个测试全部通过。

```text
..................................................................       [100%]
66 passed in 11.27s
```

## 证据：50 会话列表查询耗时

**证明内容：** N1 要求 50 个会话的 `/resume` 列表查询不超过 500ms。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_resume.py::test_resume_list_query_is_fast_for_fifty_sessions -q -s
```

**结果摘要：** 实测 4.995ms，1 个测试通过。

```text
list_summaries(50) took 4.995 ms
.
1 passed in 2.36s
```

## 证据：UI 状态机

**证明内容：** `SessionState` 枚举含 `IDLE / RUNNING / RESUMING`；渲染函数在 `RESUMING` 时输出选择器覆盖层；提交运行中 `/resume` 与 `RESUMING` 期间命令均被互斥规则拦截。

**结果摘要：** `tests/test_resume.py` 的 `test_tui_resume_selector_state_filtering_and_restore`、`test_tui_resume_busy_and_resuming_reject_new_commands` 与 `tests/test_tui.py` 相关状态测试通过。`microcode/tui/app.py` 在 `RESUMING` 状态渲染 `render_resume_selector`，`microcode/tui/keys.py` 在选择器状态下捕获按键。
