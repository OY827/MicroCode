# Spec：SWE-bench Lite 评估入口

状态：待实现。本文件只规定契约，不含实现。

## 1. 目标

本地测评用「起始失败、改完后隐藏测试通过」这条规则，但题目只有 `evaluation/tasks/` 里的 4 道小题。这个数字不能当作 SWE-bench 分数。

本模块要解决的问题：用 MicroCode 对 [SWE-bench Lite](https://www.swebench.com/lite.html) 的一个可复现子集出官方格式的 `predictions.jsonl`，并在本机具备 Docker 与 `swebench` 时，把这份文件交给官方 harness 得到 resolved rate。resolved 的定义沿用官方：`model_patch` 应用后，`FAIL_TO_PASS` 通过，`PASS_TO_PASS` 仍然通过。判定发生在任务自己的容器里，不在 agent 工作区里用本地 pytest 代替。

本 Spec 对应 [issue #1](https://github.com/OY827/MicroCode/issues/1)，标题为 `Add a SWE-bench Lite subset runner that emits official predictions`。

默认子集是 100 道，用固定 `seed` 按仓库分层抽出，并允许用 `instance_id` 名单复现同一次抽样。一次命令默认不调用模型，也不下载数据集。

## 2. 范围

新增：

- `evaluation/swebench.py`：读本地 JSONL、抽样、在临时 git 检出上跑已有 agent、写出 `predictions.jsonl`、拼官方 harness 命令、解析官方 `report.json`。
- `tests/test_swebench_eval.py`：不联网、不拉 Docker、不调用真实模型。
- `evaluation/README.md`：增加一节，写明新入口和「本地 4 题通过率不是 SWE-bench 分数」。

`python -m evaluation` 仍进入 `evaluation/harness.py`。SWE 入口是 `python -m evaluation.swebench`。

明确不改：

- `evaluation/harness.py` 里 `load_tasks`、`check_tasks`、`run_tasks`、`run_agent_on`、`main` 的参数与退出码。现有 `--check`、`--mock`、`--full`、`--continuity`、`--live` 行为保持。
- `evaluation/continuity.py` 与 `evaluation/tasks/`。
- `microcode/agent/`、`microcode/tools/`、`microcode/model/`、`microcode/memory/`、`microcode/session/`、`microcode/app/`。agent 仍通过现有 `run_agent_on` 调用。
- `pyproject.toml` 的 dependencies 与 dev extra。不把 `swebench`、`datasets`、`docker` 加进安装依赖。
- 模型估价表、备用 key、LangChain 迁移说明。
- 不把 SWE-bench 源码或 Lite 的 300 行数据抄进仓库。

运行产物放在 `evaluation/results/`（已在 `.gitignore`）和 `evaluation/work/`（实现时把 `evaluation/work/` 加入 `.gitignore`）。这两处都不提交。

## 3. 接口契约

### 3.1 数据集输入

只读本地 UTF-8 JSONL，一行一个官方 instance。实现至少读取这些字段：

| 字段 | 类型 | 用途 |
|---|---|---|
| `instance_id` | string | 主键 |
| `repo` | string | `owner/name`，用来分层，也是 clone 的 GitHub 路径 |
| `base_commit` | string | 检出点 |
| `problem_statement` | string | 交给模型的题面 |
| `hints_text` | string | 可空；非空时附在题面后 |
| `version` | string | 原样写入本地报告，不参与判定 |

`patch`、`test_patch`、`FAIL_TO_PASS`、`PASS_TO_PASS` 可以出现在文件里。它们不进入模型 prompt，也不由本模块在本地执行。

`load_instances(path: Path) -> list[SweInstance]`：

- 文件不存在、空文件、某行不是 JSON object、缺上述必填字段、`instance_id` 重复：抛 `SwebenchError`，消息里带路径和 `instance_id`（如果已经读到）。
- 不访问网络。

```python
@dataclass(frozen=True)
class SweInstance:
    instance_id: str
    repo: str
    base_commit: str
    problem_statement: str
    hints_text: str
    version: str
```

### 3.2 抽样

```python
def select_instances(
    instances: list[SweInstance],
    *,
    instance_ids: list[str] | None = None,
    limit: int | None = None,
    seed: int = 0,
) -> list[SweInstance]:
```

- 给出 `instance_ids` 时，按名单顺序返回。任一 id 不在数据集中，抛 `SwebenchError`，消息含这个 id。此时 `limit` 不参与选择。
- 未给名单且 `limit is None`：按 `(repo, instance_id)` 排序返回全部。
- `limit < 1`：抛 `SwebenchError`。
- `limit >= len(instances)`：返回全部，顺序同上。
- 其余情况按仓库名升序轮询分配名额。每一轮每个仍有剩余题目的仓库名额加 1，直到名额之和等于 `limit`。仓库内先按 `instance_id` 升序，再从 `seed % 该仓库题数` 处旋转，取该仓库名额。总顺序是仓库名顺序。
- 同一数据集、同一 `limit`、同一 `seed` 两次调用结果相同。

例：仓库 A 有 `a1,a2,a3`，仓库 B 有 `b1,b2`，`limit=3`。

- `seed=0` → `a1,a2,b1`（A 得 2，B 得 1；旋转起点都是 0）
- `seed=1` → `a2,a3,b2`

### 3.3 给模型的 prompt

```python
def build_prompt(instance: SweInstance) -> str:
```

正文是 `problem_statement`。`hints_text` 去空白后非空时，追加一段，标题为 `Hints:`。再追加固定说明：修改仓库使问题得到修复；不要改测试；隐藏测试不在工作区里。

prompt 中不得出现 `patch`、`test_patch`、`FAIL_TO_PASS`、`PASS_TO_PASS` 的内容。`problem_statement` 为空或只有空白：该题不调用模型，`model_patch` 为 `""`，`error` 写 `empty problem_statement`。

### 3.4 工作区与 patch

```python
def prepare_workspace(instance: SweInstance, destination: Path) -> Path:
```

在 `destination / instance_id` 检出 `https://github.com/{repo}.git` 的 `base_commit`。该目录已经是同一 origin 的 git 检出时，在原地 fetch、`checkout --detach`、`reset --hard`、`clean -fdx`，不先删除再克隆。否则克隆到同级临时目录，checkout 成功后再替换旧目录；克隆失败保留原目录。同一 `destination` 里已有相同 origin 时，用它做 `--reference --dissociate`。临时网络错误重试 3 次。不修改全局 git config，不 commit，不 push。checkout 失败时抛 `SwebenchError`。

```python
def capture_patch(workspace: Path) -> str:
```

在临时检出里执行 `git add -A`，再取相对当前 `HEAD`（即 `base_commit`）的 `git diff --cached`。不创建 commit。无改动时返回 `""`。diff 含 `Binary files` 时抛 `SwebenchError`。路径中含 `test` 或 `tests` 目录、或文件名以 `test_` 开头、或以 `_test.py` 结尾时，本地结果把 `test_files_touched` 设为 true，patch 仍原样保留。

单元测试用本地 `git init` 的仓库调用这两个函数的可替换实现，不克隆 GitHub。对外签名保持上面两个；测试通过向 `run_instances` 注入 `preparer` 和 `runner`，不走网络。

### 3.5 跑 agent

```python
def run_instances(
    instances: list[SweInstance],
    work_root: Path,
    *,
    mock: bool,
    model_name: str,
    preparer: Callable[[SweInstance, Path], Path] | None = None,
    runner: Callable[[Path, str], str] | None = None,
) -> list[SweInstanceResult]:
```

默认 `runner` 调用现有 `evaluation.harness.run_agent_on(workspace, prompt, mock=mock)`，不改这个函数。`run_agent_on` 已把会话 `permission_mode` 设为 `yes`。

单题 `prepare`、agent、`capture_patch` 的异常不中断整批：该题 `model_patch=""`，`error` 为 `{异常类名}: {消息}`，同一行写到 stderr，然后继续下一题。

```python
@dataclass(frozen=True)
class SweInstanceResult:
    instance_id: str
    model_patch: str
    test_files_touched: bool
    error: str
```

`model_name`：`--mock` 时为 `microcode-mock`；实跑时为调用方传入的模型名（来自 `MICROCODE_MODEL`）。不得写入 API key 或 base URL。

### 3.6 predictions.jsonl

```python
def write_predictions(results: list[SweInstanceResult], path: Path, *, model_name: str) -> None:
```

每行一个 JSON object，且只有这三个键，顺序固定：

```json
{"instance_id":"<id>","model_name_or_path":"<model_name>","model_patch":"<unified diff or empty string>"}
```

题数与 `results` 相同，包括空 patch。UTF-8，每行以换行结束。空 patch 保留，这样分母仍是抽中的题数；官方 harness 会把空 patch 视为未解决。

### 3.7 官方 harness

```python
def official_argv(
    predictions: Path,
    *,
    dataset_name: str,
    run_id: str,
    instance_ids: list[str],
) -> list[str]:
```

返回：

```text
python -m swebench.harness.run_evaluation
  --dataset_name <dataset_name>
  --split test
  --predictions_path <predictions>
  --run_id <run_id>
  --instance_ids <id...>
```

默认 `dataset_name` 为 `SWE-bench/SWE-bench_Lite`。不添加 `--modal`。本函数不导入 `swebench`，不启动进程。

`--official` 才执行该命令。执行前检查 `docker info` 成功且 `python -c "import swebench"` 成功。任一失败：进程退出码 2，stderr 说明缺哪一项，已写好的 `predictions.jsonl` 保留。

```python
def read_resolved(report_path: Path, *, submitted: int) -> ResolvedReport:
```

```python
@dataclass(frozen=True)
class ResolvedReport:
    resolved: int
    submitted: int
    resolved_ids: tuple[str, ...]
```

只从官方 `report.json` 读取已解决的 `instance_id`。文件缺失或不是预期结构：抛 `SwebenchError`。`submitted` 由调用方传入，等于 predictions 的行数。resolved rate 只在这份报告存在时打印，格式为 `resolved: {resolved}/{submitted}`。没有官方报告时，本地输出只含 `predictions` 行数、空 patch 数、`test_files_touched` 数和错误数，不打印 resolved rate。

### 3.8 命令行

```text
python -m evaluation.swebench --dataset PATH --list
python -m evaluation.swebench --dataset PATH --limit 100 --seed 0 --write-ids PATH
python -m evaluation.swebench --dataset PATH --ids PATH --mock --predictions PATH
python -m evaluation.swebench --dataset PATH --ids PATH --run --predictions PATH
python -m evaluation.swebench --predictions PATH --official --run-id ID --dataset-name NAME
```

| 参数 | 含义 |
|---|---|
| `--dataset` | 本地 JSONL |
| `--list` | 打印选中的 `instance_id`，不调用模型 |
| `--limit` | 抽样上限；与 `--ids` 同时出现时忽略 |
| `--seed` | 默认 `0` |
| `--write-ids` | 把选中的 id 每行一个写到文件 |
| `--ids` | 已有名单，一行一个 `instance_id` |
| `--mock` | 走 `run_agent_on(..., mock=True)` |
| `--run` | 才允许调用 `.env` 里的模型 |
| `--predictions` | 输出 JSONL 路径 |
| `--work` | 检出目录，默认 `evaluation/work` |
| `--official` | 调用官方 harness |
| `--run-id` | 传给官方 harness；`--official` 时必填 |
| `--dataset-name` | 传给官方 harness 的名字，默认 `SWE-bench/SWE-bench_Lite` |

没有 `--list`、`--write-ids`、`--mock`、`--run`、`--official` 之一时，打印用法并退出 2。`--run` 与 `--mock` 同时出现时退出 2。

退出码：

- `0`：`--list`、`--write-ids`、predictions 已写入，或官方进程正常结束。模型没改对题也是 0，分数写在报告里。
- `1`：官方进程非 0 退出，或抽中的题全部在准备阶段失败导致没有可提交 patch 且调用方使用了 `--run` / `--mock`。
- `2`：参数、数据集、未知 id、缺少 Docker / `swebench`。

本地摘要写到 `--predictions` 同目录的 `summary.json`：`dataset`、`seed`、`limit`、`model_name_or_path`、`instances`、`empty_patches`、`test_files_touched`、`errors`、`error_messages`。`include_hints` 只在调用方显式传入时写入，位于 `errors` 与 `error_messages` 之间。不含 resolved，除非本次是 `--official` 且 `read_resolved` 成功，那时增加 `resolved` 与 `resolved_ids`。`error_messages` 的每一项是 `instance_id: error`。结束时 stdout 再打印每一条 `error:`。

## 4. 验收标准

单元测试在 `tests/test_swebench_eval.py`，全部用内存或临时目录里的数据。

必须通过：

1. 第 3.2 节的 A/B 例子：`seed=0` 与 `seed=1` 的 id 序列与 Spec 一致；同一输入调用两次序列相同。
2. 11 个仓库、每仓库至少 9 题、`limit=100`、`seed=0`：结果长度为 100；每个仓库至少 9 题；名额按轮询规则可手算复核。
3. 未知 `instance_id` 的异常消息包含该 id。
4. 重复 `instance_id` 的 JSONL 在 `load_instances` 失败。
5. `write_predictions` 的每一行 `json.loads` 后键集合恰好是 `instance_id`、`model_name_or_path`、`model_patch`；空 patch 仍占一行。
6. 本地 git 仓库改一个已跟踪文件再 `capture_patch`，diff 含该文件名和新内容。新增一个未跟踪文件，diff 含该新文件。无改动时返回 `""`。
7. diff 碰到 `tests/test_x.py` 时 `test_files_touched` 为 true，且 `model_patch` 仍含该文件。
8. `build_prompt` 含 `problem_statement`；传入的 gold `patch` 文本不出现在 prompt 里。空白题面不调用 runner。
9. 注入的 runner 对第二题抛错时，第一题和第三题仍有 patch，第二题 `model_patch==""` 且 `error` 非空。
10. `official_argv` 含 `--predictions_path`、`--instance_ids` 和给定的每个 id，且不含 `--modal`。
11. Docker 探测被替换为失败时，`--official` 退出码为 2，已存在的 predictions 文件字节不变。
12. 不带动作参数时退出码为 2。`--run --mock` 同时出现时退出码为 2。

边界：

- `limit=0` 报错；`limit` 大于题数时返回全部。
- `hints_text` 只有空白时 prompt 不含 `Hints:`。
- 二进制 diff 使该题 `error` 非空、`model_patch` 为 `""`，下一条继续。
- `summary.json` 在没有官方报告时没有 `resolved` 键。
- 测试进程不访问网络：不调用 `load_dataset`，不执行 `docker`，不读取 `.env` 里的 key。`--mock` 路径使用注入 runner 或现有 `MockModelAdapter`，断言收集到的子进程命令里没有 `git clone https://github.com`。

既有测试仍须通过：

- `tests/test_evaluation_harness.py`
- `tests/test_continuity_eval.py`
- `python -m evaluation --check` 的完成率仍是 `4/4`，且该命令的导入链不导入 `evaluation.swebench`。

本 Spec 的验收不包含真跑 100 道或 300 道。那是实现合并之后、由人另发命令的事。

## 5. 约束与风险

不能碰：

- agent loop、图、ToolNode、工具注册、记忆检索、MCP、会话检查点的实现。
- 本地 4 题与打断评测的计分和 CLI。
- `git config`。克隆和 diff 只用子进程 git，工作目录限制在 `--work` 下面。
- 不要把 gold `patch` 写进工作区来冒充模型输出。
- 不要在日志、`summary.json`、predictions 里写入 API key。

兼容性：

- Python ≥ 3.11，与项目一致。
- 官方命令假定用户自己安装了 `swebench` 并能拉取对应镜像。缺少时退出 2，而不是在本仓库声明新依赖。
- Windows 上 git 需在 `PATH` 中。单元测试在临时目录 `git init`，不依赖已安装的 Docker。
- 现有 `evaluation/results/` 忽略规则继续覆盖新的 JSONL 和 `summary.json`。

风险：

- 实跑会按 `MICROCODE_MODEL` 计费。默认命令不带 `--run` 就不会打模型。文档写明 100 道 Flash / Pro 的费用是估算，不是本模块的输出。
- 模型改到测试文件时，官方 `test_patch` 可能冲突，该题会在官方报告里未解决。本模块保留这种 patch 并计数，不静默删掉测试改动。
- 浅克隆可能缺 `base_commit`。`prepare_workspace` 必须能取到该 commit；取不到就记入该题 `error`。
- 官方数据集仓库名历史中有 `princeton-nlp/SWE-bench_Lite` 与 `SWE-bench/SWE-bench_Lite`。传给 harness 的字符串以 `--dataset-name` 为准，默认用后者；本模块不对这个名字做静默替换。
- 空 patch 若被从 JSONL 里删掉，官方分母会变小。写入函数必须保留空行。

回滚：

- 删除 `evaluation/swebench.py`、`tests/test_swebench_eval.py`，撤掉 README 中对应一节和 `.gitignore` 里的 `evaluation/work/`。
- 不迁移会话，不改 `.microcode/` 的格式。回滚后 `python -m evaluation --check` 与打断评测按现有测试即为原行为。

## 6. 验证方式

实现完成后按这个顺序证明，前一步失败就不进入实跑。

静态与单元：

- `python -m pytest tests/test_swebench_eval.py tests/test_evaluation_harness.py tests/test_continuity_eval.py`
- `python -m evaluation --check`，输出含 `4/4`。
- `python -c "import evaluation.harness"` 成功，且该进程不导入 `evaluation.swebench`（在测试里用 `sys.modules` 断言）。

命令冒烟（仍不联网、不打模型）：

- `--dataset` 指向测试用的小 JSONL，`--list --limit 100 --seed 0`，stdout 的 id 与 `select_instances` 一致。
- `--mock --predictions evaluation/results/swebench-mock.jsonl`，检查三键、行数、空 patch。
- 不带动作参数，退出码 2。

人工检查点（实现者对照 diff，不自动化）：

- `evaluation/harness.py` 与 `evaluation/continuity.py` 无行为改动。
- `microcode/` 无改动。
- `pyproject.toml` 的依赖列表无 `swebench` / `datasets` / `docker`。
- prompt 组装处没有把 gold patch 或测试名单拼进去。
- `.gitignore` 含 `evaluation/work/`。

官方链路留到人在本机确认 Docker 可用之后，单独执行，不作为本 Spec 的合并条件：

- `--predictions` 用一份已经写好的小 JSONL，`--official --run-id` 指向其中 1 个 `instance_id`。
- Docker 或 `swebench` 缺失时退出码为 2，predictions 仍在。
- 只有出现官方 `report.json` 时，stdout 才出现 `resolved:`。
