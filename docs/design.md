# 给谁用，以及上线之后怎么变准

使用者是正在这个工作区里改代码的人。MicroCode 省掉的是三件重复的事：翻目录和读文件、把修改写回去、跑测试看结果。写文件和跑命令仍然要人点 Yes、Always、Edit 或 No。命令工具名是 `Bash`，经过系统 shell 执行，并保留流式输出、取消、`cwd`、后台收取和现有超时。Hook 只能追加拒绝，不能代替审批。`/undo` 和 `/rewind` 只恢复文件，不改对话。Worktree 子 Agent 改的是隔离副本；主会话 `/undo` 不恢复 Worktree 内文件。团队队员改的是各自 Worktree；普通 `Agent` 路径不变。

下面这些不交给代理：

- `git push`、改写已有提交历史
- 写入 `.env`
- 路径走出启动时的工作区

网页是三栏，不是单独的聊天框。左栏是文件树，中间是正在看的文件，右栏是这一轮对话和审批。对话放在旁边，是因为改动要落在当前文件上，人还要能改完再保存。命令行走同一套回合；以 `/` 开头并且能对上本地命令或工具快捷方式的行不经过模型。未知斜杠命令提示 `/help`，不交给模型。文件 `PROMPT` 命令先构造提示词，再进入普通模型回合。Skill 的 `/<name>` 按 `inline` 或 `fork` 执行，不再一律把 SOP 当 `PROMPT` 提示词。

## 一轮请求怎么查

网页上一次 `POST /turns` 的 `turn_id` 会写进工作区的 `.microcode/turns.jsonl`。命令行自己生成一个 turn id。同一轮里的模型调用、工具、审批或提问等待、子代理都带这个 id。模型行和工具行有 `duration_ms`。接口返回了用量时，模型行还有 `input_tokens` 和 `output_tokens`。子代理的行多一个 `via`。子 Agent 不能再开 `Agent`。plan-only 下只放行只读的 Explore / Plan。

查看最慢的三步和失败的工具：

```powershell
python scripts/trace_report.py
```

参数是工作区目录，省略时用当前目录。

## 改完之后怎么知道有没有变好

评测不靠打开页面手问几句。本地 4 道题看隐藏测试：起始代码必须失败，改完后通过才算完成。SWE-bench Lite 的子集另走 `python -m evaluation.swebench`。`--no-hints` 时提示里只有 issue 正文，不放入数据集的 `hints_text`。官方分数要等 Docker 里的 harness 跑完 `FAIL_TO_PASS` 和 `PASS_TO_PASS`，stdout 出现 `resolved:` 之后才有。本地 4 题的通过率不是这个 resolved rate。

同一次改动前后，对照同一份 `instance_id` 名单的 `summary.json`：`empty_patches`、`errors`、以及官方跑完之后的 `resolved`。名单、`seed` 和 `include_hints` 不变，两个数字才能放在一起看。

一轮请求的延迟看 `python -m evaluation.latency` 的 P99，预热不计入。`--mock` 只量本地回路。记忆检索看 `python -m evaluation.recall` 的 `recall@5`，同一份题对比重排序前后。改写题和词汇题分开，不能把 `--sparse` 的数写成带 MiniLM 的召回率。
