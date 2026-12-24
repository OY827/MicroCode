# 07-spec-context-alignment.md

## Introduction/Overview

MicroCode 现在用整段对话的字符数决定是否压缩。默认超过 80000 字符后，才把旧工具结果裁成预览，必要时再裁旧的 user / assistant 正文。对照文档要求改成两层：先按工具结果预算溢写，再在 Token 接近窗口上限时用模型摘要旧消息，并保留近期原文。本功能按已确认的对照清单和第 1 轮澄清问题，把上下文压缩对齐到文档，同时保留记忆注入、`/init`、技能目录、MCP 提示、子代理隔离，以及现有 messages 快照会话。

## Goals

- 每轮调用模型前先做 Layer 1：单条工具结果超过 50_000 字符就溢写，未替换结果合计超过 200_000 也溢写。
- Layer 2 只在估算 Token 达到自动触发线时摘要旧消息。默认窗口 200_000 时，自动线为 167_000。80000 字符不再触发压缩。
- `/compact` 和紧急压缩强制做 Layer 2。摘要失败、熔断或 mock 给不出摘要时，走本地裁剪退路，不把回合作失败。
- 图路径、loop 路径、`/compact`、紧急压缩共用独立压缩模块。压缩后仍用现有 session JSON 和 graph 快照覆盖保存。
- CLI `/status`、TUI 状态和网页会话状态同时显示 Token 估算、窗口、自动触发线和字符数。

## User Stories

- **作为使用 MicroCode 改代码的人**，我想让超长工具结果先落到磁盘、对话里只留稳定预览，这样长命令输出不会每轮都重新塞进上下文。
- **作为使用 MicroCode 改代码的人**，我想在对话接近模型窗口时自动摘要旧消息，并保留近期原文和用户原话，这样长任务不会因为上下文撑满而中断。
- **作为使用 `/compact` 的人**，我想主动压缩当前会话，并在摘要失败时仍能把上下文缩短，这样不必等到自动触发。
- **作为使用网页或 TUI 的人**，我想看到当前 Token 估算和触发线，并在任一端执行 `/compact` 后看到结果，这样不必只靠字符数猜测何时会压缩。
- **作为维护 MicroCode 的工程师**，我想继续用现有记忆、权限、MCP 和会话恢复，这样这次只改压缩，不重做其他子系统。

## Demoable Units of Work

### Unit 1: Layer 1 工具结果预算与溢写

**Purpose:** 每轮先处理超长工具结果。完整正文写到磁盘，对话里留下可复用的预览，后续轮次保持同一段替换文本。

**Functional Requirements:**

- 系统应把压缩逻辑放到独立模块。图路径、loop 路径、`/compact` 和紧急压缩都调用该模块。压缩模块不直接写 session 文件，只返回压缩结果和边界信息；session 层把更新后的 messages 写入现有快照。
- 每轮调用模型前，系统应先做 Layer 1，再决定是否做 Layer 2。Layer 1 不依赖 Token 是否达到自动线，也不再依赖 80000 字符总阈值。
- 单条工具结果超过 50_000 字符时，系统应溢写完整正文，并把该条结果替换为预览。
- 本轮尚未替换的工具结果合计超过 200_000 字符时，系统应按大小降序，从最大的开始溢写，直到合计回到上限以内。
- 溢写文件名应为 `{toolUseId}.txt`，目录仍为工作区 `.microcode/tool-results/`。写入使用独占创建；文件已存在时复用，不覆盖。
- 预览继续使用 `[compacted]` 开头，保留头尾预览，并写明保存路径。系统提示继续要求模型用 `read_file` 读取该路径以恢复全文。本次不改成前 2KB 或 `<persisted-output>`。
- 系统应按 `toolUseId` 记住已替换预览。后续轮次对同一 id 原样重放该预览，不重新生成。已决定不替换的结果继续保留原文。
- 正文以 `[compacted]` 开头的旧工具结果视为已压缩。旧 stub 里的路径仍可用 `read_file` 读取。新产生的结果写入替换缓存和 `{toolUseId}.txt`。
- 清理溢写文件时，只删除当前 messages、恢复块或摘要正文都不再出现的路径。仍被引用的文件不得删除。不再按 7 天或最多 40 个文件清理。
- 过大的 `assistant_tool_call` 参数继续按现有规则裁剪。子代理继续使用独立上下文，父会话只收回摘要。

**Proof Artifacts:**

- Test: 单条工具结果超过 50_000 字符时，即使估算 Token 未到自动线，也会写出 `{toolUseId}.txt`，消息变成 `[compacted]` 预览。
- Test: 多条未替换结果合计超过 200_000 时，先溢写最大的一条。
- Test: 同一 `toolUseId` 在下一轮仍得到完全相同的预览文本。
- Test: 以 `[compacted]` 开头的旧 stub 不会被二次包装；旧路径仍能对应到已有文件。
- Test: 当前对话仍引用的溢写文件不会被清理；不再引用的文件可以删除。
- Test: 独占创建遇到已存在文件时不覆盖原文。

### Unit 2: Layer 2 Token 阈值、摘要和对话重建

**Purpose:** 在上下文接近窗口上限时，用当前模型摘要旧消息，重建为“摘要 user 消息 + 近期原文”，并补回压缩后仍需要的关键上下文。

**Functional Requirements:**

- 系统应提供上下文窗口配置，默认 200_000，允许用环境变量覆盖。`MICROCODE_MAX_TOKENS` 仍只表示单次生成上限，不表示窗口大小。
- 自动触发线 = 窗口 − 20_000 − 13_000。手动触发线 = 窗口 − 20_000 − 3_000。默认窗口下，自动线为 167_000，手动线为 177_000。自动路径只使用自动线。
- Token 估算：若已有最近一次 API `input_tokens`，用该锚点加上新增消息的增量估算。没有锚点、冷启动或刚压缩清零锚点后，用当前消息字符数除以 4 做全量估算。状态栏和压缩使用同一估算。
- Layer 1 完成后，若估算 Token 低于自动线，系统应直接调用模型，不做 Layer 2。
- 估算 Token 达到自动线时，系统应尝试 Layer 2。待摘要前缀估算不到 2000 tokens 时跳过，不记为失败。
- Layer 2 应保留近期原文：约 10_000 tokens，至少 5 条消息，最多 40_000 tokens。切割点若落在工具结果上，应退到对应的工具调用，保证配对完整。
- 摘要请求只发送待摘要前缀，不传 tools。提示开头和结尾都禁止调用工具。摘要正文须包含 9 段：Primary Request and Intent、Key Technical Concepts、Files and Code Sections、Errors and fixes、Problem Solving、All user messages、Pending Tasks、Current Work、Optional Next Step。其中 All user messages 应尽量保留用户原话。
- 系统应提取 `<summary>` 正文。找不到标签时，回退为整段模型输出，不因此抛错。摘要过长时，按文档丢掉最旧约 1/5 分组后重试。
- 摘要成功后，对话应重建为一条 user 消息加上 keep tail。该 user 消息包含摘要、近期消息提示、会话记录路径和恢复块。不追加 assistant 确认消息。摘要成功后不再裁剪 user / assistant 正文。
- 恢复块应包含：最近读过的文件，最多 5 个，每个最多约 5000 tokens；已激活技能，总预算约 25000 tokens；当前可用工具列表。标题和截断提示使用中文。末尾提示模型不要根据摘要猜测代码细节。文件按路径去重，技能按名称去重，只保留最新快照。
- 压缩成功后应清零 Token 锚点。下一轮重新估算。
- 发给模型前，系统应合并连续的纯文本 user 消息。不合并 tool result 或其他非纯文本内容。
- 连续失败 3 次后，自动 Layer 2 熔断，并提示使用 `/compact`。熔断期间自动路径不再调用模型做摘要。
- 记忆注入、`/init` 工作区说明、技能目录和未发现 MCP 工具名继续写入 system prompt。

**Proof Artifacts:**

- Test: 默认窗口下，估算 Token 低于 167_000 时不调用摘要模型。
- Test: 有 `input_tokens` 时，估算使用锚点加增量；无锚点时使用字符数除以 4。
- Test: 达到自动线且脚本模型返回 `<summary>` 时，对话变成摘要 user 消息加 keep tail，且 keep tail 中的工具调用和工具结果成对。
- Test: 摘要请求的工具列表为空。摘要文本含 9 段标题。
- Test: 找不到 `<summary>` 时使用整段输出。前缀过短时跳过摘要。
- Test: 恢复块含中文标题，以及最近文件、已激活技能和可用工具。
- Test: 发给模型前，摘要 user 与随后的纯文本 user 被合并；tool result 不被合并。
- Test: 连续 3 次摘要失败后，再次达到自动线时不再调用摘要模型，并给出使用 `/compact` 的提示。

### Unit 3: `/compact`、紧急压缩和本地退路

**Purpose:** 用户可以强制压缩。模型返回上下文超长时，系统先压缩再重试。摘要不可用时，本地裁剪保证回合还能继续。

**Functional Requirements:**

- `/compact` 应强制做 Layer 2，跳过 Token 阈值和熔断。CLI、TUI、网页都使用同一入口。
- 模型返回上下文超长时，系统应按紧急压缩强制做 Layer 2，跳过阈值和熔断；成功后重试本轮。自动压缩是预防，紧急压缩是超长后的补救。
- 摘要失败、当前是 mock / 脚本模型且给不出带 `<summary>` 的文本、或模型不可用时，系统应走本地裁剪退路：可继续溢写或裁剪旧工具结果，必要时对旧 user / assistant 正文做头尾预览。退路不得把本轮直接判为失败。
- mock / 脚本模型若返回带 `<summary>` 的文本，应走完整 Layer 2。
- `/compact` 在摘要失败时同样走本地裁剪退路，并让用户看到压缩结果说明。
- 压缩模块返回的边界信息由 session 层保存为更新后的 messages 快照。Resume 继续读取现有 session JSON；若 graph 线程已有记录，仍可按现有规则用 graph 消息覆盖。本次不写 JSONL `compact_boundary`，Resume 也不从 boundary 重建。
- tape 可继续记录一行 compact 摘要，但不作为对话恢复来源。

**Proof Artifacts:**

- Test: `/compact` 在 Token 未到自动线时仍会尝试 Layer 2。
- Test: 脚本模型返回 `<summary>` 时，`/compact` 后 messages 为摘要加 keep tail，并写回 session 快照。
- Test: 脚本模型给不出 `<summary>` 时，`/compact` 走本地裁剪，命令有结果说明，会话仍可继续。
- Test: 模型错误表示上下文超长时，系统强制压缩并重试；重试使用压缩后的 messages。
- Test: `--resume` 读到的是压缩后的 messages 快照，而不是压缩前的完整旧历史。
- CLI: `/compact` 能打印压缩结果。`/status` 在压缩前后都能显示 Token 估算。

### Unit 4: 状态展示与三端接入

**Purpose:** 用户在 CLI、TUI、网页都能看到真正的压缩条件和压缩结果。网页回合走图路径，自动获得同一套压缩行为。

**Functional Requirements:**

- CLI `/status`、TUI 状态和网页会话状态应同时显示：当前字符数、Token 估算、上下文窗口、自动触发线。不再把 80000 显示成压缩上限。
- `/compact` 的结果在 CLI、TUI、网页都能看到。
- 网页回合走默认图路径，因此自动使用同一套 Layer 1、Layer 2、紧急压缩和连续 user 合并。
- loop 路径与图路径使用同一压缩模块，避免切换引擎后压缩语义变化。
- 现有权限、取消、超时、plan-only、MCP 审批不因压缩改造而放宽或收紧。

**Proof Artifacts:**

- Test: `/status` 文本包含 Token 估算、窗口和自动触发线，且不再出现以 80000 为上限的压缩提示。
- Test: 图路径和 loop 路径在相同超长工具结果下都会写出溢写文件。
- Test: 网页 `/compact` 或等价本地命令能更新会话 messages，并返回可见结果。
- CLI: `--mock` 下执行 `/status` 能看到 Token 估算；执行 `/compact` 能看到结果说明。

## Non-Goals (Out of Scope)

1. **不把 session 改成 JSONL，也不做 `compact_boundary` 持久化和按 boundary 重建。** 继续覆盖保存 messages 快照。
2. **不把预览改成前 2KB 或 `<persisted-output>`。** 继续使用 `[compacted]` 和头尾预览。
3. **不再用 80000 字符阈值触发压缩。**
4. **不重做记忆系统。** 记忆注入、检索和分层保持现状。
5. **不取消子代理独立上下文。**
6. **不在本次实现 Prompt Cache 的 `cache_control` 开关。** 只保证已替换工具结果在后续轮次文本稳定。
7. **不改权限、MCP、取消和超时的既有规则。**

## Design Considerations

- `/compact` 继续作为手动压缩入口。成功或退路完成后，向用户显示简短结果，而不是把摘要全文再打印一遍。
- 状态文本同时保留字符数和 Token 估算，避免只看到其中一种数字。
- 恢复块使用中文标题：「最近读过的文件」「已激活的技能」「可用工具」「内容已截断」。
- 网页三栏布局保持不变。本次不新增单独的压缩设置页。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径；loop 路径保留，但压缩改调同一模块。
- 测试继续不联网、不调用真实模型。Layer 2 用脚本模型返回或不返回 `<summary>`。
- 用户可见的 SDD 说明和本规格使用中文。代码标识符、命令和路径保持现有形式。
- 用户级目录继续用 `MICROCODE_HOME` 指到临时目录。

## Technical Considerations

- Anthropic 与 OpenAI 的提示缓存都按请求前缀匹配。前缀中任何字节变化都会使后续缓存失效。因此已替换的工具结果在后续轮次必须重放同一段预览。来源为 Anthropic Prompt caching 文档和 OpenAI Prompt caching / Keep the prefix unchanged 文档，均为持续更新的官方文档。本次不新增 cache 开关，只保证替换文本稳定。
- 压缩模块返回边界信息，由 session 层写入现有快照。这样压缩逻辑不依赖 session 文件格式。
- 无锚点时的 Token 估算沿用现有 `字符数 / 4`。这与状态栏估算保持一致。
- 上下文超长的识别以实现能稳定判断为准，至少覆盖常见的 prompt / context / token 超长错误。识别不到时，仍按普通模型错误处理。
- 摘要调用使用当前会话模型，不另配摘要专用模型。
- 子代理使用自己的消息列表，因此使用独立的替换状态和恢复状态。

## Security Considerations

- 溢写文件写在工作区 `.microcode/tool-results/`，内容来自工具结果，可能含仓库代码或命令输出。证明使用临时目录，不提交这些文件。
- 摘要请求会把待摘要对话发给当前模型。不得把 API 密钥写入摘要、状态、证明或溢写文件名。
- `read_file` 恢复溢写内容时，仍走现有路径沙箱和读权限。
- 清理只删除确认不再被当前上下文引用的溢写文件，避免误删仍被 stub 指向的文件。

## Success Metrics

1. **Layer 1 生效：** 单条超过 50_000 字符的工具结果会溢写，且后续轮次预览文本不变。
2. **Layer 2 按 Token 触发：** 默认窗口下，未到 167_000 不自动摘要；到达后能重建为摘要加近期原文。
3. **手动和紧急压缩可用：** `/compact` 能强制压缩；上下文超长后能压缩并重试。
4. **失败可继续：** mock 给不出摘要、摘要失败或熔断时，回合不因此直接失败。
5. **三端可见：** CLI、TUI、网页都能看到 Token 估算和 `/compact` 结果。
6. **旧能力仍在：** 记忆、`/init`、技能、MCP 提示、子代理隔离和 session 快照恢复继续工作。

## Open Questions

1. 上下文超长错误的具体匹配句子可以由实现选择，只要常见 provider 的超长失败能进入紧急压缩，普通错误不会误触发。
2. 环境变量名可以采用 `MICROCODE_CONTEXT_WINDOW`，只要默认值是 200_000 且能覆盖。
3. `/compact` 结果说明的具体措辞可以由实现选择，只要能区分摘要成功和本地退路。
