# 给谁用，以及上线之后怎么变准

使用者是正在这个工作区里改代码的人。MicroCode 省掉的是三件重复的事：翻目录和读文件、把修改写回去、跑测试看结果。写文件和跑命令仍然要人点 Yes、Always、Edit 或 No。命令工具名是 `Bash`，经过系统 shell 执行，并保留流式输出、取消、`cwd`、后台收取和现有超时。Hook 只能追加拒绝，不能代替审批。`/undo` 和 `/rewind` 只恢复文件，不改对话。Worktree 子 Agent 改的是隔离副本；主会话 `/undo` 不恢复 Worktree 内文件。团队队员改的是各自 Worktree；普通 `Agent` 路径不变。

下面这些不交给代理：

- `git push`、改写已有提交历史
- 写入 `.env`
- 路径走出启动时的工作区

网页是卡通外观的三栏工作台。左栏列出当前工作区会话、当前会话的普通子 Agent 和活动团队；中栏显示主会话对话，选中队员时只读显示其 transcript；右栏承载审批、主仓库文件编辑、会话改动、普通子 Agent 的状态/摘要/结果，以及队员 Worktree 的路径、分支、未合并改动、Diff 和只读文件。查看子 Agent 或队员不会取消或替换 Lead 当前回合；选中普通子 Agent 时中栏仍是主会话，选中队员时输入框禁用，发消息要先回到 Lead 视图再由 Lead 调用 `SendMessage`。网页不能保存回队员 Worktree，主仓库 `/api/file` 也拒绝写入 `.microcode/worktrees/`；`/api/tree` 仍只列主仓库文件。左栏只在有普通子 Agent 或活动团队时显示对应节点，进程重启不会把旧团队目录恢复成活动团队，但可用 `TeamDelete` 传入 `team_name` 清理这些遗留团队及其队员 Worktree。状态统一使用 `Idle`、`Working`、`Waiting`、`Stopped`、`Failed`、`Done`。全屏 TUI 仍是默认终端界面，不加三栏或卡通外观；命令行、TUI、网页共用同一套工具与审批语义，graph 和 loop 路径保持同样语义。历史规格 01-15 的验收记录不改写。

命令行走同一套回合；以 `/` 开头并且能对上本地命令或工具快捷方式的行不经过模型。未知斜杠命令提示 `/help`，不交给模型。文件 `PROMPT` 命令先构造提示词，再进入普通模型回合。Skill 的 `/<name>` 按 `inline` 或 `fork` 执行，不再一律把 SOP 当 `PROMPT` 提示词。

## 一轮请求怎么查

网页上一次 `POST /turns` 的 `turn_id` 会写进工作区的 `.microcode/turns.jsonl`。命令行自己生成一个 turn id。同一轮里的模型调用、工具、审批或提问等待、子代理都带这个 id。模型行和工具行有 `duration_ms`。接口返回了用量时，模型行还有 `input_tokens` 和 `output_tokens`；每次成功模型调用后事件流也会发出一次 `usage` 事件，包含本次与累计 token、调用次数、模型标签及 `estimated`。所有路径（串行、并行只读、plan-only 拦截、未知工具、工具异常）的 `tool_result` 事件都携带非负整数 `duration_ms`。子代理的行多一个 `via`。子 Agent 不能再开 `Agent`。plan-only 下只放行只读的 Explore / Plan。

同一模型响应中的工具调用按模型返回顺序切分为有序批次：相邻的并发安全只读调用合并为并行批，其他调用各自单独串行；批次与批内顺序严格等于模型顺序，后面的读调用不会越过前面的写调用。`list_files`、`file_tree`、`read_file`、`grep_files`、`find_symbols`、`find_references`、`ToolSearch` 声明并发安全，非后台且 `subagent_type` 为 `explore` / `plan` 的 `Agent` 条件安全；`Bash`、`git`、MCP 与未声明工具默认串行。`TurnState` 维护有序批次队列，`model_node` 只调度首批，`after_model` 仅在当前批为至少 2 个安全调用时通过 `Send("run_tool", ...)` 并行扇出，`tool_node` 与 `join_tools` 完成当前批后继续下一批，全部批次完成才回到模型；`max_steps` 仍按模型轮次计数。连续 3 次未知工具调用，或连续 3 次相同 `toolName + json.dumps(input, sort_keys=True, ensure_ascii=False)` 且结果为失败的调用达到阈值时，第 3 次结果写回消息、发出 `tool_result` 并写入 tape 后立即结束回合：不再调用模型、不执行同一响应中尚未执行的后续批次；tape 记录 `stop(loop_detected)`，事件流发出 `stop(reason="loop_detected")` 与 `final`，持久化助手说明。未知工具计数排除隐藏 MCP 工具的“先 ToolSearch”提示，任何已知工具结果会重置未知计数，成功结果会重置失败计数，键顺序不同视为同一失败签名。同步 `loop` 引擎复用同一 `loop_guard` 规则，2 次以内异常仍返回错误结果让模型自我修正。`loop_detected` 通过 `turn_status` 映射到现有状态词 `Failed`，说明为 `Stopped after repeated abnormal tool calls`。

查看最慢的三步和失败的工具：

```powershell
python scripts/trace_report.py
```

参数是工作区目录，省略时用当前目录。

## 项目指令、会话和记忆怎么持久化

项目指令从三层 `MICROCODE.md` 读取：`<workspace>/MICROCODE.md`、`<workspace>/.microcode/MICROCODE.md`、`$MICROCODE_HOME/MICROCODE.md`（未设置时 `~/.microcode/MICROCODE.md`）。项目根层在前，项目配置层其次，用户级最后，非空层用空行拼接。独占行 `@include <相对路径>` 会展开，行内出现 `@include` 不处理；根文件算第 1 层，最多 5 层；同一顶层展开链共用一个已访问绝对路径集合以拦截环路；项目级 include 必须留在工作区内，用户级 include 必须留在用户根内。越界、深度超限和环路会保留原行并追加警告注释；二进制文件（前 512 字节含 `\x00`）跳过并告警；缺失文件静默移除。结果默认按工作区和用户根缓存，显式刷新才重读，读取异常整体降级为空字符串，不影响启动。

系统提示用 `PromptModule` 槽位装配：`base=10`、`environment=20`、`plan-mode=70`（仅 `plan_only=True`）、`custom-instructions=80`、`init=90`、`long-term-memory=100`、`skills=110`、`deferred-mcp=120`、`compact-hint=130`，按优先级升序拼接并跳过空模块。`environment` 包含规范化绝对工作目录、操作系统名称与默认 shell（POSIX `/bin/sh`、Windows `cmd.exe`），不含日期、时间、时间戳或随机值，相同环境下字节稳定。`plan-mode` 说明只读规划约束与越权拦截，同时保留节点级 `plan_only` 硬拦截。当前本地日期以 `Current date: YYYY-MM-DD (Weekday)` 仅追加到发给模型的请求副本中最后一条 `user` 消息末尾（默认图引擎与同步 `loop` 引擎一致），不修改会话历史、SQLite、tape、事件、UI 文本或系统提示，跨天仅请求副本日期变化、系统提示前缀逐字节不变。`/init` 只写 `.microcode/INIT.md`，不覆盖三层 `MICROCODE.md`。

会话写入 `<workspace>/.microcode/sessions.sqlite`，表为 `sessions` 与 `messages`；数据库使用 WAL 和 `synchronous=FULL`，每条消息单独提交并更新 `updated_at`、`size_bytes`、标题和模型名。会话 ID 是本地时间 `YYYYMMDD-HHMMSS-xxxx`，工具结果溢写到 `.microcode/sessions/<id>/tool-results/`。压缩在单个事务里先写一条 `type='compact'` 标记行，再写压缩后的消息；写入失败回滚且不中断回合。`graph.sqlite` 只保留 LangGraph 检查点，恢复会话不再用图线程消息覆盖 SQLite。旧 `.microcode/sessions/*.json` 留在磁盘但不读取、不迁移、不删除。

TUI 的 `/resume` 打开选择器，列出当前工作区 SQLite 会话并按 `updated_at` 倒序，标题截断到 50 字符，空标题回退会话 ID，模型为空显示 `default`；搜索按标题、ID、模型大小写不敏感过滤，支持上下键、退格、Enter 和 Esc。运行中提交 `/resume` 提示“请等待当前任务完成”；`RESUMING` 期间拒绝发起新回合。CLI `--resume [id]` 与 `/session` 复用同一数据源。恢复只读取最后一个 `compact` 标记之后的消息，跳过损坏行，并从调用前截断末尾孤立工具调用；token 超过自动压缩阈值时先压缩；最后一条消息距当前超过 6 小时时追加暂停提醒。恢复后继续写同一个会话 ID。启动时后台清理超过 30 天的会话行及会话目录，按 ID 前 15 位解析本地时间，旧格式 ID 和旧 `.json` 不参与，单个清理失败不影响其余。

长期记忆改为两级 Markdown 笔记：项目级 `<workspace>/.microcode/memory/`，用户级 `~/.microcode/memory/`（尊重 `MICROCODE_HOME`）。笔记分 `user_preference`、`correction_feedback`、`project_knowledge`、`reference_material` 四类，文件名 `<type>_<slug>.md`，frontmatter 至少含 `type / title / created / updated`。每级 `MEMORY.md` 索引行是 `- [<type>] <title> — <描述>`，注入前项目级在前、用户级在后，整体超过 25KB 时按 UTF-8 字节截断并追加 `(index truncated)`；只注入索引，不注入笔记正文。每 5 个成功回合或用户消息含 `记住 / 记忆 / 别忘 / remember / memo` 时触发后台更新，失败或取消回合不触发；更新使用当前会话同一 provider/model，请求不传工具定义，同一工作区串行加锁，失败只记日志且不重试。模型返回 `create / update / delete` JSON 数组，应用到文件和索引；单级索引超过 200 行或 25KB 时调用同一模型合并/淘汰，一次维护后仍超限则按行和字节截断，不删除未淘汰的笔记。旧向量、图谱、重排、稀疏检索和旧 JSON 记忆已退役，旧 `memory.json` 不读取、不注入；`/memory` 只读展示两级索引，`/memory add` 与 `/memory search` 不再提供。

## 改完之后怎么知道有没有变好

评测不靠打开页面手问几句。本地 4 道题看隐藏测试：起始代码必须失败，改完后通过才算完成。SWE-bench Lite 的子集另走 `python -m evaluation.swebench`。`--no-hints` 时提示里只有 issue 正文，不放入数据集的 `hints_text`。官方分数要等 Docker 里的 harness 跑完 `FAIL_TO_PASS` 和 `PASS_TO_PASS`，stdout 出现 `resolved:` 之后才有。本地 4 题的通过率不是这个 resolved rate。

同一次改动前后，对照同一份 `instance_id` 名单的 `summary.json`：`empty_patches`、`errors`、以及官方跑完之后的 `resolved`。名单、`seed` 和 `include_hints` 不变，两个数字才能放在一起看。

一轮请求的延迟看 `python -m evaluation.latency` 的 P99，预热不计入。`--mock` 只量本地回路。记忆连续性用 `python -m evaluation.continuity` 验证：在临时工作区写入两级笔记和 `MEMORY.md` 索引，确认下一次提示能读到索引且不包含笔记正文；不再使用向量召回率或重排对比指标。
