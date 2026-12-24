# 任务 01 证明 - Layer 1 工具结果预算、溢写和稳定替换

## 任务摘要

本任务把压缩逻辑拆到独立模块 `microcode/context/`。每轮先做 Layer 1：单条工具结果超过 50_000 字符就溢写，未替换结果合计超过 200_000 时从最大的开始溢写。80000 字符不再触发压缩。溢写文件改为 `.microcode/tool-results/{toolUseId}.txt`，用独占创建，已存在则不覆盖。预览继续使用 `[compacted]` 和头尾，并按 `toolUseId` 记住替换文本。清理只删除当前对话不再引用的溢写文件。压缩模块只返回 messages 和边界信息，不写 session 文件。

`/compact` 的强制 Layer 2、Token 自动线和状态栏改造留给后续父任务。本任务仍保留 `force=True` 的本地裁剪，作为 `/compact` 在 Layer 2 接通前的退路。

## 本任务证明了什么

- 单条超过 50_000 字符时，即使上下文 Token 远低于自动线，也会写出 `{toolUseId}.txt`，消息变成 `[compacted]` 头尾预览。
- 多条均未超过 50_000、但合计超过 200_000 时，先溢写最大的一条。
- 同一 `toolUseId` 在下一轮得到完全相同的预览文本。
- 以 `[compacted]` 开头的旧 stub 不会被二次包装；旧路径仍指向已有文件。
- 当前 messages 仍引用的溢写文件不会被清理；不再引用的文件可以删除。
- 独占创建遇到已存在文件时不覆盖原文。
- 图路径在模型看到历史前就会做 Layer 1 溢写。
- 全量 pytest 通过，权限、取消、超时、MCP 等既有回归未被这次改动打断。

## 证据摘要

- `pytest tests/test_compact.py tests/test_context_alignment.py -q`：20 passed。
- 全量 `pytest -q`：641 passed。
- 临时目录演示：单条超 50_000 后写出 `demo-1.txt`，stub 含头尾和路径；压缩模块没有写出 session 文件；已存在的 `keep-id.txt` 仍是 `original-bytes`。

## 证据：Layer 1 回归测试

**证明内容：** 现有压缩测试已改成 Layer 1 预算；新建对齐测试覆盖任务 1.0 列出的溢写、聚合、稳定预览、旧 stub、按引用清理和独占创建。

**为何重要：** 这是任务 1.0 的主证明。80000 阈值、按天数清理和“最近一轮不压缩”都不再作为 Layer 1 行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_compact.py tests/test_context_alignment.py -q
```

**结果摘要：** 20 个测试全部通过。

```text
....................                                                     [100%]
20 passed in 1.16s
```

覆盖的关键用例：

- `test_single_result_over_50k_spills_even_when_tokens_are_low`
- `test_aggregate_over_200k_spills_largest_first`
- `test_replaced_preview_is_stable_across_turns`
- `test_old_compacted_stub_is_not_rewrapped`
- `test_cleanup_keeps_files_mentioned_in_messages`
- `test_exclusive_create_does_not_overwrite`
- `test_char_threshold_80000_no_longer_triggers`
- `test_run_user_turn_compacts_before_model_sees_history`

## 证据：临时目录中的单条溢写和独占创建

**证明内容：** 在系统临时目录里构造超过 50_000 字符的工具结果，压缩后对话只留预览，完整正文落到 `{toolUseId}.txt`。随后对已存在文件再次独占创建，原文不被覆盖。

**为何重要：** 规格要求溢写文件名、预览格式和独占创建都能在测试之外直接看到。演示不读取 `.env`，也不调用真实模型。

**命令：**

```powershell
.\.venv\Scripts\python.exe -c "<在临时目录调用 compact_context 和 persist_tool_result>"
```

**结果摘要：** 预览以 `[compacted]` 开头，保留 HEADMARK / TAILMARK，路径为 `.microcode/tool-results/demo-1.txt`。磁盘文件与原文一致。压缩过程没有写出 session 文件。已存在文件内容仍是 `original-bytes`。

```text
cwd_is_temp= True
compacted= 1
spilled= 1
layer= layer1
stub_prefix= [compacted]
stub_has_head= True
stub_has_tail= True
saved_path_in_stub= True
file_matches= True
session_files= []
exclusive_kept= original-bytes
```

## 证据：全量回归

**证明内容：** 仓库约定的全量 pytest 在 Layer 1 落地后仍然通过。

**为何重要：** 图路径、loop 路径和 `/compact` 目前仍通过兼容入口 `microcode.agent.compact` 调用新模块。全量回归用来确认这次替换没有打断现有回合、会话和网页命令。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 641 个测试全部通过。

```text
........................................................................ [ 11%]
........................................................................ [ 22%]
........................................................................ [ 33%]
........................................................................ [ 44%]
........................................................................ [ 56%]
........................................................................ [ 67%]
........................................................................ [ 78%]
........................................................................ [ 89%]
.................................................................        [100%]
641 passed in 137.77s (0:02:17)
```

## 审阅结论

任务 1.0 的 Layer 1 已经可演示：超预算工具结果会溢写到 `{toolUseId}.txt`，对话里留下稳定的 `[compacted]` 头尾预览，旧 stub 和仍被引用的文件会保留。按用户要求，本次没有提交 git；无关的规格 04 / 05 / 06 和 HF 代理改动也没有改动。
