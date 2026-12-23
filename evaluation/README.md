# 任务完成率

公开任务集里，和本项目最接近的是 [SWE-bench Lite](https://www.swebench.com/lite.html)：300 道真实 GitHub 问题，完成的定义是修复后该失败的测试通过、原来通过的测试仍然通过。跑完整集需要 Docker 和对应仓库的检出。

这里用同一条判定，放了 4 道本机可跑的 Python 修复题。每题有一份带缺陷的起始代码、一份隐藏测试、一份参考修复。Agent 看不到隐藏测试。起始代码必须失败，改完后测试通过才算完成。这 4 道题的完成率不是 SWE-bench 分数。

完成率 = 通过题数 / 题目数。完整评测同时给出从头完成率，以及打断后续跑的任务完成通过率。

```powershell
python -m evaluation --check
python -m evaluation --mock
python -m evaluation
python -m evaluation --full
python -m evaluation --task fix_last_n
```

`--check` 只验证参考修复，不调用模型。`--mock` 走离线脚本模型，用来确认流程能跑完。`python -m evaluation` 用 `.env` 里的接口跑 4 道从头修复题。`--full` 在此之上再跑全部打断格子（4 题 × 3 个停住点 × 6 个条件），两份通过率都打印出来。结果写在 `evaluation/results/latest.json` 和 `evaluation/results/continuity.json`。

## 打断后的恢复

同一批题再做成中断现场。磁盘上的文件比起始代码多退了一步。可以留下的东西有四样：会话里的任务消息、图里还没执行的 `read_file`（带思考块）、写检查点里的起始字节、项目记忆里的任务说明。条件决定留下哪些。

| 条件 | 留下的东西 |
|---|---|
| `empty` | 只有退步后的工作区 |
| `transcript` | 会话消息 |
| `half_turn` | 图检查点里的待执行调用 |
| `rewind` | 写检查点，先执行 rewind |
| `memory` | 新会话，只注入笔记 |
| `full` | 上面四样都留 |

停住点有三种：`half_turn`、`bad_write`、`new_session`。报告先给三个通过率，再按「条件 × 停住点」展开。

- 任务完成通过率：全部格子里，隐藏测试通过的比例。
- 现场已恢复时的任务完成率：状态恢复成功的格子里，模型做完的比例。
- 现场缺失时的任务完成率：状态没有回来的格子里，模型做完的比例。

状态恢复不调用被测模型。半轮要看到待执行的 `read_file` 和思考块。写坏要在 rewind 之后文件字节与检查点一致。换会话要在项目记忆里找到任务说明。脚本不代写修复。

任务完成才调用模型，从该条件的现场继续。起始测试必须失败，结束后隐藏测试通过才算完成。

```powershell
python -m evaluation --full
python -m evaluation --continuity
python -m evaluation --continuity --live
```

`--continuity` 只做状态恢复。`--continuity --live` 只跑打断后的任务完成。`--full` 把从头修复和全部打断格子一起跑完。`--live` 和 `--full` 不带 `--mock` 时使用 `.env` 里的接口。

## 端到端延迟

一次样本是 `run_user_turn` 的墙钟时间：用户消息进入，模型可以读 `note.txt`，再给出回复。第一轮是预热，不进入分位。P99 用最近秩：时长从小到大排列，取覆盖至少 99% 样本的那个值。`--mock` 不调用 `.env` 里的接口，得到的是本地回路，不能写成模型延迟。

```powershell
python -m evaluation.latency --samples 100 --mock
python -m evaluation.latency --samples 30
```

结果写在 `evaluation/results/latency.json`，stdout 有 `p50`、`p95`、`p99`。

## 记忆召回

固定 25 条项目笔记、25 条干扰笔记、50 个问题。每个问题只有一条金标。指标是 `recall@5`：金标出现在前 5 条里的比例。同一套笔记跑两遍。前一遍是融合检索。后一遍把融合结果里会返回的笔记，加上稠密检索不设 0.3 门槛的前 15 名，一起交给对话模型重排，模型只保留 5 条。25 道词汇题和笔记共享区分度高的词。25 道改写题不共享这些词，要靠向量编码器。

```powershell
python -m evaluation.recall
python -m evaluation.recall --sparse
```

`--sparse` 关掉 MiniLM。默认会加载 `all-MiniLM-L6-v2`，这一步走系统代理。重排序使用 `.env` 里的对话模型。结果写在 `evaluation/results/recall.json`，里面有 `before` 和 `after`。

## SWE-bench Lite

官方子集的入口是 `python -m evaluation.swebench`。`python -m evaluation` 仍然只跑上面的 4 道本地题和打断评测。本地完成率不能写成 SWE-bench 的 resolved rate。

数据集是本地 JSONL，命令本身不下载 300 道题。不带 `--run` 不会调用模型。`--run` 才使用 `.env` 里的 `MICROCODE_MODEL`。`--no-hints` 不把数据集里的 `hints_text` 写进提示。`--mock` 用离线模型把流程跑完，空 patch 仍写入 predictions。`--official` 把已有的 predictions 交给官方 harness，需要本机 Docker 和已安装的 `swebench`；这一步不调用模型。在 Windows 上，这个子进程会把脚本写成 LF，避免容器里的 bash 把回车符当成命令的一部分。官方报告出来之后，stdout 才有 `resolved:`。聚合报告从当前目录挪到 `evaluation/reports/{model}.{run_id}.json`。

```powershell
python -m evaluation.swebench --dataset PATH --list
python -m evaluation.swebench --dataset PATH --limit 100 --seed 0 --write-ids PATH
python -m evaluation.swebench --dataset PATH --ids PATH --mock --predictions PATH
python -m evaluation.swebench --dataset PATH --ids PATH --run --no-hints --predictions PATH
python -m evaluation.swebench --predictions PATH --official --run-id ID --dataset-name NAME
```

`--list` 只打印选中的 `instance_id`。`--write-ids` 把同一份名单写入文件。同时给出 `--ids` 时按名单取，`--limit` 不再生效。检出目录默认是 `evaluation/work/`。同一仓库已经检出时就地重置到 `base_commit`，不再先删掉再克隆；新克隆失败时保留原目录，并把原因写入 stderr 和 `summary.json` 的 `error_messages`。`predictions.jsonl` 和同目录的 `summary.json` 写在 `--predictions` 指向的位置；放在 `evaluation/results/` 下时不会被提交。没有官方 `report.json` 时，摘要里没有 `resolved`。
