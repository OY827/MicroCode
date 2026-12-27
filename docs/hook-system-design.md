# Hook 系统设计

对照文档：

- [理论学习：Hook 生命周期钩子](https://my.feishu.cn/wiki/Vu9XwxTWViDpovkzlOqcfLqHnyg)
- [Python源码解析：事件钩子与条件匹配](https://my.feishu.cn/wiki/R38hwexRaiPsuAkiXXPcLyGMnVc)

本文只做设计，不改代码。目标是把文档里的「事件 + 条件 + 动作」接到 MicroCode 现有的权限、plan-only、双引擎和三端入口上。第 18 节的五项选择已按推荐确认，后续规格以这些选择为准。

## 1. 要解决什么

MicroCode 已经能改文件、跑命令、压缩上下文、执行斜杠命令。缺的是用户可声明的自动化：写完 Python 后格式化、禁止改 `vendor/`、新会话注入项目说明、拦截高危删除命令。这些动作触发条件固定，不该每次靠人盯着。

Hook 系统让用户在生命周期事件上挂规则。规则匹配后执行命令、注入提示、发 HTTP，或把事件交给已有子 Agent。Hook 是辅助层：失败只记日志，不把主回合打崩。唯一能拦住工具的事件是 `pre_tool_use`。

## 2. 现状与接入约束

当前仓库没有 Hook 模块。相关能力已经分散在这些位置：

| 能力 | 现状 | 对 Hook 的含义 |
| --- | --- | --- |
| 工具执行 | loop 走 `ToolRegistry.execute()`；图路径直接调 `tools.node()` | 拦截点必须收成一处，否则双引擎行为会分叉 |
| 权限 | `.microcode/permissions.yaml` 静态规则 + 审批 | Hook 只能追加拒绝，不能绕过 deny、read 模式或用户点 No |
| plan-only | 图路径拦截非只读工具 | `pre_tool_use` 发生在 plan-only 放行之后、真正执行之前 |
| 命令防护 | `Bash` 走 `refuse_command` | 模型命令继续走现有防护；Hook 自己的 `command` 动作是用户配置，另定边界 |
| 子 Agent | 已有 `task` / `explore` / Skill `fork` | `agent` 动作不必做成空 stub |
| 配置目录 | 项目用 `.microcode/`，用户级用 `MICROCODE_HOME` 或 `~/.microcode/` | 不引入 `.mewcode/` |
| 运行时 | loop 同步；图路径在线程里跑工具；网页服务是长驻进程 | 引擎用同步 API + 锁；`once` 不能只按进程算 |
| 工具名 | `write_file`、`Bash`，参数是 `path`、`command` | 示例和条件按本仓库工具名写。写文件仍用 `write_file`，不要写成 `WriteFile` |

规格 09 已确认本项目不使用 `.mewcode/`。Hook 配置跟 Skill、权限、MCP 走同一套目录约定。

## 3. 设计原则

1. **配置优于编码。** 自动化写成 YAML，不把格式化、拦截、通知写进 Agent 循环。
2. **权限只收紧，不放松。** Hook 可以拒绝一次工具调用，不能把 deny 改成 allow，也不能跳过审批。
3. **双引擎、三端同一套规则。** CLI、TUI、网页，以及 `graph` / `loop`，对同一条 Hook 给出同类结果。
4. **辅助失败不拖垮主流程。** 除 `pre_tool_use` 的拒绝结果外，Hook 出错只记日志。
5. **先接上现有运行时。** `agent` 动作复用已有子 Agent，不新做一套嵌套循环。

## 4. 模块划分

新增独立包 `microcode/hooks/`，按文档拆职责，避免把匹配、执行、加载揉进 `loop.py`：

| 文件 | 职责 |
| --- | --- |
| `events.py` | 生命周期事件枚举 |
| `models.py` | `Hook`、`Action`、`HookContext`、`ActionResult`、`ToolRejectedError` |
| `conditions.py` | 条件解析和求值 |
| `executors.py` | `command` / `prompt` / `http` / `agent` |
| `loader.py` | 读 YAML、校验、预解析条件、追加合并 |
| `engine.py` | 匹配、分发、`pre_tool_use` 拦截、提示队列、通知队列 |

对外只暴露加载引擎、触发事件、取出待注入提示。Agent 循环、工具入口、会话切换和斜杠命令分发只调用这些接口。

## 5. 配置放哪，怎么合并

三个文件，追加合并，不是「找到一份就停」：

1. 用户级：`$MICROCODE_HOME/hooks.yaml`，未设置时用 `~/.microcode/hooks.yaml`
2. 项目级：`<cwd>/.microcode/hooks.yaml`
3. 本地级：`<cwd>/.microcode/hooks.local.yaml`

加载顺序是用户级、项目级、本地级。三份规则同时生效。同名 `id` 时，后加载的覆盖先加载的，方便本地临时关掉一条项目规则。

`.gitignore` 现在忽略 `.microcode/*`，只放行 `permissions.yaml`。项目级 `hooks.yaml` 需要同样放行，才能随仓库被 review。`hooks.local.yaml` 继续忽略。

内置写文件工具禁止改写：

- `.microcode/hooks.yaml`
- `.microcode/hooks.local.yaml`

避免模型自己改掉拦截规则。用户仍可用编辑器改这些文件。

文件不存在视为没有 Hook。单条规则非法时跳过该条并提示，其他规则继续加载。整份 YAML 无法解析时，该文件视为空，并给出路径和原因。

每轮开始前检查三个文件的修改时间。有变化就重新加载。`once` 的已执行标记按 `id` 保留；`id` 消失则丢掉对应标记。

建议再提供 `/hooks`：列出已加载规则、来源文件和跳过原因。`/hooks reload` 强制重读。这两条是本项目的使用入口，文档没有要求，但是三端都需要能看见当前规则。

## 6. 一条规则长什么样

```yaml
hooks:
  - id: auto-format
    event: post_tool_use
    if: tool == "write_file" && args.path ~= "*.py"
    action:
      type: command
      command: "python -m black $FILE_PATH"
      timeout: 10
```

字段：

| 字段 | 含义 |
| --- | --- |
| `id` | 必填，稳定标识。用于日志、`once` 和覆盖 |
| `event` | 必填，必须是合法事件名 |
| `if` | 可选。省略表示该事件下无条件执行 |
| `action` | 必填 |
| `reject` | 仅 `pre_tool_use` 可用。为真时，动作跑完后拒绝这次工具调用 |
| `once` | 当前会话只执行一次 |
| `async` | 后台执行。`pre_tool_use` 禁止 |

`timeout` 写在 `action` 里，单位秒，默认 30。`command` 和 `http` 共用。

## 7. 事件

保留文档的 15 个事件，触发点按 MicroCode 现有流程落位。

### 7.1 会话与进程

| 事件 | 触发时机 |
| --- | --- |
| `startup` | CLI / TUI / 网页服务完成启动装配之后 |
| `shutdown` | 进程退出、网页服务关闭之前 |
| `session_start` | 新建会话，或 `/session resume`、`--resume` 绑上一个会话之后 |
| `session_end` | 切换会话、删除当前会话、进程退出前结束当前会话 |

网页服务是长驻进程。`startup` 在服务起来时发生一次；每个浏览器会话仍各自触发 `session_start`。

### 7.2 回合与模型

| 事件 | 触发时机 |
| --- | --- |
| `turn_start` | 用户消息进入模型回合之前。本地斜杠命令不走模型，不触发 |
| `pre_send` | 每次调用 `model.next` 之前 |
| `post_receive` | 每次收到模型响应之后 |
| `turn_end` | 本轮给出最终助手回复、达到步数上限、用户中断或模型报错之后 |
| `compact` | 自动压缩、溢出重试压缩、`/compact` 实际改写了消息之后 |
| `error` | 模型 API 失败、工具执行抛错、Hook 之外的回合级错误 |

`pre_send` / `post_receive` 按模型步触发，一轮里可能多次。`turn_start` / `turn_end` 按用户回合触发。

### 7.3 工具、权限、命令、文件

| 事件 | 触发时机 |
| --- | --- |
| `pre_tool_use` | 工具真正执行前。这是唯一能拒绝的事件 |
| `post_tool_use` | 工具返回之后，无论成功失败 |
| `permission_request` | 即将向用户要写文件或跑命令审批时 |
| `command_execute` | 本地斜杠命令、工具快捷方式被识别并执行时 |
| `file_change` | `write_file` / `edit_file` / `patch_file` / 批量改文件成功落盘后 |

`file_change` 由写工具成功结果派生，第一期不做独立文件系统监视。用户在编辑器里改文件，不会触发这条事件。

## 8. 工具拦截顺序

一次工具调用按下面顺序走。前面已经拒绝的，后面不再执行。

```text
未知工具 / 未发现的 MCP 工具
  -> plan-only 或 read 模式拦截
  -> pre_tool_use Hook（可 reject）
  -> 工具内部的权限规则和用户审批
  -> 真正执行
  -> post_tool_use
  -> 若写文件成功，再发 file_change
```

这样安排有三个原因：

1. plan-only 和只读模式已经决定「这轮不能改」，不必再跑拦截 Hook，也不该弹出审批。
2. Hook 按参数内容做细粒度拒绝，例如 `Bash` 的 `rm -rf`。拦在审批前，用户不用先点一次 Yes。
3. 权限 deny、用户点 No、`--yes` 自动允许，都保持原样。Hook 不能把这些结果改成允许。

`pre_tool_use` 必须同步。匹配到的规则按合并后的列表顺序执行。某条 `reject: true` 时，先跑完该条动作，把动作输出当作拒绝原因，立即返回，后面的 Hook 不再跑。拒绝原因作为失败的工具结果回到模型，模型可以改策略。

loop 和图路径现在不是同一个调用口。实现时要加一个共用的 `invoke_tool()`：先跑上述门闩，再进入现有 ToolNode。`task`、`explore`、Skill `fork` 里的工具也走这个入口，子 Agent 不能绕过项目 Hook。

图路径会并行跑多个只读工具。引擎内部用锁保护 `once` 标记和两个队列。`pre_tool_use` 仍按单次调用同步等待。

## 9. 条件

语法与文档一致，加载时预解析，运行时只求值。

- 运算符：`==`、`!=`、`=~`（正则）、`~=`（glob）
- 组合：只用 `&&`，或只用 `||`，禁止混用
- 正则可写成 `/pattern/`
- 未知字段当空字符串，不报错
- 正则本身非法时，该叶子条件为假

条件字段：

| 字段 | 取值 |
| --- | --- |
| `tool` | 工具名，例如 `write_file`、`Bash` |
| `event` | 事件名 |
| `args.xxx` | 工具参数。`args.path`、`args.command` 是最常用的 |
| `command` | 斜杠命令名，不含 `/` |

glob 按文档支持 `*`、`?`、`**`。本仓库跑在 Windows 上，路径比较前把 `\` 归一成 `/`。`*.py` 匹配文件名；`vendor/**` 匹配目录下任意深度。

文档示例里的 `WriteFile` 在本项目中应写成 `write_file`。命令工具名是 `Bash`：

```yaml
if: tool == "write_file" && args.path ~= "vendor/**"
if: tool == "Bash" && args.command =~ /rm\s+-rf\s+\//
```

已经保存的 Hook 条件如果仍写 `tool == "run_command"`，不会自动改成 `Bash`，需要人手改。

权限规则继续用自己的 `tool(pattern)` 语法。Hook 条件不复用那套括号写法，避免两套匹配搅在一起。权限管「这个工具/路径能不能做」，Hook 管「这次参数内容要不要额外动作或拒绝」。

## 10. 上下文变量

每次触发都构造 `HookContext`：

- `event_name`、`tool_name`、`tool_args`
- `file_path`：优先 `args.path`，没有则空
- `message`：用户消息、斜杠命令原文或 prompt 相关文本
- `error`：错误事件或失败工具的文本
- `command_name`：斜杠命令名

模板替换：

- `$EVENT` `$TOOL_NAME` `$FILE_PATH` `$MESSAGE` `$ERROR`
- `$TOOL_ARGS.xxx`
- `$COMMAND`

未定义变量替换成空字符串。条件取值和模板替换分开：条件用 `tool` / `args.command`，模板用 `$TOOL_NAME` / `$TOOL_ARGS.command`。

## 11. 四种动作

### 11.1 command

在工作区根目录执行 shell 命令，合并 stdout/stderr，用退出码判断成败。超时后结束进程并等待退出。默认 30 秒，上限 120 秒，与 `Bash` 对齐。

Hook 命令来自用户配置，不走模型那条审批弹窗。它仍受工作区边界约束：工作目录固定为项目根，不提供任意 `cwd`。Windows 上走本机默认 shell，与现有进程执行方式一致。

模板会把工具参数拼进命令行，例如 `$FILE_PATH`。实现时应对替换值做适合当前 shell 的引用，避免路径里的空格或 `&` 变成第二条命令。这是本项目相对文档示例要补上的安全细节。

### 11.2 prompt

只做模板展开。成功后进入提示队列。下一次 `model.next` 之前取出，以

```text
<hook-notification>
...
</hook-notification>
```

追加到当前 system prompt，不写入对话历史，也不新增一条 `role=system` 消息。`build_system_prompt()` 继续负责记忆、`/init` 和 Skill 目录；Hook 提示在它之后追加。

`post_tool_use` 里产生的 prompt，要等到下一步模型调用才能被读到。这与文档一致。

### 11.3 http

用标准库发请求。阻塞调用放到工作线程，避免卡住图路径的事件循环。默认 `POST`，有 body 且未设 `Content-Type` 时补 `application/json`。URL、body、header 都做模板展开。响应体截到 500 字符。非 2xx 记失败，但不中断主流程。

适合 Slack 通知这类场景，默认建议加 `async: true`。

### 11.4 agent

文档把这一项留作 stub，因为 MewCode 当时还没有子 Agent。MicroCode 已有 `task`、`explore` 和 Skill `fork`，所以本项目直接接到现有嵌套运行时：

- 使用与 `fork` 相同的约束：不能再开 `task` / `explore`，审批回调继续向下传
- plan-only 下只给只读工具
- 子 Agent 的最终文本写入通知队列，不自动插入主对话
- 需要让主模型看见结论时，另写一条 `prompt` Hook，或把 `agent` 和后续人工查看结合起来

第一期如果要缩小范围，可以把 `agent` 做成「配置能加载、执行时记一条未启用日志」。推荐直接接上，因为运行时已经在。

## 12. once、async 和错误

`once: true` 表示**当前会话**只执行一次。标记放在会话状态里，恢复同一会话时仍然有效；`/session new` 后重新计算。进程重启后，若恢复的是同一会话，也保持已执行。这和文档「重启即重置」不同，是因为网页服务和 `--resume` 都会跨请求继续同一会话。`startup` 上的 `once` 仍按进程计算。

`async: true` 把动作丢到后台线程，主流程不等待。`pre_tool_use` 配置了 `async` 时，加载阶段直接拒绝该条规则。后台失败写入 tape，不回头改工具结果。

除 `reject` 把工具结果改成失败外，Hook 失败不改变工具成败，不中断回合，不改写助手回复。

## 13. 和 Agent 循环怎么接

```text
startup
session_start
loop:
  处理本地斜杠命令 -> command_execute
  turn_start
  如需要则 compact -> compact
  取出 prompt 队列，写入本步 system prompt
  pre_send
  model.next
  post_receive
  对每个 tool call:
    invoke_tool:
      pre_tool_use
      执行或拒绝
      post_tool_use
      必要时 file_change
  turn_end
session_end
shutdown
```

`run_agent_turn` 默认进图路径，`MICROCODE_AGENT_ENGINE=loop` 才走原来的 for 循环。两条路径都要在 `model.next` 前后、工具调用前后、压缩之后触发同一组事件。会话级事件放在 `main.py`、REPL 会话切换和网页 `sessions` 入口，不放进单轮循环内部。

通知按现有回合记录分流，不把 tape 和 stderr 当成二选一：

- `pre_tool_use` 的拒绝原因写入失败的工具结果，模型和用户都从这条结果看到原因和 `hook id`。
- `prompt` 只注入下一步的 system prompt，不写入会话历史。
- 每条 Hook 的执行记录追加到 `.microcode/turns.jsonl`，带 `id`、事件、成败、是否拒绝和耗时。`/tape` 和 `trace_report.py` 按现有方式查看。写盘失败忽略，正文按 tape 现有长度截断。
- 当场提示走各端已有通道：CLI 打到 stderr，TUI 和网页走现有事件流。不为 Hook 单做网页状态面板。

排空通知队列时只记账、只发给当前界面，不等待 `async` Hook 跑完，也不把通知写进 messages。只有 `pre_tool_use` 会同步挡住工具执行。

## 14. 加载校验

加载时一次做完，失败即跳过该条：

- `id`、`event`、`action`、`action.type` 必填
- 事件名必须在枚举中
- 动作类型只能是 `command`、`prompt`、`http`、`agent`
- `command` 必须有 `command`；`prompt` 必须有 `message`；`http` 必须有 `url`；`agent` 必须有 `prompt`
- `reject` 只能用于 `pre_tool_use`
- `async` 不能用于 `pre_tool_use`
- `if` 必须能解析；`&&` 与 `||` 混用视为非法
- `timeout` 必须是正整数

错误信息带上文件路径和 `id`，便于改配置。

## 15. 示例

写完 Python 后格式化：

```yaml
hooks:
  - id: auto-format
    event: post_tool_use
    if: tool == "write_file" && args.path ~= "*.py"
    action:
      type: command
      command: "python -m black $FILE_PATH"
```

禁止改 `vendor/`：

```yaml
  - id: block-vendor
    event: pre_tool_use
    if: tool == "write_file" && args.path ~= "vendor/**"
    reject: true
    action:
      type: command
      command: "echo vendor 目录由包管理工具管理，请勿手动修改"
```

新会话注入项目说明：

```yaml
  - id: project-context
    event: session_start
    once: true
    action:
      type: prompt
      message: "先阅读 README.md 和 docs/design.md，再改代码。"
```

拦截高危删除：

```yaml
  - id: block-dangerous-rm
    event: pre_tool_use
    if: tool == "Bash" && args.command =~ /rm\s+-rf\s+\//
    reject: true
    action:
      type: prompt
      message: "检测到高危删除命令，已拦截。"
```

这里用 `prompt` 作为拒绝原因，模型下一步能读到说明。若只需要日志，也可以用 `command` 的 `echo`。

写文件后发通知：

```yaml
  - id: notify-write
    event: post_tool_use
    if: tool == "write_file"
    async: true
    action:
      type: http
      url: "https://example.invalid/hooks/microcode"
      body: '{"text": "MicroCode 修改了 $FILE_PATH"}'
```

## 16. 非目标

第一期不做这些事：

- 不引入 `.mewcode/`，也不做一份包办模型、权限、MCP 的总 `config.yaml`
- 不让 Hook 修改工具参数，只允许拒绝或事后动作
- 不让 Hook 代替权限系统，或在用户拒绝后强行执行
- 不做独立文件监视进程
- 不做 Hook 市场、远程下载规则
- 不把 `once` 做成跨项目的永久开关
- 不在第一期做网页上的 Hook 编辑器

## 17. 建议的落地顺序

1. 模型、条件、加载合并和校验。先能读三份 YAML，列出规则。
2. 引擎、同步执行、`prompt` 队列。接上 `session_start` 和 system prompt 注入。
3. 共用 `invoke_tool()`，接上 `pre_tool_use` / `post_tool_use`，保证双引擎和子 Agent 都经过。
4. `command` / `http`、超时、async、Windows 路径。
5. 其余事件、`/hooks`、配置热重载、禁写 Hook 文件。
6. `agent` 动作接到现有子 Agent。

验收时至少覆盖：项目规则与用户规则同时生效；`reject` 后模型收到原因且文件未被改；权限 deny 仍然优先；plan-only 下写工具仍被拦；`graph` 与 `loop` 对同一条 Hook 结果同类；CLI、TUI、网页都能触发 `session_start` 提示。

## 18. 已确认的选择

下面五项已按推荐确认：

1. **配置文件名。** 使用独立的 `hooks.yaml`，不把 Hook 塞进现有 `permissions.yaml`。
2. **`once` 的范围。** 按会话保留，适配 `--resume` 和网页长驻进程。`startup` 上的 `once` 仍按进程计算。
3. **`agent` 动作。** 直接复用现有子 Agent，不做长期 stub。
4. **`/hooks`。** 做只读列表和 reload，方便确认规则有没有加载上。
5. **项目级 `hooks.yaml` 是否入库。** 像 `permissions.yaml` 一样放行 gitignore，让拦截规则能被 review。

另外两处也已确认：`/hooks` 使用与 `/skills` 同类的固定措辞；`agent` 动作步数上限为 15，与 `task` 的 `general` 子 Agent 相同。
