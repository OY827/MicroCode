# 任务 01 证明 - 项目指令加载与模块化系统提示

## 任务摘要

本任务新增 `microcode/workspace/instructions.py`，按 `<project_root>/MICROCODE.md`、`<project_root>/.microcode/MICROCODE.md`、`~/.microcode/MICROCODE.md`（用户根尊重 `MICROCODE_HOME`）三层加载项目指令，高优先级层在前并用空行拼接。独占行 `@include <relative_path>` 会递归展开，根文件计第 1 层，最多展开 5 层；同一顶层文件维护已访问绝对路径集合以阻断环路；项目级和用户级 include 分别限制在解析后的项目根与用户根内。缺失文件静默移除，空文件不贡献内容，含 `\x00` 的文件追加二进制警告，解码或读取失败跳过单文件且不影响其余层。

系统提示改为 `PromptModule(name, content, priority)` 槽位装配：`base=10`、`custom-instructions=80`、`init=90`、`long-term-memory=100`、`skills=110`、`deferred-mcp=120`、`compact-hint=130`，仅拼接非空模块。`build_system_prompt` 接受 `instructions` 与 `memory` 文本参数，不再读取旧 `ProjectMemory`。`/init` 继续只生成 `.microcode/INIT.md` 并作为独立模块注入，不写入或覆盖任何一层 `MICROCODE.md`。

## 本任务证明了什么

- 三层 `MICROCODE.md` 按项目根、项目配置、用户级顺序拼接；空层忽略；首次加载进入进程缓存，文件变化不改变缓存结果，显式 `refresh=True` 或 `clear_instruction_cache` 后重新加载。
- 仅独占行 `@include` 展开；行内出现 `@include` 或后接额外文本时保持原文。
- 深度限制：根文件为第 1 层，第 1 至第 5 层展开；尝试展开第 6 层时保留原 `@include` 行、不读取该文件并追加深度警告注释。
- 环路 A → B → A 只展开一次，保留触发环路的 `@include` 行并追加环路警告注释。
- 项目级 `@include ../outside-project.md` 与用户级 `@include ../outside-user.md` 均不读取越界文件，并各产生一条范围警告注释。
- 缺失文件行被移除；空文件为空；二进制文件跳过并带警告；非法 UTF-8 文件跳过且后续 `keep.md` 仍正常加载。
- 50 个 include 文件的临时目录首次加载耗时低于 200ms 门槛。
- 提示模块优先级为 10 / 80 / 90 / 100 / 110 / 120 / 130，输出顺序为 base → custom-instructions → init → long-term-memory → skills → deferred-mcp → compact-hint；空内容模块被跳过。
- 技能目录、未发现 MCP 工具和 `COMPACT_HINT` 保留为独立模块；`/init` 写入 `.microcode/INIT.md`，不调用模型，系统提示包含独立 `Workspace init` 模块。

## 证据：任务 1.0 证明测试

**证明内容：** 三层加载、缓存与刷新、`@include` 独占行/深度/环路/越界/缺失/空/二进制/耗时、提示槽位与优先级、`/init` 独立注入。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_instructions.py tests/test_memory.py tests/test_project_init.py -q --tb=short
```

**结果摘要：** 24 个测试全部通过；使用临时目录和脚本/计数模型，不联网、不调用真实模型。

```text
........................                                              [100%]
24 passed in 2.20s
```
