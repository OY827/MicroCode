# 06-spec-mcp-alignment.md

## Introduction/Overview

MicroCode 已经能从 `.microcode/mcp.json` 用 stdio 连接 MCP 服务器，并把工具交给模型。当前客户端是手写 JSON-RPC，只支持 stdio，工具会立刻进入每轮工具列表，网页也不连接 MCP。对照文档要求改用官方 SDK，补上 HTTP、重连、结果拆分和延迟加载。本功能按已确认的对照清单和澄清问题，把 MCP 模块对齐到文档，同时保留规格 04 / 05 的审批、取消和超时。

## Goals

- MCP 连接、会话和传输改由官方 `mcp` SDK 完成，不再手写 JSON-RPC。
- 配置继续使用 `.microcode/mcp.json`，并支持 stdio 与 Streamable HTTP。
- MCP 工具默认延迟加载；模型先看到未发现工具名，经 `ToolSearch` 后再拿到完整 schema。
- CLI、TUI、网页在进程启动时连接 MCP，网页回合可以调用已发现且已批准的 MCP 工具。
- 规格 04 / 05 的规则、模式、审批、取消和超时继续生效。旧的 `mcp__...` 规则仍能匹配新工具名。

## User Stories

- **作为使用 MicroCode 改代码的人**，我想连接本地或 HTTP 上的 MCP 服务器，这样模型能用这些外部工具，而不只限于内置工具。
- **作为使用 MicroCode 改代码的人**，我想让 MCP 工具先按名字被发现、再暴露参数，这样工具很多时不会一次塞满上下文。
- **作为使用网页的人**，我想在网页回合里也能调用已连接的 MCP 工具，这样不必回到命令行才能用这些服务器。
- **作为维护 MicroCode 的工程师**，我想继续用现有审批和 `/mcp`，并且旧的 `mcp__...` 权限规则仍然有效，这样规格 04 / 05 不用重做。

## Demoable Units of Work

### Unit 1: 官方 SDK 连接、配置和传输

**Purpose:** 用官方 SDK 完成配置读取、stdio / HTTP 连接、发现工具和关闭，并让单个服务器失败不影响其他服务器。

**Functional Requirements:**

- 系统应依赖官方 Python `mcp` SDK。连接后通过 `ClientSession` 完成 `initialize`、`tools/list` 和 `tools/call`。本次不再手写 JSON-RPC，也不再保留 `content-length` 客户端。
- 系统应按职责拆成三层：单个连接的建立与关闭、多服务器管理、把 MCP 工具适配成内部工具。管理层不处理传输细节，连接层不负责工具注册。
- 配置文件仍为工作区 `.microcode/mcp.json`，根字段仍为 `mcpServers`。每个服务器可包含 `command`、`args`、`env`、`url`、`headers`、`enabled`。`enabled` 为 `false` 时不连接，状态为 disabled。
- 有 `command` 时走 stdio。没有 `command` 但有 `url` 时走 Streamable HTTP。两者都没有时，该服务器记为 error，不连接。
- `env` 和 `headers` 中的 `${VAR}` 应替换为对应环境变量；找不到该变量时保留原文 `${VAR}`。
- stdio 子进程使用 SDK 的最小默认环境，再叠加已经展开的配置 `env`。不把当前进程的全部环境变量复制给子进程。
- 配置里若仍有 `protocol` 字段，忽略该字段，不因此失败。stdio 只使用 SDK 的换行分隔 JSON-RPC。
- `mcp.json` 缺失时视为没有服务器。文件存在但无法解析，或根结构不是对象、`mcpServers` 不是对象时，明确报错，不得再显示成“没有服务器”。
- HTTP 连接使用配置中的 `url` 和已展开的 `headers`。只跟随同一站点内的重定向；跨站点重定向失败并给出错误。本次不做 OAuth。
- 每个已连接客户端应能判断是否存活。调用前若已断开，先重连再执行；重连失败则返回错误，不抛到回合外。调用失败后把该连接标为断开。按服务器名获取客户端时，没有实例就创建，已断开就关闭旧连接并重建。
- 启动时逐个连接已启用的服务器并拉取工具列表。一个服务器失败不影响其他服务器，错误进入该服务器的状态。
- CLI、TUI、网页服务都在进程启动时连接 MCP，退出时关闭全部连接。关闭失败只记日志，不中断退出。
- stdio 服务器的 stderr 按对照文档丢弃，避免管道堵死。超时说明不再依赖 stderr 尾部文本。
- `/mcp` 继续显示各服务器状态。网页连接成功后，状态应反映已连接、失败或 disabled，而不再写“网页未连接”。

**Proof Artifacts:**

- Test: 本地 stdio 替身能完成握手、列出工具；工具的远程名仍用于 `tools/call`。
- Test: 配置了 `url` 的本地 HTTP 替身能连接并列出工具；测试不访问外网。
- Test: `${VAR}` 能展开；stdio 子进程看不到当前进程里未写入 `env` 的变量。
- Test: 无效 `mcp.json` 明确报错；一个坏服务器不影响另一个好服务器。
- Test: 调用前断开的连接会先重连；重连失败返回错误。
- CLI: 启动后 `/mcp` 能显示已连接服务器；进程退出后连接被关闭。

### Unit 2: 工具适配、命名和调用结果

**Purpose:** 把 MCP 工具变成内部工具，使用文档中的名字，校验参数，并按类型整理返回内容。真正调用前仍走现有审批。

**Functional Requirements:**

- 注册到工具表的名字应为 `mcp_<server>_<tool>`。服务器名和工具名中的非字母数字字符按现有规则收成 `_`，并转为小写。调用 MCP 服务器时仍使用服务器上的原始工具名。
- MCP 工具的 `inputSchema` 应交给模型。缺少 schema 时，仍使用宽松的 object schema。
- 调用前应按 schema 校验参数类型和必填项。校验失败时不向 MCP 服务器发出 `tools/call`，并把失败结果交回模型。
- 返回内容按类型整理：文本取原文；图片写成 `[image: <mime>]`；嵌入资源有文本则取文本，否则写成 `[binary resource: <uri>]`；没有任何内容时返回 `(no output)`。`isError` 为真时，该次工具结果为失败。
- MCP 调用继续先走与内置工具相同的规则、模式和审批。白名单不自动放行 MCP。`read`、deny 和用户拒绝仍阻止 `tools/call`。`yes`、allow 和用户放行后才发出调用。
- 读取规则时，旧名字 `mcp__<server>__<tool>` 视为对应新名字 `mcp_<server>_<tool>` 的别名。新写入的始终允许规则只写新名字。
- 审批摘要和拒绝说明继续只包含工具名，不包含调用参数，也不包含密钥或令牌。
- 取消仍结束本轮并丢弃晚到的 MCP 结果。超时仍不当成取消。MCP 工具的执行超时继续使用现有 MCP 时限，判断时同时识别新名字和旧的 `mcp__` 前缀，以免别名路径漏掉超时。
- plan-only 打开后，MCP 的 `tools/call` 仍按非只读工具拦截。本次不把 MCP 工具改成只读工具。

**Proof Artifacts:**

- Test: 连接本地替身后，注册名是 `mcp_fake_echo`，不再注册 `mcp__fake__echo`。
- Test: 缺少必填参数时，替身收不到 `tools/call`。
- Test: 文本、图片、嵌入资源和空结果分别得到约定字符串。
- Test: 本地 deny 写成 `mcp__fake__echo(*)` 时，新工具 `mcp_fake_echo` 仍被拒绝，替身收不到调用。
- Test: `ask` 下无规则时进入审批；用户拒绝后替身收不到调用；拒绝说明不含参数。
- Test: 取消进行中的 MCP 调用后，晚到结果不进入会话。

### Unit 3: 延迟加载、ToolSearch 和运行面

**Purpose:** MCP 工具默认不进入每轮工具列表。模型根据 system prompt 中的未发现名字调用 `ToolSearch`，命中后再使用完整 schema。CLI、TUI、网页使用同一套已连接工具。

**Functional Requirements:**

- 从 MCP 服务器取回的工具默认延迟加载，不进入每轮交给模型的工具列表。
- 每轮 system prompt 应列出尚未发现的 MCP 工具名。没有未发现工具时，不追加这段名单。
- 至少有一个 MCP 工具时，注册内置工具 `ToolSearch`。没有任何 MCP 工具时，不注册 `ToolSearch`。
- `ToolSearch` 不延迟加载，始终进入工具列表。它只搜索已经取回的 MCP 工具名和描述，不向 MCP 服务器发出 `tools/call`，也不走 MCP 审批。
- `ToolSearch` 视为只读工具：plan-only 打开时仍可搜索。它不改变 plan-only 对 MCP `tools/call` 的拦截。
- 查询以 `select:` 开头时，按逗号分隔的名字精确查找。否则按评分搜索：完整查询匹配工具名加 10 分，匹配描述加 5 分；查询拆成单词后，每个词匹配工具名加 3 分，匹配描述加 1 分。按总分降序排列。
- 搜索命中后，把这些工具标为已发现。下一轮工具列表包含它们的完整 schema，system prompt 中不再把它们列为未发现。
- 已发现集合在当前进程内保持。进程重启后重新变为未发现。本次不把已发现集合写入会话文件。
- 默认图路径、CLI、TUI、网页使用同一套已连接 MCP 工具、延迟加载和 `ToolSearch`。`MICROCODE_AGENT_ENGINE=loop` 使用启动时放入工具表的同一批 MCP 工具；本次不改 loop 的循环结构。
- 网页服务启动时连接 MCP，网页回合可以搜索并调用已发现的 MCP 工具。本次不新增网页上的单独连接按钮。
- 权限拒绝、校验失败、重连失败和用户拒绝都作为该次工具的失败结果返回。默认图路径把该结果交回模型，本轮继续。

**Proof Artifacts:**

- Test: 刚连接时，模型工具列表不含 MCP 工具 schema，但含 `ToolSearch`；system prompt 含未发现工具名。
- Test: `ToolSearch` 的 `select:` 和关键词搜索能命中目标工具；关键词结果按 10/5/3/1 分制排序。
- Test: 搜索命中后的下一轮，工具列表含该 MCP 工具的完整 schema。
- Test: 没有 MCP 服务器时，工具列表不含 `ToolSearch`。
- Test: 网页服务启动后会连接本地 MCP 替身；现有“网页源码不得出现 `connect_mcp`”的断言改为证明网页会连接。
- Test: 规格 04 / 05 中 MCP deny、`read` 拦截和拒绝后本轮继续的用例，改用新工具名后继续通过。

## Non-Goals (Out of Scope)

1. **不做 MCP resources、prompts、sampling。** 对照文档这篇只写工具适配。
2. **不做 OAuth。** HTTP 认证本次只使用 `headers` 和 `${VAR}`。
3. **不保留手写 JSON-RPC，也不再兼容 `content-length` 帧格式。**
4. **不把已发现工具集合持久化到会话文件。**
5. **不改规格 04 / 05 的规则层、模式名、白名单、黑名单和禁写名单。** 只为 MCP 工具名增加旧名级别名。
6. **不改 plan-only 的独立开关语义。** MCP `tools/call` 仍是非只读调用。
7. **不做 OS 级沙箱。** MCP 进程内部的文件访问本次仍不关进路径沙箱。
8. **不在网页上新增单独的 MCP 连接按钮。** 连接发生在网页服务启动时。

## Design Considerations

- `/mcp` 继续作为查看入口。连接成功或失败都写在现有状态文本里。
- 延迟加载不改变审批面板。只有模型真正调用已发现的 MCP 工具，且规则未给出结论时，才出现本次、本会话、始终允许或拒绝。
- `ToolSearch` 的返回应包含命中工具的名字、描述和 schema，便于模型在下一轮调用。
- 网页三栏布局保持不变。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。MCP 工具仍通过现有工具表交给模型和执行。
- 测试继续不联网、不调用真实模型。stdio 使用本地替身；HTTP 使用本机临时服务器。
- 用户级目录继续用 `MICROCODE_HOME` 指到临时目录。
- 新增依赖只加入官方 `mcp` SDK。HTTP 客户端使用 SDK 所需的实现，不另做一套传输。

## Technical Considerations

- 现行 MCP 规范要求 stdio 消息以换行分隔，且不得包含内嵌换行。官方 Python SDK 的 stdio 客户端按这个格式收发。来源为 MCP 规范 Transports 与 Python SDK 客户端文档，文档持续更新。
- SDK 客户端是异步的。实现可以把异步会话接到现有同步工具 `run()` 上，但对外仍表现为一次工具调用，并继续支持取消和超时。
- Streamable HTTP 使用 SDK 的 `streamable_http_client`。自定义头放在 SDK 要求的 HTTP 客户端上。来源为 Python SDK Client transports 文档。
- SDK 默认不把调用方的完整环境交给 stdio 子进程。需要的变量通过配置 `env` 显式传入。
- 规则 glob 继续沿用规格 04。MCP 规则继续匹配参数的稳定单行 JSON，`*` 可匹配任意参数文本。
- `${VAR}` 展开使用环境变量的当前值，不执行命令替换。

## Security Considerations

- MCP 调用仍先审批，再 `tools/call`。延迟加载和 `ToolSearch` 不能绕过 deny、`read` 或用户拒绝。
- stdio 子进程不继承当前进程的完整环境，降低把 `MICROCODE_API_KEY` 传给外部服务器的机会。
- HTTP `headers` 中的令牌只发给配置的 `url`。跨站点重定向不跟随。
- `/mcp`、错误信息和证明不得写出 headers 或 env 里的密钥、令牌。
- 证明使用临时目录和本地替身，不提交真实 `mcp.json` 里的密钥。
- 内置写类工具继续不能改写 `.microcode/mcp.json`。

## Success Metrics

1. **官方 SDK 接通：** 本地 stdio 替身和本机 HTTP 替身都能连接、列工具、调用工具。
2. **延迟加载生效：** 未搜索前模型看不到 MCP 工具 schema；`ToolSearch` 命中后的下一轮可以看到。
3. **网页能调用：** 网页服务启动并连接后，网页回合可以搜索并调用 MCP 替身工具。
4. **旧审批仍在：** deny、`read`、用户拒绝仍然阻止调用；旧的 `mcp__...` deny 规则仍能拦住新工具名。
5. **失败可继续：** 单服务器失败、校验失败、重连失败都作为工具失败返回，本轮继续。

## Open Questions

1. `ToolSearch` 未指定返回条数时，默认最多返回多少条。这不影响搜索模式和评分规则。实现时可先采用 5。
2. 重连失败和 schema 校验失败的英文句子可以由实现选择，只要能看出失败原因，且不含调用参数和密钥。
3. 已发现集合在 `--resume` 后是否保留。本次按进程内保持、重启后清空处理；若以后要跨会话保留，再单独立项。
