# 任务 02 证明 - 读类并发、写类串行

## 任务摘要

本任务让默认图路径按读类和写类处理同一批工具。读类仍用现有只读名单。一批里有多个读类时，这些读类先并发；写类等读类全部结束后，再按原顺序串行。回填给模型的结果保持模型原来的调用顺序。只有一个工具，或没有可并发的多个读类时，仍按原来的方式执行。

## 本任务证明了什么

- 两个读类替身工具的执行时间重叠，回填顺序与调用顺序一致。
- 读类和写类混在同一批时，读类先完成，写类随后执行，回填顺序仍是调用顺序。
- 原来“整批只读可并发”的回归没有被破坏。
- `code_review`、`git`、`load_skill` 等名单外工具按写类串行，不进入读类并发。
- 单工具，以及只有一个读类的批次，仍按现有方式串行执行。

## 证据摘要

- `pytest tests/test_tool_batch.py` 的四个证明子集都通过。
- `pytest tests/test_lc_graph.py -k test_read_only_tools_run_in_parallel_and_keep_call_order` 通过。
- `pytest tests/test_tool_batch.py tests/test_lc_graph.py` 通过 15 个测试。

## 证据：读类并发

**证明内容：** 一批两个读类替身工具的执行时间重叠，且回填顺序与调用顺序一致。

**为何重要：** 这是“多个读类先并发”的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_batch.py -k read_parallel -q
```

**结果摘要：** 读类并发用例通过。

```text
.                                                                        [100%]
1 passed, 3 deselected in 1.06s
```

## 证据：混合批次

**证明内容：** 一批同时包含读类和写类时，读类先完成，写类随后按原顺序执行，回填顺序仍与调用顺序一致。

**为何重要：** 这是本次相对旧“整批只读才并发”规则的新行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_batch.py -k mixed_batch -q
```

**结果摘要：** 混合批次用例通过。

```text
.                                                                        [100%]
1 passed, 3 deselected in 1.02s
```

## 证据：原有整批只读并行

**证明内容：** 原来“整批只读可并发”的场景没有被破坏。

**为何重要：** 新分组规则不能把已经能并发的只读批次改坏。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_lc_graph.py -k test_read_only_tools_run_in_parallel_and_keep_call_order -q
```

**结果摘要：** 原有只读并行回归通过。

```text
.                                                                        [100%]
1 passed, 10 deselected in 0.94s
```

## 证据：写类名单

**证明内容：** `code_review`、`git`、`load_skill` 按写类串行，不进入读类并发。

**为何重要：** 读类仍只限现有六人名单，名单外一律当写类。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_batch.py -k write_class -q
```

**结果摘要：** 写类串行用例通过。

```text
.                                                                        [100%]
1 passed, 3 deselected in 1.11s
```

## 证据：单工具和单读类

**证明内容：** 只有一个工具，或该批没有可并发的多个读类工具时，仍按现有方式执行。

**为何重要：** 规格要求不要为这些批次强行并发。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_batch.py -k single_tool -q
```

**结果摘要：** 单工具和单读类用例通过。

```text
.                                                                        [100%]
1 passed, 3 deselected in 1.20s
```

## 证据：批次回归套件

**证明内容：** 新建批次测试和图路径回归一起通过。

**为何重要：** 这是任务 2.7 规定的完成命令。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_batch.py tests/test_lc_graph.py -q
```

**结果摘要：** 15 个测试通过。

```text
...............                                                          [100%]
15 passed in 2.41s
```

## 审阅结论

任务 2.0 已经让同一批工具先并发读类，再按原顺序串行写类，并且回填顺序仍与调用顺序一致。名单外工具没有被当成读类。
