# Task 02 Proofs - 系统提示环境模块、`plan-mode` 与消息层日期

## Task Summary

本任务为系统提示补齐稳定的 `environment` 模块（优先级 20）与按计划模式条件装配的 `plan-mode` 模块（优先级 70），并把本地日期以请求副本方式追加到最后一条 `user` 消息末尾。系统提示只包含静态环境事实，不含日期或时间；会话历史、SQLite、tape、事件、UI 展示与系统提示均保持原始文本，只有发给模型的请求副本带日期。CLI、TUI 与网页统一通过 `_prepare_user_turn` / `arun_user_turn` 重建当前 `plan_only` 状态对应的系统提示。

## What This Task Proves

- `environment` 模块位于 `base` 之后、`custom-instructions` 之前，包含规范化绝对 `cwd`、操作系统名称与默认 shell（POSIX `/bin/sh`，Windows `cmd.exe`），同一工作目录连续两次构造逐字节相同且不含日期或时间戳。
- `plan_only=True` 时装配 `plan-mode` 模块并位于 `environment` 之后、`custom-instructions` 之前；`plan_only=False` 时不含该模块；`/plan off` 后下一轮提示移除该模块，恢复会话时按 `session.plan_only` 保留该模块，写工具节点级硬拦截保持不变。
- 固定日期 `2026-12-29` 时，模型请求的最后一条 `user` 消息末尾为 `Current date: 2026-12-29 (Tuesday)`；系统提示、历史消息、`user_message` 事件、SQLite 会话、tape 与 UI 转写均不含日期。
- mock 时钟推进到次日时系统提示逐字节不变，仅请求副本日期变化；默认 LangGraph 引擎与同步 `loop` 引擎注入结果一致；请求中没有 `user` 消息时原样返回。
- 适配了精确断言模型请求副本文本的既有测试，并让离线 `MockModelAdapter` 在解析命令前剥离合成日期后缀，不改变持久化原文断言。

## Evidence Summary

- 任务证明测试全部通过（71 passed）。
- 脚本模型 Demo 展示系统提示环境模块、`plan-mode` 提示、请求副本日期后缀与不含日期的 SQLite 历史。

## Artifact: 任务证明与回归测试

**What it proves:** 环境模块顺序与稳定性、`plan-mode` 开关与恢复路径、消息层日期注入、跨天提示稳定性、两引擎一致性和不污染历史/SQLite/tape/事件/UI 均由自动化测试验证。  
**Why it matters:** 证明系统提示前缀可缓存、计划模式约束可见且三端行为一致，同时满足日期感知且不破坏会话与观测记录。

**Command:**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_instructions.py tests/test_prompt_context.py tests/test_plan_only.py tests/test_repl.py tests/test_tui.py -q
```

**Result summary:** 71 个测试全部通过，覆盖新增环境/计划模式/日期测试与计划模式、REPL、TUI 既有回归。

```text
.......................................................................  [100%]
71 passed in 16.47s
```

## Artifact: 脚本模型请求副本 Demo

**What it proves:** 在固定时钟 `2026-12-29`、`plan_only=True` 的临时会话中，发给模型的系统提示包含环境模块与计划模式，请求副本的最后一条用户消息末尾带日期，而 SQLite 中的用户消息仍为原文。  
**Why it matters:** 直观展示系统提示静态、日期仅存在于外发副本，以及历史不被污染。

**Result summary:** 环境模块输出包含规范化临时目录、`Windows` 与 `cmd.exe`；外发最后一条用户消息带日期后缀；持久化用户消息为 `inspect the workspace` 且会话中无日期文本。

```text
ENVIRONMENT_MODULE:
# Environment
- Working directory: C:\Users\83596\AppData\Local\Temp\microcode-task2-demo-0a9bcta_
- Operating system: Windows
- Default shell: cmd.exe
PLAN_MODE_IN_PROMPT: True
OUTBOUND_LAST_USER: 'inspect the workspace\n\nCurrent date: 2026-12-29 (Tuesday)'
STORED_USER_MESSAGES: ['inspect the workspace']
STORED_HAS_DATE: False
```

## Reviewer Conclusion

任务 2.0 已满足规格第 2 单元：系统提示环境模块、`plan-mode` 模块与消息层日期注入按约定优先级和调用路径落地，提示保持字节稳定且不污染会话历史、持久化与观测数据。
