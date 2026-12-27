# 任务 03 证明 - 子 Agent、Hook、重放、提示词和三端入口改认 `Bash`

## 任务摘要

本任务把 Explore、后台白名单、plan-only、系统提示、mock、工具说明和网页 `RUN_TOOLS` 改认 `Bash`。`invoke_tool` 在查找工具前把旧调用名 `run_command` 映射成 `Bash`，图路径和 loop 路径都走这一处。自定义 Agent 定义和 Hook 条件不映射旧名字。`README.md`、`docs/design.md` 和 `docs/hook-system-design.md` 写明工具名、shell、超时、后台收取，以及旧定义项和 Hook 条件需要人手改。历史规格没有回写。

## 本任务证明了什么

- Explore 可以跑 `echo hi`；`git status | cat`、`python -c "print(1)"` 和危险命令失败。
- plan-only 下 `Bash` 不能改工作区。
- `tools: [run_command]` 看不到 `Bash`；`tools: [Bash]` 看得到；`disallowedTools: [run_command]` 拦不住 `Bash`。
- Hook 条件 `tool == "run_command"` 对 `Bash` 调用不命中；`tool == "Bash"` 能命中。
- 旧 `run_command` 调用经 `invoke_tool` 后实际执行 `Bash`。工具表仍不注册 `run_command`。
- 图路径和 loop 路径对 `echo hi && echo bye` 都成功，并看到两段输出。
- Worktree 上下文里 `Bash` 读到该树内文件；`cwd` 指向主仓库时失败。
- 网页 `/cmd echo hi && echo bye` 的过程工具名是 `Bash`。
- CLI `--mock --once --yes` 调用 `Bash`，输出含 `hi` 和 `bye`，没有模型侧 `run_command`。
- 全量 pytest 通过。

## 证据摘要

- 任务 3.0 套件：156 passed。
- CLI：`--mock --once --yes "/cmd echo hi && echo bye"`，过程行 `tool Bash`，退出码 0。
- 全量 pytest：827 passed。
- 文档已改当前说明。未提交。

## 证据：任务 3.0 测试套件

**证明内容：** Explore / plan-only、自定义定义不映射、Hook 条件不映射、旧调用重放、Worktree cwd、图/loop 串联，以及网页 `/cmd`。

**为何重要：** 改名后，只读边界、兼容重放和三端入口必须继续工作，同时不把旧定义和旧 Hook 条件偷偷映射过去。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agents.py tests/test_plan_only.py tests/test_hooks.py tests/test_worktree.py tests/test_tui.py tests/test_web_commands.py tests/test_repl.py -q
```

**结果摘要：** 156 个测试全部通过。测试使用临时目录、脚本模型和本地网页客户端，没有调用真实模型。

```text
........................................................................ [ 46%]
........................................................................ [ 92%]
............                                                             [100%]
156 passed in 96.25s (0:01:36)
```

## 证据：CLI mock 调用 `Bash`

**证明内容：** `--mock --once --yes` 完成一条会调用 `Bash` 的任务。

**为何重要：** 模型侧入口已经改成 `Bash`。mock 把 `/cmd` 转成 `Bash` 调用，过程里不应再出现 `run_command`。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd <tmp> --mock --once --yes "/cmd echo hi && echo bye"
```

**结果摘要：** 退出码 0。stderr 出现 `tool Bash` 和 `Bash [ok]`。stdout 含 `hi` 和 `bye`。合并输出里没有 `run_command`。

```text
permission mode: yes
→ tool Bash {'command': 'echo hi && echo bye'}
hi
bye
← Bash [ok]
exit_code: 0

stdout:
hi
bye
```

## 证据：文档改认 `Bash`

**证明内容：** `README.md`、`docs/design.md`、`docs/hook-system-design.md` 写明命令工具名是 `Bash`，并提示旧定义项和 Hook 条件需要人手改。

**为何重要：** 自定义 Agent 和已保存 Hook 不会自动改名，说明必须让人知道要改哪些旧名字。

**结果摘要：** README 写了 `Bash`、系统 shell、30/120 秒超时、`await_job`，以及 `tools` / `disallowedTools` 和 `tool == "run_command"` 需要人手改。design 写了 `Bash` 和系统 shell。Hook 说明的示例条件改成 `tool == "Bash"`，并写明旧条件不会自动映射。

## 证据：全量回归

**证明内容：** 权限、取消、MCP 审批、压缩和前面任务的测试继续通过。

**为何重要：** 任务 3.9 要求全量 pytest，确认这次集成没有放宽已验收边界。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 827 个测试全部通过。

```text
........................................................................ [  8%]
........................................................................ [ 17%]
........................................................................ [ 26%]
........................................................................ [ 34%]
........................................................................ [ 43%]
........................................................................ [ 52%]
........................................................................ [ 60%]
........................................................................ [ 69%]
........................................................................ [ 78%]
........................................................................ [ 87%]
........................................................................ [ 95%]
...................................                                      [100%]
827 passed in 254.59s (0:04:14)
```

## 审阅结论

子 Agent、Hook、重放、提示词和三端入口已经改认 `Bash`。旧调用能重放执行，旧定义和旧 Hook 条件保持不映射。任务 3.0 的证明材料齐全。
