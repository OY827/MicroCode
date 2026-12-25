# 10-spec-hook-system.md

## Introduction/Overview

MicroCode 现在能改文件、跑命令、压缩上下文和执行斜杠命令，但还没有用户可声明的生命周期 Hook。写完文件后的格式化、禁止改特定目录、新会话注入项目说明、按参数内容拦截高危命令，都还要靠人盯着或靠静态权限规则。对照文档把 Hook 定义成「事件 + 条件 + 动作」，并给出配置合并、条件匹配、四种执行器和 `pre_tool_use` 拦截。本功能按已确认的 `docs/hook-system-design.md` 落地这套系统，同时保留现有权限审批、plan-only、只读模式、双引擎和三端入口。配置使用 `.microcode/hooks.yaml`，不引入 `.mewcode/`。

## Goals

- 新增独立 `microcode/hooks/`，提供事件、模型、条件、执行器、加载和引擎。一条规则包含 `id`、`event`、可选 `if`、`action`，以及 `reject`、`once`、`async`。
- 从用户级、项目级和本地级三份 `hooks.yaml` 追加合并。同名 `id` 由后加载的文件覆盖。坏规则跳过并提示，其他规则继续生效。
- 在会话、回合、模型、工具、压缩、权限、斜杠命令和写文件成功后触发对应事件。只有 `pre_tool_use` 能拒绝工具调用。
- `prompt` 动作以 `<hook-notification>` 注入 system prompt。`command`、`http`、`agent` 分别执行命令、发请求、启动已有子 Agent。
- 提供 `/hooks` 和 `/hooks reload`。CLI、TUI、网页，以及图路径和 loop 路径，对同一套 Hook 给出同类结果。

## User Stories

- **作为维护项目约定的人**，我想把拦截规则写进 `.microcode/hooks.yaml` 并随仓库 review，这样 Agent 不能改 `vendor/` 或手改锁文件。
- **作为使用 MicroCode 改代码的人**，我想在写完某类文件后自动跑格式化或代码生成，这样不必每次手动补一步。
- **作为开始新会话的人**，我想让系统自动注入项目说明，这样不必每轮先提醒模型去读 README。
- **作为审批写文件和跑命令的人**，我想让 Hook 在弹窗前按参数内容拦住高危调用，同时保留现有 deny、只读模式和我点的 No。
- **作为维护 MicroCode 的工程师**，我想让 CLI、TUI、网页和图路径、loop 路径走同一套 Hook，这样这次只加生命周期自动化，不重做已验收子系统。

## Demoable Units of Work

### Unit 1: 模块、配置加载和 `/hooks`

**Purpose:** 把 Hook 收进独立模块。按约定文件追加合并，坏规则跳过，用户能看到当前生效的规则。

**Functional Requirements:**

- 系统应新增 `microcode/hooks/`，至少拆出事件、模型、条件、执行器、加载和引擎。Agent 循环、工具入口、会话切换和斜杠命令只通过该模块触发 Hook。
- 系统应从三处读取 Hook，并按用户级、项目级、本地级追加合并：
  1. 用户级：`$MICROCODE_HOME/hooks.yaml`，未设置时用 `~/.microcode/hooks.yaml`；
  2. 项目级：`<cwd>/.microcode/hooks.yaml`；
  3. 本地级：`<cwd>/.microcode/hooks.local.yaml`。
- 三份规则同时生效。同名 `id` 时，后加载的覆盖先加载的。文件不存在视为该层没有 Hook。
- 每条规则必须有 `id`、`event` 和 `action`。`if` 可省略，省略表示该事件下无条件执行。`action.type` 只能是 `command`、`prompt`、`http`、`agent`。`command` 必须有 `command`，`prompt` 必须有 `message`，`http` 必须有 `url`，`agent` 必须有 `prompt`。
- `reject` 只能用于 `pre_tool_use`。`async` 不能用于 `pre_tool_use`。`timeout` 写在 `action` 里，单位秒，默认 30，必须是正整数，上限 120。
- 事件名必须是下列之一：`session_start`、`session_end`、`turn_start`、`turn_end`、`pre_tool_use`、`post_tool_use`、`pre_send`、`post_receive`、`startup`、`shutdown`、`error`、`compact`、`permission_request`、`file_change`、`command_execute`。
- 条件在加载时预解析。支持 `==`、`!=`、`=~`、`~=`。组合只能全用 `&&` 或全用 `||`，混用视为该条非法。正则可写成 `/pattern/`。
- 单条规则非法时跳过该条并提示，提示包含文件路径和 `id`。整份 YAML 无法解析时，该文件视为空，并给出路径和原因。其他文件和其他合法规则继续加载。
- `.gitignore` 应继续忽略 `.microcode/*`，并放行 `.microcode/hooks.yaml`。`.microcode/hooks.local.yaml` 保持忽略。
- 内置写文件工具不能改写 `.microcode/hooks.yaml` 和 `.microcode/hooks.local.yaml`。
- `/hooks` 无参数时列出当前生效规则的 `id`、事件、来源和来源文件，以及被跳过规则的原因。来源只用 `user`、`project`、`local`。同名 `id` 被后一层覆盖时，只显示最终生效的那条。没有规则时输出 `No hooks. Add .microcode/hooks.yaml`。用法错误时输出 `Usage: /hooks  |  /hooks reload`。`/hooks reload` 强制重读三份文件，并报告重载条数和跳过条数。`/help` 中该命令说明为 `List, inspect, or reload hooks`。`/hooks` 是本地命令，不经过模型。CLI、TUI、网页都能执行。
- 每轮模型回合开始前，以及执行 `/hooks` 前，应检查三份文件是否变化。有变化就重新加载。

**Proof Artifacts:**

- Test: 用户级、项目级、本地级规则同时生效。同名 `id` 时本地级覆盖项目级，项目级覆盖用户级。设置 `MICROCODE_HOME` 时用户文件走 `$MICROCODE_HOME/hooks.yaml`。
- Test: 缺少 `id`、非法事件、`reject` 用在非 `pre_tool_use`、`async` 用在 `pre_tool_use`、`&&` 与 `||` 混用的规则被跳过，同文件其他合法规则仍加载。
- Test: `/hooks` 列出已加载规则和跳过原因。`/hooks reload` 后新增规则出现在列表中。
- Test: 内置写文件工具不能改写项目 `hooks.yaml` 或 `hooks.local.yaml`。

### Unit 2: 条件、模板、引擎和 `prompt` 注入

**Purpose:** 事件触发后先按条件过滤，再执行动作。`prompt` 进入下一步模型调用的 system prompt，不写入对话历史。

**Functional Requirements:**

- 条件字段至少支持 `tool`、`event`、`args.xxx`、`command`。未知字段当空字符串。正则非法时该叶子条件为假。glob 支持 `*`、`?`、`**`。路径比较前把 `\` 归一成 `/`。
- 每次触发应构造上下文，并支持模板变量 `$EVENT`、`$TOOL_NAME`、`$FILE_PATH`、`$MESSAGE`、`$ERROR`、`$TOOL_ARGS.xxx`、`$COMMAND`。`$FILE_PATH` 优先取 `args.path`。未定义变量替换成空字符串。
- 引擎应按合并后的列表顺序匹配：先看事件名，再看 `once`，再求值条件。匹配到的规则按该顺序执行。
- `prompt` 动作只做模板展开。成功后进入提示队列。下一次 `model.next` 之前取出，以 `<hook-notification>` 追加到当前 system prompt。不得新增一条 `role=system` 消息，也不得把这段提示写入会话历史。
- `session_start` 在新建会话，或 `--resume`、`/session resume` 绑上会话之后触发。`once: true` 的 `session_start` 提示在同一会话中只注入一次；`--resume` 同一会话后不得再次注入。`/session new` 后重新计算。
- `startup` 在 CLI、TUI、网页服务完成启动装配后触发。`startup` 上的 `once` 按进程计算。
- 除 `pre_tool_use` 的拒绝结果外，Hook 失败只记执行记录，不中断回合，不改变工具成败，不改写助手回复。
- 每条 Hook 执行后应向当前回合 tape 追加一行，至少包含 `id`、事件、成败、是否拒绝和耗时。正文按现有 tape 长度截断。tape 关闭或写盘失败时忽略，不得因此让回合失败。
- 当场提示走各端已有通道：CLI 写到 stderr，TUI 和网页走现有事件流。不得只靠 stderr 作为三端共用的记录。
- 排空通知队列时只记账、只发给当前界面，不等待 `async` Hook 跑完，也不把通知写入会话 messages。
- 图路径并行只读工具时，引擎应保护 `once` 标记和队列，避免同一条 `once` 规则执行两次。

**Proof Artifacts:**

- Test: `tool == "write_file" && args.path ~= "*.py"` 只在对应工具和路径上匹配。`args.path ~= "vendor/**"` 能匹配子目录。Windows 风格反斜杠路径也能匹配。
- Test: 模板把 `$TOOL_NAME`、`$FILE_PATH`、`$TOOL_ARGS.command` 替换成实际值。缺失变量变成空字符串。
- Test: `session_start` 的 `prompt` 出现在随后一次模型调用的 system prompt 中，会话消息列表里没有这条提示。
- Test: 同一会话内 `once: true` 的 `session_start` 只生效一次。保存并恢复该会话后仍不再生效。新会话后可以再生效。
- Test: 一条 Hook 动作失败后，主回合仍继续。打开 tape 时，`.microcode/turns.jsonl` 能按该 `id` 看到失败记录。

### Unit 3: 工具拦截、权限顺序和事后动作

**Purpose:** 工具执行前可以按参数内容拒绝。拒绝发生在审批之前，但不能绕过已有的 plan-only、只读模式和权限 deny。

**Functional Requirements:**

- loop 路径和图路径应通过同一个工具调用入口执行已注册工具。`task`、`explore` 和 Skill `fork` 里的工具也走这个入口。
- 一次工具调用的顺序应为：
  1. 未知工具或未发现的 MCP 工具按现有方式失败；
  2. plan-only 或 `read` 模式按现有方式拦截；
  3. `pre_tool_use` Hook，可 `reject`；
  4. 工具内部的权限规则和用户审批；
  5. 真正执行；
  6. `post_tool_use`；
  7. 写文件类工具成功落盘后触发 `file_change`。
- `pre_tool_use` 必须同步执行，不得 `async`。某条匹配规则 `reject: true` 时，先跑完该条动作，把动作输出作为拒绝原因，立即返回失败的工具结果，后面的 Hook 不再跑，工具本身不执行。拒绝原因和 hook `id` 必须出现在这条工具结果里，模型和用户都从这里看到，不依赖 tape 或 stderr。有动作输出时，工具结果为 `Hook '<id>' rejected <tool>: <reason>`；动作输出为空时，为 `Hook '<id>' rejected <tool>`。
- Hook 拒绝不得改写权限 deny、用户点 No、`--yes` 自动允许或只读模式的现有结果。Hook 不能把拒绝改成允许。
- 权限 deny 或 plan-only 已经拦住的调用，不再跑 `pre_tool_use`，也不弹出审批。
- `permission_request` 在即将向用户要写文件或跑命令审批时触发。该事件不能代替用户作出允许或拒绝。
- `post_tool_use` 在工具返回后触发，无论成功失败。`file_change` 只在 `write_file`、`edit_file`、`patch_file`、`batch_copy`、`batch_move`、`batch_delete` 成功落盘后触发。第一期不监视用户在编辑器里的改动。
- `command` 动作在工作区根目录执行，合并标准输出和标准错误，用退出码判断成败。超时后结束进程并等待退出。模板替换值应按当前 shell 引用，避免路径中的空格或 `&` 变成第二条命令。Hook 命令不弹模型那条审批窗。
- `http` 动作默认 `POST`。URL、body、header 做模板展开。有 body 且未设 `Content-Type` 时补 `application/json`。响应体截到 500 字符。非 2xx 记失败，但不中断主流程。阻塞请求不得卡住图路径事件循环。
- `async: true` 的非 `pre_tool_use` 规则在后台执行，主流程不等待。后台失败写入 tape，不回头改工具结果。

**Proof Artifacts:**

- Test: `pre_tool_use` 且 `reject: true` 时，匹配的 `write_file` 不落盘，模型收到的工具结果含拒绝原因和 hook `id`。
- Test: 同一调用若已被权限 deny 或 plan-only 拦住，不再执行该次 `pre_tool_use` 拒绝动作，文件仍不被改。
- Test: Hook 未拒绝时，写文件和跑命令仍走现有审批。用户拒绝后文件不被改。
- Test: 图路径和 loop 路径对同一条拒绝规则都不落盘，并返回同类错误结果。
- Test: `write_file` 成功后触发 `post_tool_use`；失败的写文件触发 `post_tool_use`，但不触发 `file_change`。
- Test: `command` 动作超时后主回合继续。带空格的 `$FILE_PATH` 不会被拆成额外命令。
- CLI: 临时工作区放入拒绝 `vendor/**` 写入的 Hook 后，`--mock --once` 让模型写该路径时，文件不存在，输出中能看到拒绝原因。

### Unit 4: 其余事件、`agent` 动作和三端接入

**Purpose:** 把剩余生命周期事件接到现有入口。`agent` 动作复用已有子 Agent。三端和双引擎行为一致。

**Functional Requirements:**

- `turn_start` 在用户消息进入模型回合前触发。本地斜杠命令不走模型，不触发 `turn_start`。`turn_end` 在本轮给出最终助手回复、达到步数上限、用户中断或模型报错后触发。
- `pre_send` 在每次 `model.next` 前触发，`post_receive` 在每次收到模型响应后触发。一轮里可以多次。
- `compact` 在自动压缩、溢出重试压缩或 `/compact` 实际改写了消息后触发。
- `error` 在模型 API 失败、工具执行抛错或其他回合级错误时触发。
- `command_execute` 在本地斜杠命令或工具快捷方式被识别并执行时触发。`$COMMAND` 为命令名，不含 `/`。
- `session_end` 在切换会话、删除当前会话、进程退出前结束当前会话时触发。`shutdown` 在 CLI / TUI 退出或网页服务关闭前触发。
- `agent` 动作应启动现有嵌套子 Agent，不能再调用 `task` 或 `explore`。审批回调继续向下传。plan-only 下只给只读工具。子 Agent 使用当前主循环模型，步数上限为 15。最终文本写入通知队列，不自动插入主对话。
- 子 Agent 内部的工具调用继续走 Unit 3 的共用入口，不能绕过项目 Hook。
- CLI `--once`、TUI、网页对同一份 Hook 配置应给出同类结果：`session_start` 提示能注入，拒绝规则能拦住工具，`/hooks` 能列出规则。
- 图路径和 loop 路径都应触发 `pre_send`、`post_receive`、`pre_tool_use`、`post_tool_use` 和 `compact`。
- 现有权限、取消、超时、MCP 审批、plan-only、Skill `inline` / `fork` 和规格 07 压缩不因 Hook 系统而放宽或收紧。
- `README.md` 应说明三份 Hook 文件的位置、追加合并、`/hooks`，以及 `pre_tool_use` 可以拒绝工具。`docs/design.md` 应补一句：Hook 只能追加拒绝，不能代替审批。

**Proof Artifacts:**

- Test: 模型回合会触发 `turn_start`、`pre_send`、`post_receive`、`turn_end`。本地 `/hooks` 触发 `command_execute`，不触发 `turn_start`。
- Test: `/compact` 实际改写消息后触发 `compact`。
- Test: `agent` 动作启动的子 Agent 不能调用 `task` 或 `explore`。plan-only 下该子 Agent 不能写文件。
- Test: 网页执行 `/hooks` 能列出与 CLI 相同的规则 `id`。网页会话的 `session_start` 提示能进入随后模型调用的 system prompt。
- Test: 打开 tape 后，一次被 Hook 拒绝的工具调用会在 `.microcode/turns.jsonl` 留下带该 hook `id` 的记录；同一原因也出现在工具结果中。
- Test: 权限、取消、超时、plan-only、MCP 审批和规格 07 压缩的现有测试继续通过。
- CLI: `--mock --once` 在带 `session_start` prompt Hook 的临时工作区启动后，发给模型的 system prompt 含 `<hook-notification>`。

## Non-Goals (Out of Scope)

1. **不引入 `.mewcode/`，也不做一份包办模型、权限、MCP 的总 `config.yaml`。**
2. **不把 Hook 写进 `permissions.yaml`。**
3. **不让 Hook 修改工具参数。**
4. **不让 Hook 代替权限系统，或在用户拒绝后强行执行。**
5. **不做独立文件监视进程。**
6. **不做 Hook 市场或远程下载规则。**
7. **不把 `once` 做成跨项目的永久开关。**
8. **不做网页上的 Hook 编辑器，也不改三栏布局。**
9. **不在第一期把 Hook 通知做成单独的网页状态面板。**

## Design Considerations

- `/hooks` 列表、跳过原因和拒绝结果使用本规格写明的固定措辞。
- `agent` 动作步数上限固定为 15。子 Agent 不能再开 `task` 或 `explore`。
- Hook 执行记录写入现有 tape。CLI 当场提示可写 stderr。TUI 和网页走现有事件流。拒绝原因以工具结果为准。
- 用户可见的 `/help` 和命令说明可以继续使用现有英文风格，只要信息完整。
- 条件字段名和模板变量名保持文档写法，便于对照示例。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。loop 路径也要接到同一套 Hook 加载和触发。
- 测试继续不联网、不调用真实模型。HTTP Hook 用本地假服务或替换请求函数证明。`agent` 动作用 `--mock` 或脚本模型证明。
- 用户级目录继续用 `MICROCODE_HOME` 指到临时目录。
- 用户可见的 SDD 说明和本规格使用中文。代码标识符、命令和路径保持现有形式。
- 项目已依赖 PyYAML，Hook 配置使用现有 YAML 解析，不新增依赖。
- `/hooks` 注册进现有命令表，供 `/help` 和补全使用。

## Technical Considerations

- 解析、条件和加载不绑定某一种执行引擎。会话入口和回合循环负责在对应时机调用引擎。
- loop 现在走 `ToolRegistry.execute()`，图路径直接调 `tools.node()`。共用入口必须同时覆盖这两处，以及子 Agent 工具调用。
- `once` 的已执行 `id` 记在会话状态中，恢复同一会话时仍然有效。`startup` 的 `once` 留在进程内。
- `prompt` 注入发生在 `build_system_prompt()` 之后，避免被记忆、`/init` 和 Skill 目录拼装冲掉。
- `agent` 动作复用 Skill `fork` 的“不能再开子 Agent”和审批传递，但不把子 Agent 中间过程写回主对话。
- 引擎在同步工具线程里运行。`async` Hook 用后台线程，不把 loop 路径改成必须依赖 asyncio。
- tape 继续作为回合的持久记录。会话恢复和压缩恢复仍读 session JSON，不读 tape。Hook 通知不进入 messages，因此不影响规格 07 的压缩配对。

## Security Considerations

- Hook 只读取约定的三份 YAML，不得借配置路径读出这些文件以外的内容。
- 内置写文件工具不能改写项目 Hook 文件，避免模型关掉拦截规则。
- Hook 拒绝发生在审批前，但不能放行权限 deny、只读模式或用户拒绝。
- `command` 动作的工作目录固定为项目根。模板替换值必须引用后再交给 shell。
- `http` 动作用于用户配置的通知地址。测试不访问真实外部服务。
- 证明使用临时目录、`--mock` 和本地 pytest，不读取或写入真实密钥。

## Success Metrics

1. **加载可用：** 三份 YAML 追加合并；坏规则跳过；`/hooks` 能列出规则和原因。
2. **提示可注入：** `session_start` 的 `prompt` 进入 system prompt，不写入对话历史；`once` 在同一会话中保持有效。
3. **拦截可演示：** `pre_tool_use` 拒绝后文件不被改，模型收到原因；权限 deny 和 plan-only 仍然优先。
4. **事后动作可用：** 写文件成功后能跑 `command` 或 `http`；失败写入 tape，不中断回合。
5. **子 Agent 可接上：** `agent` 动作能跑完，且不能再开嵌套 `task` / `explore`。
6. **三端和双引擎一致：** CLI、TUI、网页，以及图路径和 loop 路径，对同一套 Hook 给出同类结果。
7. **旧能力仍在：** 权限审批、plan-only、Skill、压缩恢复和三端入口继续工作。

## Open Questions

无。`/hooks` 措辞和 `agent` 步数上限已按推荐收口。
