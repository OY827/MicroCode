# 10-tasks-hook-system.md

对应规格：`docs/specs/10-spec-hook-system/10-spec-hook-system.md`

实现时采用以下已记录假设：

- `/hooks` 列表、跳过原因和拒绝结果使用规格写明的固定措辞。
- `agent` 动作步数上限固定为 15。子 Agent 不能调用 `task` 或 `explore`。
- Hook 执行记录写入现有 tape。CLI 当场提示可写 stderr。TUI 和网页走现有事件流。拒绝原因以工具结果为准。
- 用户级文件：设置了 `MICROCODE_HOME` 时用 `$MICROCODE_HOME/hooks.yaml`，否则用 `~/.microcode/hooks.yaml`。
- 测试不联网、不调用真实模型。HTTP Hook 用替换请求函数证明。`agent` 动作用 `--mock` 或脚本模型证明。
- 网页保持三栏布局。
- 权限、取消、超时、plan-only、MCP 审批和规格 07 压缩保持现有语义。

父任务按依赖排列：先做模块、加载和 `/hooks`，再做条件、引擎和 `prompt` 注入，然后做工具拦截和事后动作，最后做其余事件、`agent` 和三端接入。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；工作区状态在 `.microcode/` | 尚未写 Hook。任务 4.6 补上，实现以规格 10 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；已依赖 PyYAML | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏布局 | 尚未写 Hook 只能追加拒绝。任务 4.6 补一句 |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json` 和 `docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/hooks/` | 新建：事件、模型、条件、执行器、加载、引擎和运行时入口。 |
| `microcode/commands/builtins.py` | 注册 `/hooks`。 |
| `microcode/app/repl.py` | `/hooks` 分发、会话事件、本地命令事件。 |
| `microcode/app/main.py` | `startup` / `shutdown` / `session_start`。 |
| `microcode/agent/loop.py` | loop 路径触发模型、工具和压缩事件。 |
| `microcode/agent/graph.py` | 图路径走同一套工具入口和事件。 |
| `microcode/tools/registry.py` | 共用工具调用入口。 |
| `microcode/session/store.py` | 保存会话级 `once` 标记。 |
| `microcode/workspace/edit.py` | 禁止改写 Hook 配置文件。 |
| `.gitignore` | 放行 `.microcode/hooks.yaml`。 |
| `README.md` | 说明 Hook 文件、`/hooks` 和拒绝能力。 |
| `docs/design.md` | 补一句 Hook 不能代替审批。 |
| `tests/test_hooks.py` | 加载、条件、引擎、拦截、事件和 `/hooks`。 |
| `tests/test_web_commands.py` | 网页 `/hooks` 与 CLI 同类。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 证明材料只用临时目录、`--mock`、脚本模型和本地 pytest。
- 现有权限、取消、超时、plan-only、MCP 审批和规格 07 压缩测试应继续通过。

## Tasks

### [x] 1.0 建立 Hook 模块、配置加载和 `/hooks`

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_hooks.py -q` 通过。三层规则同时生效，同名 `id` 由后层覆盖。设置 `MICROCODE_HOME` 时用户文件走 `$MICROCODE_HOME/hooks.yaml`。
- Test: 缺少 `id`、非法事件、`reject` / `async` 互斥、条件混用的规则被跳过，同文件其他合法规则仍加载。
- Test: `/hooks` 列出规则和跳过原因。`/hooks reload` 后新增规则出现。
- Test: 内置写文件工具不能改写项目 `hooks.yaml` 或 `hooks.local.yaml`。

#### 1.0 Tasks

- [x] 1.1 新建 `microcode/hooks/`，拆出事件、模型、条件、执行器、加载和引擎。
- [x] 1.2 按用户级、项目级、本地级追加合并。同名 `id` 后层覆盖。文件不存在视为空。
- [x] 1.3 加载时校验必填字段、事件、动作、`reject` / `async`、timeout 和条件。坏规则跳过并提示。
- [x] 1.4 `.gitignore` 放行 `.microcode/hooks.yaml`。内置写文件工具不能改写 Hook 配置。
- [x] 1.5 注册 `/hooks` 和 `/hooks reload`，使用规格中的固定措辞。CLI、TUI、网页都能执行。
- [x] 1.6 编写并运行任务 1.0 的证明。

### [x] 2.0 接上条件、模板、引擎和 `prompt` 注入

#### 2.0 Proof Artifact(s)

- Test: 条件匹配工具名、glob、Windows 路径。模板替换上下文变量。
- Test: `session_start` 的 `prompt` 进入随后 system prompt，不写入会话历史。`once` 在同一会话中保持有效。
- Test: Hook 失败后主回合继续，打开 tape 时能按 `id` 看到失败记录。

#### 2.0 Tasks

- [x] 2.1 实现条件字段、四种运算符、glob `**` 和路径归一。
- [x] 2.2 实现模板展开。缺失变量变成空字符串。
- [x] 2.3 引擎按事件、`once`、条件匹配，并保护并行队列。
- [x] 2.4 `prompt` 以 `<hook-notification>` 注入 system prompt，不写 messages。
- [x] 2.5 会话级 `once` 写入 session。`startup` 的 `once` 留在进程内。
- [x] 2.6 执行记录写入 tape。CLI 提示走 stderr。
- [x] 2.7 运行任务 2.0 的证明。

### [x] 3.0 实现工具拦截、权限顺序和事后动作

#### 3.0 Proof Artifact(s)

- Test: `reject` 后文件不落盘，工具结果含固定拒绝措辞。
- Test: 权限 deny 或 plan-only 已拦截时，不再跑该次 `pre_tool_use`。
- Test: 图路径和 loop 路径对同一条拒绝规则结果同类。
- Test: 成功写文件触发 `post_tool_use` 和 `file_change`；失败写文件不触发 `file_change`。
- CLI: `--mock --once` 拒绝 `vendor/**` 写入后，文件不存在，输出含拒绝原因。

#### 3.0 Tasks

- [x] 3.1 增加共用工具调用入口，loop、图路径和子 Agent 都走这里。
- [x] 3.2 按规格顺序执行：未知工具、plan-only / read、`pre_tool_use`、审批、执行、`post_tool_use`、`file_change`。
- [x] 3.3 实现 `command` 超时、shell 引用，以及 `http` 请求。
- [x] 3.4 `async` 后台执行，主流程不等待。
- [x] 3.5 运行任务 3.0 的证明。

### [x] 4.0 接上其余事件、`agent` 动作和三端

#### 4.0 Proof Artifact(s)

- Test: 模型回合触发 `turn_start`、`pre_send`、`post_receive`、`turn_end`。`/hooks` 触发 `command_execute`。
- Test: `/compact` 触发 `compact`。`agent` 不能开 `task` / `explore`，plan-only 下只读，步数上限 15。
- Test: 网页 `/hooks` 与 CLI 列出相同 `id`。网页 `session_start` 提示能进入 system prompt。
- Test: 全量 pytest 通过。
- CLI: `--mock --once` 启动后，system prompt 含 `<hook-notification>`。

#### 4.0 Tasks

- [x] 4.1 接入回合、模型、压缩、错误、斜杠命令、会话结束和进程退出事件。
- [x] 4.2 `agent` 动作复用嵌套子 Agent，上限 15 步，结果进通知队列。
- [x] 4.3 CLI、TUI、网页共用同一套加载和触发。
- [x] 4.4 更新 `README.md` 和 `docs/design.md`。
- [x] 4.5 运行全量 pytest，并做 CLI `--mock --once` 证明。

## 需求到测试对照

| 规格要求 | 任务 | 计划证明 |
| --- | --- | --- |
| 新建 `microcode/hooks/` | 1.1 | `tests/test_hooks.py` |
| 三层追加合并和 `MICROCODE_HOME` | 1.2 | `tests/test_hooks.py` |
| 加载校验和坏规则跳过 | 1.3 | `tests/test_hooks.py` |
| gitignore 放行和禁写 Hook 文件 | 1.4 | `tests/test_hooks.py` |
| `/hooks` 固定措辞和 reload | 1.5 | `tests/test_hooks.py`、`tests/test_web_commands.py` |
| 条件、glob、Windows 路径 | 2.1 | `tests/test_hooks.py` |
| 模板变量 | 2.2 | `tests/test_hooks.py` |
| `prompt` 注入且不写历史 | 2.4 | `tests/test_hooks.py`、CLI `--mock --once` |
| 会话级 `once` | 2.5 | `tests/test_hooks.py` |
| tape 记录失败和拒绝 | 2.6、3.2 | `tests/test_hooks.py` |
| 共用工具入口和拒绝顺序 | 3.1、3.2 | `tests/test_hooks.py` |
| `command` / `http` / `async` | 3.3、3.4 | `tests/test_hooks.py` |
| 其余生命周期事件 | 4.1 | `tests/test_hooks.py` |
| `agent` 上限 15 且不能套娃 | 4.2 | `tests/test_hooks.py` |
| 三端和双引擎一致 | 4.3 | `tests/test_hooks.py`、`tests/test_web_commands.py` |
| README 和 design 说明 | 4.4 | 文档检查 |
| 旧能力回归 | 4.5 | 全量 pytest |
