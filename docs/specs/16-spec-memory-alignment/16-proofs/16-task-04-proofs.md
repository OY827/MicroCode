# 任务 04 证明 - 自动笔记、旧记忆退役与三端集成

## 任务摘要

本任务把长期记忆重写为两级独立 Markdown 笔记：项目级 `<workspace>/.microcode/memory/`，用户级 `$MICROCODE_HOME/memory/`（未设置 `MICROCODE_HOME` 时 `~/.microcode/memory/`）。笔记分为 `user_preference`、`correction_feedback`、`project_knowledge`、`reference_material` 四类，文件名 `<type>_<short_slug>.md`，带 YAML frontmatter（至少 `type / title / created / updated`，含 `description`）。标题无可用 ASCII 时回退 `note_<8位哈希>`；拒绝路径分隔符、`..` 和越出 memory 目录的路径。

每级维护 `MEMORY.md` 索引，行格式 `- [<type>] <title> — <一句话描述>`，写索引与笔记使用临时文件 + `os.replace` 原子替换。启动时和每次更新后读取两级索引，注入时项目级在前、用户级在后，只注入索引不注入正文；拼接结果超过 25KB 时按 UTF-8 字节安全截断并追加 `(index truncated)`。单级索引超过 200 行或 25KB 时触发维护请求，让同一模型返回合并/淘汰操作；一次维护后仍超限则按行和 UTF-8 字节截断并记录告警，不删除未淘汰的笔记文件。

`microcode/memory/updater.py` 实现每会话成功回合计数与关键词 `记住 / 记忆 / 别忘 / remember / memo`（大小写不敏感）触发；取消或失败回合不触发。触发后使用当前会话同一 provider/model 发起不含工具定义的请求；同步入口使用后台线程，异步入口使用独立 asyncio task；同一工作区加锁串行；失败只记日志、不重试、不中断主回合。LLM 返回 JSON 数组 `create / update / delete`，空数组无写入，非法 JSON 或非法操作忽略并记日志；同名 `create` 按 `update` 处理。

CLI/TUI 共用的 `run_user_turn` 和网页使用的 `arun_user_turn` 都在 `_finish_user_turn` 接入触发，成功且未取消时传入消息快照；并发 `/compact` 只共享快照，不修改当前消息列表或 SQLite。旧向量、稀疏、图谱、精排、一行式 session note 模块及对应旧测试已删除；`/memory` 无参数只读展示两级索引，`/memory add` 与 `/memory search` 退役；`/init` 只写 `.microcode/INIT.md`。`README.md` 与 `docs/design.md` 已更新新能力说明。

## 本任务证明了什么

- 四类笔记各生成 `<type>_<slug>.md`，frontmatter 含类型、标题、描述、创建/更新时间；`MEMORY.md` 行符合规定格式；项目级在 `.microcode/memory/`，用户级在用户根 `memory/`。
- 两级索引同时存在时注入顺序为项目级在前、用户级在后，且只包含索引行，不包含笔记正文；超过 25KB 时输出 UTF-8 字节长度不超过上限并以 `(index truncated)` 结尾。
- 连续 4 个成功回合不触发，第 5 个触发并重置计数；关键词“记住 / 记忆 / 别忘 / remember / memo”均立即触发；`success=False` 不计数也不触发。
- 同步入口后台线程和异步入口 asyncio task 均可应用代码围栏 JSON；请求仅为 system + user 两条消息且不含 `tools` 字段。
- LLM 抛错只记日志且只调用一次（无重试），主回合仍返回结果；非法 JSON 和非法 action/level/type 操作不写入任何内容。
- `create / update / delete` 操作同步更新笔记文件、frontmatter 与索引；`update` 保留 `created`；空数组无写入；越界文件名被拒绝。
- 索引超过 200 行时触发第二次合并请求并应用返回操作；合并失败时仍截断到 200 行且保留未淘汰笔记文件。
- 记忆更新与 `/compact` 并发执行：更新只读传入快照并写 memory 目录；压缩结果按 compact 边界写入 SQLite，消息列表不被记忆笔记污染。
- 真实同步回合路径 `run_user_turn`（CLI/TUI 共用）与异步路径 `arun_user_turn`（网页）都在含关键词时调度记忆更新并生成笔记；下一次系统提示包含索引标题而不包含笔记正文。
- 兼容仅实现 `next` 的旧脚本模型和仅实现 `anext` 的异步模型：分别通过同步/异步回退路径完成更新，同时真实 LangChain 适配器优先走 `next_without_tools`。
- 旧 `memory.json` 存在时不注入、不被新管理器读取；`/memory add`、`/memory search` 不再执行写入或检索，只返回用法；`/init` 只写 `.microcode/INIT.md` 且不覆盖 `MICROCODE.md`。
- `microcode/memory/vector.py`、`graph.py`、`reranker.py`、`note.py` 及 `tests/test_vector_memory.py`、`test_memory_graph.py`、`test_memory_reranker.py`、`test_session_note.py` 已删除；运行时代码无旧模块引用；`pyproject.toml` 未新增依赖。
- `README.md` 与 `docs/design.md` 已描述三层 `MICROCODE.md` 与 `@include`、SQLite 会话与工具结果目录、`/resume` 与 30 天清理、两级自动笔记与索引注入、旧记忆退役。

## 证据：任务 4.0 证明测试

**证明内容：** 四类笔记与 frontmatter、索引直注、触发计数与关键词、JSON 操作、后台线程与 asyncio task、无工具请求、失败静默不重试、索引超限合并与截断、与 `/compact` 并发安全、旧记忆隔离、三端触发路径、`/init` 与状态展示。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_memory_notes.py tests/test_repl.py tests/test_tui.py tests/test_web_turns.py tests/test_status.py tests/test_project_init.py -q --tb=short
```

**结果摘要：** 69 个测试全部通过（其中 `tests/test_memory_notes.py` 11 个）。

```text
.....................................................................    [100%]
69 passed in 15.42s
```

## 证据：旧能力退役与依赖检查

**证明内容：** 旧向量/图/精排/note 模块和旧测试已删除，运行时不再导入；`/memory add` 与 `/memory search` 不再有实现分支；`pyproject.toml` 无新增依赖。

**结果摘要：**

- 删除文件：`microcode/memory/vector.py`、`microcode/memory/graph.py`、`microcode/memory/reranker.py`、`microcode/memory/note.py`、`tests/test_vector_memory.py`、`tests/test_memory_graph.py`、`tests/test_memory_reranker.py`、`tests/test_session_note.py`、`evaluation/recall.py`。
- 对 `microcode/` 搜索旧模块导入与 `/memory add` / `/memory search` 分支无匹配。
- `git status` 显示 `pyproject.toml` 未修改，依赖清单未新增。

## 证据：全量回归

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

**结果摘要：** 见 `docs/specs/16-spec-memory-alignment/16-validation-memory-alignment.md` 的“全量回归”章节；最终全量结果记录在验证报告中。
