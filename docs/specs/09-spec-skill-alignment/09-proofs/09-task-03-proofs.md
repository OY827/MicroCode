# 任务 03 证明 - `inline` 执行和 `/<name>` 分发

## 任务摘要

本任务让 `/<name>` 按 Skill 的 `mode` 分发。启动、`/skills reload`、`/help`、补全和执行斜杠命令前都会重扫 Skill 并注册 `/<name>`。重名优先级仍是内置命令、工具快捷方式、项目文件命令、用户文件命令、Skill 命令。执行时从磁盘重读 Skill，不再使用命令表里的正文快照，也不再把 Skill 当 `PROMPT` 展开。`inline` 按顺序写入用户原文、`load_skill` 调用和替换参数后的 SOP 工具结果，然后让主模型继续，并记录激活。正文含 `$ARGUMENTS` 时替换；没有占位符但有参数时追加 `## User Request`。普通对话里的 `load_skill` 仍返回原文。plan-only 下 `inline` 仍注入 SOP，随后写文件继续被拦住。

## 本任务证明了什么

- `/pytest focus on cli` 在 `inline` Skill 下，会话依次出现用户原文、`load_skill` 调用和带参数替换结果的工具结果。
- 正文含 `$ARGUMENTS` 时被替换；无占位符但有参数时出现 `## User Request`。
- 修改 Skill 正文后，不执行 `/skills reload`，下一次 `/<name>` 也使用新内容。
- 名为 `review` 的 Skill 不能覆盖内置 `/review`。名为 `read` 的 Skill 不能覆盖快捷方式 `/read`。
- 通过 `/<name>` 激活的 `inline` Skill 会出现在压缩恢复块中。
- 普通对话中的 `load_skill` 仍返回原文，不做参数替换。
- plan-only 下 `inline` 仍注入 SOP，随后 `write_file` 仍被拦住。
- CLI `--mock --once` 执行 `/pytest focus on cli` 会进入模型回合，会话里有配对的工具结果。证明使用临时目录和 mock，没有读取真实密钥。

## 证据摘要

- `pytest tests/test_command_skills.py -q`：9 passed。
- 相关回归 `pytest tests/test_command_skills.py tests/test_command_files.py tests/test_skills.py tests/test_plan_only.py -q`：37 passed。
- 全量 `pytest -q`：713 passed。
- CLI `--mock --once --no-tui "/pytest focus on cli"`：退出码 0，会话含配对的 `load_skill` 调用和工具结果。

## 证据：`inline` 分发、参数替换、热重载和重名

**证明内容：** 重写 `tests/test_command_skills.py`，覆盖任务 3.0 的会话顺序、参数规则、磁盘重读、内置命令保护和压缩恢复。

**为何重要：** 这是任务 3.0 的主证明。`/<name>` 必须把 SOP 作为配对工具结果送进当前对话，而不是再把整段正文扩成 user 消息。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_skills.py -q
```

**结果摘要：** 9 个测试全部通过。

```text
.........                                                                [100%]
9 passed in 1.92s
```

## 证据：相关回归

**证明内容：** 文件命令、`load_skill`、`/skills` 和 plan-only 旧路径继续通过。

**为何重要：** 任务 3.0 改了命令重扫和 `PROMPT` 展开，需要确认文件命令和计划模式没有被打断。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_skills.py tests/test_command_files.py tests/test_skills.py tests/test_plan_only.py -q
```

**结果摘要：** 37 个测试全部通过。

```text
.....................................                                    [100%]
37 passed in 2.52s
```

## 证据：CLI `--mock --once`

**证明内容：** 在临时工作区放入带 frontmatter 的 `inline` Skill 后，用 `--mock --once --no-tui` 执行 `/pytest focus on cli`。

**为何重要：** 规格要求 CLI 可演示：命令进入模型回合，发给模型的消息含配对工具结果。

**命令：**

```powershell
$env:MICROCODE_HOME = "<temp>/user-home"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/pytest focus on cli"
```

**结果摘要：** 退出码 0。mock 模型根据工具结果给出回复。会话依次为用户原文 `/pytest focus on cli`、`load_skill` 调用 `skill-inline-pytest-1`、配对工具结果，以及助手回复。工具结果含 `Run tests with pytest -q.` 和 `## User Request` / `focus on cli`。证明使用临时目录和 `--mock`，没有读取 `.env` 密钥。

```text
Tool result:

SKILL: pytest
PATH: C:\Users\83596\AppData\Local\Temp\mc-skill-inline-paxcxneg\.microcode\skills\pytest\SKILL.md

# Pytest

Run tests with pytest -q.

## User Request
focus on cli
```

会话角色：

```text
user                  /pytest focus on cli
assistant_tool_call   load_skill  skill-inline-pytest-1
tool_result           load_skill  skill-inline-pytest-1
assistant             Tool result: ...
```

## 证据：全量回归

**证明内容：** 全量 pytest 确认 `inline` 分发没有打断现有回归。

**为何重要：** 斜杠命令入口、图路径和 loop 路径都会走到 `_prepare_user_turn`，需要确认旧命令和普通对话还在。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 713 个测试全部通过。

```text
713 passed in 147.70s (0:02:27)
```

## 未纳入本任务的部分

- `fork` 独立对话、`context` 的 `none` / `recent` / `full`、plan-only 下 `fork` 只读留给任务 4.0。
- 网页与 CLI 对同一条 Skill 命令的同类结果留给任务 4.0。
- 图路径和 loop 路径对 `fork` 的对照留给任务 4.0。当前 `inline` 已走共用的 `_prepare_user_turn`。
- `README.md` 的 Skill 说明留给任务 4.6。

任务 3.0 已经可演示：执行 `/<name>` 会留下用户原文，并写入配对的 `load_skill` 工具结果；改完 Skill 文件后不必 reload 也能用到新内容。按 Task Mode，本次停在这里。下一步等继续实现任务 4.0。
