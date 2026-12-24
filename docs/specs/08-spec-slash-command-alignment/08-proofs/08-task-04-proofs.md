# 任务 04 证明 - 文件命令、Skill 命令和三端接入

## 任务摘要

本任务让斜杠命令可以从 Markdown 和 Skill 扩展。系统扫描 `$MICROCODE_HOME/commands/` 或 `~/.microcode/commands/`，以及项目 `.microcode/commands/`。项目级同名文件命令覆盖用户级。`git/log.md` 注册为 `/git:log`。文件命令一律是 `PROMPT`：模板含 `$ARGUMENTS` 时替换，没有占位符但有参数时追加 `## User Request`。坏文件跳过。启动时把 `.microcode/skills/<name>/SKILL.md` 注册为 `/<name>`，类型 `PROMPT`；`/skills reload` 只清理并重建 Skill 来源的命令。重名优先级是内置命令、工具快捷方式、项目文件命令、用户文件命令、Skill 命令。网页 `/api/commands` 与补全使用同一份当前可见命令表。`load_skill` 继续可用。不做 Skill `fork`。

## 本任务证明了什么

- 项目级同名文件命令覆盖用户级。`git/log.md` 注册为 `/git:log`。
- `$ARGUMENTS` 被替换。无占位符但有参数时追加 `## User Request`。坏文件被跳过。
- 名为 `review` 的文件命令不能覆盖内置 `/review`。名为 `review` 的 Skill 不能覆盖内置 `/review`。名为 `read` 的 Skill 不能覆盖快捷方式 `/read`。
- 新增 Skill 后执行 `/skills reload`，`/<name>` 成为 `PROMPT` 命令；删除该 Skill 再 reload 后，该命令消失。
- 网页 `/api/commands` 含别名，并能列出当前文件命令和 Skill 命令。
- 临时工作区放入文件命令后，`--mock --once` 执行该命令会把构造后的提示词发给模型。
- 全量 pytest 通过。权限、取消、超时、plan-only、MCP 审批和规格 07 压缩回归仍通过。网页三栏布局保持不变。

## 证据摘要

- `pytest tests/test_command_files.py tests/test_command_skills.py tests/test_web_commands.py -q`：19 passed。
- `pytest tests/test_turn_cancel.py tests/test_tool_timeout.py tests/test_external_cancel.py tests/test_plan_only.py tests/test_compact.py tests/test_mcp_alignment.py tests/test_permissions.py -q`：84 passed。
- 全量 `pytest -q`：688 passed。
- 临时目录 CLI：`.microcode/commands/hello.md` 内容为 `Say hello to $ARGUMENTS`，`--mock --once "/hello world"` 后会话 user 消息为 `Say hello to world`。
- `web` 下 `npm run build` 成功。`App.jsx` 仍是左栏文件树、中间编辑器、右栏对话。

## 证据：文件命令、Skill 命令和网页命令表

**证明内容：** 编写并运行 `tests/test_command_files.py`、`tests/test_command_skills.py` 和 `tests/test_web_commands.py`，覆盖任务 4.0 的测试证明。

**为何重要：** 这是任务 4.0 的主证明。文件命令覆盖、参数替换、坏文件跳过、重名让路、Skill reload 和网页命令表都要能在本地测试里核对。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_command_files.py tests/test_command_skills.py tests/test_web_commands.py -q
```

**结果摘要：** 19 个测试全部通过。

```text
...................                                                      [100%]
19 passed in 5.99s
```

## 证据：权限、取消、超时、plan-only、MCP 和压缩回归

**证明内容：** 运行取消、超时、plan-only、压缩、MCP 对齐和权限测试，确认命令系统改造没有放宽或收紧这些已验收行为。

**为何重要：** 任务 4.0 改了命令注册、网页命令表和 `PROMPT` 转发，必须确认旧路径没有被打断。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_turn_cancel.py tests/test_tool_timeout.py tests/test_external_cancel.py tests/test_plan_only.py tests/test_compact.py tests/test_mcp_alignment.py tests/test_permissions.py -q
```

**结果摘要：** 84 个测试全部通过。

```text
........................................................................ [ 85%]
............                                                             [100%]
84 passed in 27.27s
```

## 证据：全量回归

**证明内容：** 全量 pytest 确认既有测试仍通过。

**为何重要：** 文件命令和 Skill 命令接入了 CLI、TUI、网页共用入口，必须确认全库回归没有被这次改动打断。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 688 个测试全部通过。

```text
688 passed in 143.88s (0:02:23)
```

## 证据：CLI 文件命令 `--mock --once`

**证明内容：** 在临时工作区放入 `.microcode/commands/hello.md`，内容为 `Say hello to $ARGUMENTS`。设置临时 `MICROCODE_HOME` 后执行 `--mock --once "/hello world"`。

**为何重要：** 规格要求文件命令在 CLI 可演示，并且构造后的提示词进入模型回合，而不是把原文 `/hello world` 交给模型。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --no-stream "/hello world"
```

**结果摘要：** 会话 user 消息是构造后的 `Say hello to world`。mock 模型随后按普通回合调用了 `list_files`。证明使用临时目录和 `--mock`，没有读取 `.env` 密钥，也没有读写真实用户主目录里的命令文件。

```text
session: 20261224-153743
Remembered session note: - Last chat (20261224-153743): asked "Say hello to world".
---USER---
Say hello to world
```

## 证据：网页构建和三栏布局

**证明内容：** 网页补全会在输入斜杠时重新请求 `/api/commands`。构建静态资源，并核对 `App.jsx` 仍保留三栏结构。

**为何重要：** 任务要求网页使用同一份可见命令表，并且不改三栏布局。

**命令：**

```powershell
cd web
npm run build
```

**结果摘要：** 构建成功。页面仍是 `tree-pane`、`editor-pane`、`chat-pane` 三栏。

```text
✓ 17 modules transformed.
✓ built in 171ms
```

## 未纳入本任务的部分

- 规格 08 的整体验证留给后续验证阶段。
- 不做 Skill 的 `fork` 后台执行。
- 不把工具快捷方式改成 `PROMPT` 命令。
- 网页三栏布局未改。

任务 4.0 已经可演示：可以放 Markdown 文件命令和 Skill，重名时内置命令和快捷方式优先，网页命令表能列出当前文件命令和 Skill 命令。按 Task Mode，本次停在这里。下一步等继续做规格 08 验证。
