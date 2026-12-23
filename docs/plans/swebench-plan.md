# Plan：SWE-bench Lite 评估入口

依据：`docs/specs/swebench-spec.md`。本文件把实现拆成阶段。每阶段结束都要先过该阶段的评估，再进入下一阶段。不写实现。

阶段 8 是人在本机做的官方冒烟，不作为合并条件。阶段 0 到 7 完成，且 Spec 第 6 节的单元与冒烟通过，即可合并。

全程不改 `evaluation/harness.py` 的函数签名和 CLI、不改 `evaluation/continuity.py`、不改 `evaluation/tasks/`、不改 `microcode/`、不改 `pyproject.toml` 的依赖。

## 阶段 0：登记 issue

状态：已完成。[issue #1](https://github.com/OY827/MicroCode/issues/1)。

目标：Spec 第 1 节有一个真实 issue 可对应。仓库当时 issues 为空，不使用虚构编号。

产出：GitHub issue，标题 `Add a SWE-bench Lite subset runner that emits official predictions`。URL 和编号已写回 Spec 第 1 节。

评估：

- issue 页面能打开，正文指向 `docs/specs/swebench-spec.md`。已核对。
- Spec 里出现该编号，且没有别的编号。已核对。

## 阶段 1：读入与抽样

状态：已完成。`tests/test_swebench_eval.py` 与 `tests/test_evaluation_harness.py` 共 7 passed。

目标：从本地 JSONL 得到稳定、可复现的子集。此阶段不调用模型，不克隆仓库。

产出：`evaluation/swebench.py` 中的 `SwebenchError`、`SweInstance`、`load_instances`、`select_instances`。`tests/test_swebench_eval.py` 中对应测试。

评估：对应 Spec 验收 1–4 与 `limit` 边界。

- `seed=0` 得到 `a1,a2,b1`，`seed=1` 得到 `a2,a3,b2`，同一输入两次结果相同。
- 11 个仓库、每仓库至少 9 题、`limit=100`、`seed=0`：长度为 100，每个仓库至少 9 题。
- 未知 `instance_id` 的异常消息包含该 id。给出名单时 `limit` 不改变结果。
- 重复 `instance_id`、缺字段、空文件、文件不存在，`load_instances` 抛 `SwebenchError`，消息含路径。
- `limit=0` 报错。`limit` 大于题数时按 `(repo, instance_id)` 返回全部。
- 测试不访问网络。

## 阶段 2：prompt 与 predictions

状态：已完成。`tests/test_swebench_eval.py` 与 `tests/test_evaluation_harness.py` 共 9 passed。

目标：题面不泄漏标准答案，输出文件是官方三键 JSONL。没有官方报告时摘要里不出现 resolved。

产出：`build_prompt`、`SweInstanceResult`、`write_predictions`，以及写出 `summary.json` 的函数。

评估：对应 Spec 验收 5、8 与摘要边界。

- prompt 含 `problem_statement`。gold `patch`、`test_patch`、`FAIL_TO_PASS`、`PASS_TO_PASS` 的文本不在 prompt 里。
- `hints_text` 只有空白时，prompt 不含 `Hints:`。非空时含该标题。
- 空白 `problem_statement` 不调用 runner，结果为 `model_patch=""`、`error=empty problem_statement`。
- `write_predictions` 每行恰有 `instance_id`、`model_name_or_path`、`model_patch` 三个键，顺序固定。空 patch 仍占一行。UTF-8，每行以换行结束。
- 文件中不出现 API key。`--mock` 的模型名为 `microcode-mock`。
- 尚无官方报告时，`summary.json` 含 `dataset`、`seed`、`limit`、`model_name_or_path`、`instances`、`empty_patches`、`test_files_touched`、`errors`，且没有 `resolved` 键。

## 阶段 3：从本地 git 取 patch

状态：已完成。`tests/test_swebench_eval.py` 与 `tests/test_evaluation_harness.py` 共 12 passed。

目标：在临时检出上收集模型改动，包括未跟踪的新文件。测试文件上的改动保留并计数。二进制 diff 变成该题的错误，不中断下一题。

产出：`capture_patch`，以及根据 diff 路径设置 `test_files_touched` 的规则。测试在临时目录 `git init`，不执行 `git clone`。

评估：对应 Spec 验收 6、7 与二进制边界。

- 修改已跟踪文件后，diff 含该文件名和新内容。
- 新增未跟踪文件后，diff 含该新文件。实现路径是 `git add -A` 再 `git diff --cached`，测试断言没有新的 commit。
- 工作区无改动时返回 `""`。
- diff 含 `tests/test_x.py` 时 `test_files_touched` 为 true，且 `model_patch` 仍含该文件。
- diff 含 `Binary files` 时该题 `error` 非空、`model_patch` 为 `""`，下一条仍有结果。
- 测试进程的 git 命令不包含 `git config`。

## 阶段 4：批量执行

状态：已完成。`tests/test_swebench_eval.py` 与 `tests/test_evaluation_harness.py` 共 14 passed。`evaluation/harness.py` 无改动。

目标：按题准备目录、调用已有 `evaluation.harness.run_agent_on`、再取 patch。单题失败记入该题并继续。默认准备函数克隆 GitHub；测试注入 `preparer` 和 `runner`，不走网络。

产出：`prepare_workspace`、`run_instances`。`.gitignore` 增加 `evaluation/work/`。

评估：对应 Spec 验收 9 与「测试不克隆 GitHub」。

- 注入的 runner 让第二题抛错：第一题和第三题仍有 patch，第二题 `model_patch==""` 且 `error` 以异常类名开头。
- `prepare` 或 `capture_patch` 抛错时同样只记该题。
- 用本地 bare 仓库代替 GitHub：`prepare_workspace` 的可替换实现能检出指定 commit。checkout 失败时该题 `error` 非空。
- 收集到的子进程命令里没有 `git clone https://github.com`。
- 不读取 `.env`，不调用真实模型。默认 runner 只有在未注入 runner 时才引用 `run_agent_on`，本阶段测试全部注入 runner。
- `evaluation/harness.py` 的 diff 为空。

## 阶段 5：命令行

状态：已完成。`tests/test_swebench_eval.py`、`tests/test_evaluation_harness.py` 与 `tests/test_continuity_eval.py` 共 25 passed。`python -m evaluation --check` 为 `4/4`。

目标：`python -m evaluation.swebench` 能列名单、写 id 文件、在 `--mock` 下写出 predictions。没有动作参数不会调用模型。`--run` 与 `--mock` 不能同时使用。

产出：`main(argv) -> int`，使 `python -m evaluation.swebench` 进入该函数。`python -m evaluation` 仍进入 `evaluation.harness`。

评估：对应 Spec 验收 12 与第 6 节命令冒烟。

- 不带 `--list`、`--write-ids`、`--mock`、`--run`、`--official` 时退出码 2。
- `--run --mock` 同时出现时退出码 2。
- `--dataset` 指向小 JSONL，`--list --limit 100 --seed 0` 的 stdout 与 `select_instances` 的 id 一致，且不调用 runner。
- `--write-ids` 写出的行与 `--list` 相同。
- `--ids` 中有未知 id 时退出码 2，消息含该 id。
- `--mock --predictions evaluation/results/swebench-mock.jsonl` 写出三键 JSONL；行数等于选中题数；空 patch 保留。此冒烟注入 runner，或使用 `MockModelAdapter`，不断言模型改对了文件。
- 抽中的题全部在准备阶段失败时，`--mock` 退出码 1。
- `python -c "import evaluation.harness"` 之后 `sys.modules` 不含 `evaluation.swebench`。
- `python -m evaluation --check` 仍是 `4/4`。
- `pytest tests/test_evaluation_harness.py tests/test_continuity_eval.py` 通过。

## 阶段 6：衔接官方 harness

状态：已完成。`tests/test_swebench_eval.py`、`tests/test_evaluation_harness.py` 与 `tests/test_continuity_eval.py` 共 30 passed。

目标：拼出官方命令并解析 `report.json`。缺 Docker 或缺 `swebench` 时退出 2，保留已有 predictions。不把这两个包写入 `pyproject.toml`，函数本身不 `import swebench`。

产出：`official_argv`、`read_resolved`、`ResolvedReport`，以及 `--official` 分支。

评估：对应 Spec 验收 10、11。

- `official_argv` 含 `python`、`-m`、`swebench.harness.run_evaluation`、`--dataset_name`、`--split`、`test`、`--predictions_path`、`--run_id`、`--instance_ids` 和每个给定 id。参数列表不含 `--modal`。默认数据集名是 `SWE-bench/SWE-bench_Lite`。传入 `--dataset-name` 时原样使用，不做替换。
- `--official` 且探测到 Docker 失败，或 `import swebench` 失败：退出码 2，stderr 写明缺哪一项，predictions 文件字节不变。测试替换探测函数，不执行真实 `docker`。
- `--official` 缺少 `--run-id` 时退出码 2。
- 一份结构正确的 `report.json` 经 `read_resolved` 得到 `resolved`、`submitted` 和 `resolved_ids`。文件缺失或结构不对时抛 `SwebenchError`。
- 仅当 `--official` 且 `read_resolved` 成功，stdout 含 `resolved: {resolved}/{submitted}`，`summary.json` 增加 `resolved` 与 `resolved_ids`。
- 官方进程退出码非 0 时，本进程退出码 1。

## 阶段 7：文档与合并前回归

状态：已完成。pytest 30 passed。`python -m evaluation --check` 输出含 `4/4`。

目标：读者能区分本地 4 题和 SWE-bench 分数，并按 Spec 第 6 节把阶段 1–6 一次跑完。

人工对照：

- `evaluation/README.md` 写明入口 `python -m evaluation.swebench`，并写明本地 4 题通过率不是 SWE-bench 分数。示例覆盖 `--list`、`--write-ids`、`--mock`、`--run`、`--official`，并写明不带 `--run` 不会调用模型。
- `evaluation/harness.py` 与 `evaluation/continuity.py` 的计分和 CLI 未改。
- `microcode/` 未改。`pyproject.toml` 的依赖列表没有 `swebench`、`datasets`、`docker`。
- `build_prompt` 只使用 `problem_statement` 和 `hints_text`，不拼入 gold patch 或测试名单。
- `.gitignore` 含 `evaluation/work/`。

产出：`evaluation/README.md` 新的一节。人工对照清单在本阶段勾完。

评估：

- README 写明入口是 `python -m evaluation.swebench`，并写明本地 4 题通过率不是 SWE-bench 分数。命令示例覆盖 `--list`、`--write-ids`、`--mock`、`--run`、`--official`。写明不带 `--run` 不会调用模型。
- 人工确认：`evaluation/harness.py` 与 `evaluation/continuity.py` 无行为改动；`microcode/` 无改动；`pyproject.toml` 依赖列表没有 `swebench`、`datasets`、`docker`；prompt 组装没有拼入 gold patch 或测试名单；`.gitignore` 含 `evaluation/work/`。
- 一次跑完：

```powershell
python -m pytest tests/test_swebench_eval.py tests/test_evaluation_harness.py tests/test_continuity_eval.py
python -m evaluation --check
```

- `--check` 输出含 `4/4`。pytest 覆盖 Spec 验收 1–12。

## 阶段 8：官方冒烟（不阻塞合并）

状态：已完成。`pytest-dev__pytest-6116`，predictions 使用官方 gold patch（`model_name_or_path` 为 `gold`），不是 MicroCode 模型分数。stdout 为 `resolved: 1/1`，退出码 0。没有调用模型，没有跑 100 道或 300 道。

目标：在人确认 Docker 可用、并且愿意承担一次模型费用之后，用 1 道题走通「predictions → 官方 harness → resolved 行」。本次冒烟没有调用模型，用的是已经写好的 gold patch。

评估：

- 使用一份已经写好的小 JSONL，`--official --run-id` 只带 1 个 `instance_id`。已用 `evaluation/results/phase8-gold.jsonl`、`--run-id microcode-phase8`。聚合报告是 `evaluation/reports/gold.microcode-phase8.json`，`resolved_ids` 为 `pytest-dev__pytest-6116`。`evaluation/results/summary.json` 含 `resolved` 与 `resolved_ids`。
- Docker 或 `swebench` 缺失时退出码仍为 2，predictions 仍在。由阶段 6 的测试覆盖，本阶段未再拆掉 Docker。
- 出现官方报告之后，stdout 才有 `resolved:`。本机第一次得到 `resolved: 0/1`：Windows 把 `eval.sh` 写成 CRLF，容器里的 bash 把 `\r` 当成命令的一部分。`evaluation/_lf_site/sitecustomize.py` 只放进这个官方子进程的 `PYTHONPATH`，文本文件改为 LF。同一份 JSONL 重跑后为 `resolved: 1/1`，FAIL_TO_PASS 两条通过，PASS_TO_PASS 无失败。
- 本阶段不跑 100 道，也不跑 300 道。若要实跑子集，另发命令，并在报告里写明 `instance_id` 名单、`seed` 和 `MICROCODE_MODEL`。
