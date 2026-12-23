# 任务 04 证明 - 三端取消与现有超时并存

## 任务摘要

本任务让 CLI、TUI、网页都能在模型生成中、工具执行中、审批或提问等待中取消当前轮。取消后本轮以用户取消结束：已完成的工具结果保留，未完成的调用记为取消。同步工具若不能立刻停下，本轮仍尽快结束，晚到结果不再改写已经结束的会话。现有工具超时保持不变，并与取消可以区分。Ctrl+C 仍能结束当前轮，终止原因与取消相同。

## 本任务证明了什么

- 模型生成中取消后，本轮以用户取消结束，后续工具不再执行。
- 工具执行中取消后，已完成结果保留，未完成调用记为取消；晚到结果不改写本轮消息。
- 取消后会话仍可继续对话，没有把未完成写入记成成功。
- 审批等待中取消后本轮结束，且这次等待不会被当成批准。
- 现有工具超时仍然有效，超时文案与取消文案不同。
- 网页在回合进行中、即使不在等待决定，也可以取消。
- 现有 Ctrl+C / `KeyboardInterrupt` 仍能结束当前轮，终止原因是 `cancelled`。
- 全量测试通过，`pyproject.toml` 依赖没有变化。网页构建成功。

## 证据摘要

- `pytest tests/test_turn_cancel.py` 的四个证明子集都通过。
- 超时子集通过 10 个测试。
- 网页取消子集通过 4 个测试。
- 中断回归通过 4 个测试。
- 任务 4.8 规定套件通过 73 个测试。
- 全量 `pytest` 通过 531 个测试。
- `pyproject.toml` 没有改动。
- `web/` 下 `npm run build` 成功。
- 浏览器里回合进行时出现 Cancel，审批等待中点 Cancel 后文件没有被写入，三栏布局保持不变。

## 证据：模型生成中取消

**证明内容：** 模型生成中发出取消后，本轮以用户取消结束，且不再执行后续工具。

**为何重要：** 这是生成阶段的取消，不能等到工具已经开始。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_turn_cancel.py -k cancel_during_model -q
```

**结果摘要：** 生成中取消用例通过。

```text
.                                                                        [100%]
1 passed, 3 deselected in 1.16s
```

## 证据：工具执行中取消

**证明内容：** 工具执行中发出取消后，已完成结果保留，未完成调用记为取消。晚到的同步结果不再改写已经结束的本轮。

**为何重要：** 取消要保留已经做完的步骤，同时不能让还在跑的工具事后改写会话。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_turn_cancel.py -k cancel_during_tool -q
```

**结果摘要：** 工具中取消用例通过。

```text
.                                                                        [100%]
1 passed, 3 deselected in 1.46s
```

## 证据：取消后会话仍可继续

**证明内容：** 取消后会话消息和已完成工具结果仍可继续对话，且没有半截未记录的成功写入。

**为何重要：** 取消不能把会话写坏，下一轮还要能接着聊。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_turn_cancel.py -k session_consistent -q
```

**结果摘要：** 会话一致性用例通过。

```text
.                                                                        [100%]
1 passed, 3 deselected in 2.95s
```

## 证据：审批等待中取消

**证明内容：** 审批等待中取消后本轮结束，且不会把这次等待当成批准。

**为何重要：** 取消和拒绝批准不是同一件事，更不能被当成同意写入。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_turn_cancel.py -k cancel_during_wait -q
```

**结果摘要：** 等待中取消用例通过。

```text
.                                                                        [100%]
1 passed, 3 deselected in 0.96s
```

## 证据：现有超时仍然有效

**证明内容：** 现有工具超时仍然有效，且超时失败与用户取消可以区分。

**为何重要：** 取消是另一条终止路径，不能替换已经落地的超时。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_timeout.py tests/test_tools.py -k timeout -q
```

**结果摘要：** 10 个超时用例通过。

```text
..........                                                               [100%]
10 passed, 27 deselected in 4.07s
```

## 证据：网页在非等待状态也能取消

**证明内容：** 网页在非等待状态下也能取消当前轮，不再只能得到“当前不在等待决定”的拒绝。

**为何重要：** 网页取消以前只在审批或提问等待时有效。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_turns.py tests/test_web_decisions.py -k cancel -q
```

**结果摘要：** 4 个网页取消用例通过。浏览器里发送消息后，进行中会出现 Cancel；审批卡片上的 Cancel 能结束等待，且 `notes.md` 没有被创建。文件树、编辑区和对话区仍是三栏。

```text
....                                                                     [100%]
4 passed, 10 deselected in 1.66s
```

## 证据：Ctrl+C 与取消终止原因一致

**证明内容：** 现有 Ctrl+C / `KeyboardInterrupt` 仍能结束当前轮，并与新的取消终止原因一致。

**为何重要：** 命令行和 TUI 已有的中断不能被新取消路径改掉。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_errors.py -k interrupt tests/test_lc_graph.py -k interrupt -q
```

**结果摘要：** 4 个中断回归通过。

```text
....                                                                     [100%]
4 passed, 14 deselected in 1.02s
```

## 证据：任务回归套件、全量测试和网页构建

**证明内容：** 任务 4.8 和 4.9 列出的测试通过，依赖文件没有变化，网页构建成功。

**为何重要：** 父任务完成要求全量回归，并确认没有顺手改依赖。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_turn_cancel.py tests/test_tool_timeout.py tests/test_tools.py tests/test_tool_errors.py tests/test_lc_graph.py tests/test_web_turns.py tests/test_web_decisions.py -q
.\.venv\Scripts\python.exe -m pytest -q
npm run build
```

**结果摘要：** 规定套件 73 个测试通过。全量 531 个测试通过。`pyproject.toml` 无改动。`npm run build` 成功。

```text
........................................................................ [ 98%]
.                                                                        [100%]
73 passed in 9.31s
```

```text
........................................................................ [ 13%]
........................................................................ [ 27%]
........................................................................ [ 40%]
........................................................................ [ 54%]
........................................................................ [ 67%]
........................................................................ [ 81%]
........................................................................ [ 94%]
...........................                                              [100%]
531 passed in 94.95s (0:01:34)
```

```text
> web@0.0.0 build
> vite build

vite v8.4.1 building client environment for production...
✓ 17 modules transformed.
dist/index.html                   0.45 kB │ gzip:  0.29 kB
dist/assets/index-DyJeSF7j.css    8.13 kB │ gzip:  2.31 kB
dist/assets/index-D-b-Umwl.js   236.68 kB │ gzip: 73.44 kB

✓ built in 191ms
```

## 审阅结论

任务 4.0 已经让默认图路径在生成、执行和等待中响应取消。已完成结果保留，未完成调用记为用户取消。超时和 Ctrl+C 的现有行为仍然有效。
