# 07-tasks-context-alignment.md

对应规格：`docs/specs/07-spec-context-alignment/07-spec-context-alignment.md`

实现时采用以下已记录假设：

- 上下文窗口环境变量使用 `MICROCODE_CONTEXT_WINDOW`，默认 `200_000`。
- 无锚点时 Token 估算使用现有 `字符数 / 4`。
- 上下文超长错误至少匹配常见的 prompt / context / token 超长失败；识别不到时按普通模型错误处理。
- `/compact` 结果说明能区分摘要成功和本地退路即可，具体措辞由实现选择。
- 子代理使用独立的替换状态和恢复状态。
- 会话继续覆盖保存 messages 快照，不做 JSONL `compact_boundary`。
- 预览继续使用 `[compacted]` 和头尾预览，不改成 `<persisted-output>`。
- 不再用 80000 字符阈值触发压缩。
- 测试不联网、不调用真实模型。Layer 2 用脚本模型返回或不返回 `<summary>`。
- 用户级目录用 `MICROCODE_HOME` 指到临时目录。
- 网页保持三栏布局，不新增压缩设置页。
- 压缩逻辑放到 `microcode/context/`。现有 `microcode/agent/compact.py` 可保留为兼容入口，但图路径、loop 路径、`/compact` 和紧急压缩都走新模块。

父任务按依赖排列：先做 Layer 1 溢写，再做 Layer 2 摘要，然后做手动 / 紧急压缩和退路，最后改状态展示并接到图路径、loop 路径和网页。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；用 pytest 回归；默认图路径；超长上下文目前写的是压缩旧工具结果并保留最近一轮；`--mock` 可离线运行 | 与规格 07 冲突：README 仍写按最近一轮压缩旧工具结果。以规格 07 的两层压缩为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；开发依赖为 pytest | none |
| `web/package.json` | yes | 网页用 Vite + React；`npm run build` 产出静态文件；`oxlint` 做前端检查 | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏布局 | none |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json` 和 `docs/design.md` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `microcode/context/__init__.py` | 新建：导出压缩入口、窗口配置和状态字段。 |
| `microcode/context/manager.py` | 新建：Layer 1 预算、溢写、替换缓存、Layer 2 摘要、重建、熔断和本地退路。 |
| `microcode/agent/compact.py` | 现有压缩入口。改为兼容转发，或把共享常量留给旧导入。 |
| `microcode/agent/loop.py` | loop 路径每轮改为调用新压缩模块，并处理紧急压缩重试。 |
| `microcode/agent/graph.py` | 默认图路径每轮改为调用新压缩模块，并处理紧急压缩重试。 |
| `microcode/agent/prompt.py` | 继续注入 `[compacted]` 恢复说明、记忆、`/init`、技能和 MCP 未发现名单。 |
| `microcode/model/messages.py` | 发给模型前合并连续纯文本 user 消息。 |
| `microcode/model/config.py` | 读取 `MICROCODE_CONTEXT_WINDOW`，默认 200_000。 |
| `microcode/model/usage.py` | Token 锚点和无锚点时的字符数除以 4 估算。 |
| `microcode/app/status.py` | `/status` 同时显示字符数、Token 估算、窗口和自动触发线。 |
| `microcode/app/repl.py` | `/compact` 改为强制 Layer 2，失败时走本地退路。 |
| `microcode/app/main.py` | CLI 启动后继续组装 system prompt；Resume 仍读 messages 快照。 |
| `microcode/session/store.py` | 压缩后覆盖保存 messages；Resume 不从 boundary 重建。 |
| `microcode/server/sessions.py` | 网页会话状态补上 Token 估算、窗口和自动触发线。 |
| `microcode/server/turns.py` | 网页 `/compact` 走同一入口，并返回可见结果。 |
| `microcode/tools/task.py` | 子代理继续独立上下文，并使用独立替换 / 恢复状态。 |
| `microcode/tui/commands.py` | TUI 继续提供 `/status` 和 `/compact`。 |
| `.env.example` | 补充 `MICROCODE_CONTEXT_WINDOW` 说明。 |
| `README.md` | 把“压缩旧工具结果并保留最近一轮”改成两层压缩说明。 |
| `tests/test_compact.py` | 现有压缩回归。去掉 80000 触发假设，改为 Layer 1 预算。 |
| `tests/test_context_alignment.py` | 新建：Layer 1、Layer 2、`/compact`、紧急压缩、熔断、恢复块和合并 user。 |
| `tests/test_status.py` | `/status` 不再把 80000 当作压缩上限。 |
| `tests/test_usage.py` | 用量展示与 Token 估算口径一致。 |
| `tests/test_session.py` | Resume 读到压缩后的 messages 快照。 |
| `tests/test_web_commands.py` | 网页 `/status` 和 `/compact` 可见结果。 |
| `tests/test_lc_messages.py` | 连续纯文本 user 合并，且不合并 tool result。 |
| `tests/test_task.py` | 子代理仍只把摘要交还父会话。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。
- 新增测试放在 `tests/`，与现有 `test_*.py` 命名一致。
- 本次不改网页三栏布局。若网页只展示服务端返回的状态字段，可不改 `web/src/App.jsx`；若前端写死了 80000，再改对应展示。
- 证明材料只用临时目录、`--mock`、脚本模型和本地 pytest，不写入真实密钥。
- 现有权限、取消、超时、plan-only 和 MCP 审批测试应继续通过。

## Tasks

### [x] 1.0 做 Layer 1 工具结果预算、溢写和稳定替换

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_compact.py tests/test_context_alignment.py -q` 中与 Layer 1 相关的用例通过，证明单条超过 50_000 字符时，即使 Token 未到自动线，也会写出 `.microcode/tool-results/{toolUseId}.txt`，消息变成 `[compacted]` 头尾预览。
- Test: 多条未替换结果合计超过 200_000 时，先溢写最大的一条。
- Test: 同一 `toolUseId` 在下一轮仍得到完全相同的预览文本。
- Test: 以 `[compacted]` 开头的旧 stub 不会被二次包装；旧路径仍能对应到已有文件。
- Test: 当前 messages、恢复块或摘要正文仍引用的溢写文件不会被清理；不再引用的文件可以删除。
- Test: 独占创建遇到已存在文件时不覆盖原文。

#### 1.0 Tasks

- [x] 1.1 新建 `microcode/context/`。提供压缩入口，返回更新后的 messages 和边界信息。压缩模块不写 session 文件。`microcode/agent/compact.py` 保留兼容导入，但不再用 80000 字符决定是否压缩。
- [x] 1.2 实现 Layer 1：单条超过 50_000 字符就溢写；未替换结果合计超过 200_000 时按大小降序溢写。Layer 1 每轮都跑，不看 Token 自动线。
- [x] 1.3 溢写到 `.microcode/tool-results/{toolUseId}.txt`。用独占创建；文件已存在则复用，不覆盖。预览以 `[compacted]` 开头，保留头尾，并写明路径。
- [x] 1.4 按 `toolUseId` 保存替换状态。已替换的后续轮次原样重放预览；已决定不替换的保留原文。以 `[compacted]` 开头的旧 stub 视为已压缩。
- [x] 1.5 清理时只删除当前 messages、恢复块或摘要正文都不再出现的溢写文件。去掉按 7 天或最多 40 个文件删除。过大的 `assistant_tool_call` 参数继续按现有规则裁剪。
- [x] 1.6 更新 `tests/test_compact.py`，并在 `tests/test_context_alignment.py` 覆盖：50_000 单条溢写、200_000 聚合先处理最大项、预览稳定、旧 stub 兼容、按引用清理、独占创建不覆盖。运行任务 1.0 列出的 Layer 1 测试命令。

### [x] 2.0 按 Token 自动线做 Layer 2 摘要、重建对话和恢复块

#### 2.0 Proof Artifact(s)

- Test: 默认窗口下，估算 Token 低于 167_000 时不调用摘要模型。
- Test: 有 `input_tokens` 时，估算使用锚点加增量；无锚点时使用字符数除以 4。
- Test: 达到自动线且脚本模型返回 `<summary>` 时，对话变成摘要 user 消息加 keep tail，且 keep tail 中的工具调用和工具结果成对。
- Test: 摘要请求的工具列表为空。摘要文本含 9 段标题，其中包括 All user messages。
- Test: 找不到 `<summary>` 时使用整段输出。前缀过短时跳过摘要，不记为失败。
- Test: 恢复块含中文标题「最近读过的文件」「已激活的技能」「可用工具」「内容已截断」，以及最近文件、已激活技能和可用工具。
- Test: 发给模型前，摘要 user 与随后的纯文本 user 被合并；tool result 不被合并。
- Test: 连续 3 次摘要失败后，再次达到自动线时不再调用摘要模型，并给出使用 `/compact` 的提示。

#### 2.0 Tasks

- [x] 2.1 在 `microcode/model/config.py` 和 `.env.example` 增加 `MICROCODE_CONTEXT_WINDOW`，默认 200_000。实现自动线 `窗口 - 20000 - 13000` 和手动线 `窗口 - 20000 - 3000`。`MICROCODE_MAX_TOKENS` 仍只表示生成上限。
- [x] 2.2 在 `microcode/model/usage.py` 记录 Token 锚点。有最近一次 `input_tokens` 时用锚点加增量；否则用字符数除以 4。压缩成功后清零锚点。
- [x] 2.3 Layer 1 之后估算 Token。低于自动线则不调用摘要模型。达到自动线且前缀不少于 2000 tokens 时做 Layer 2。保留约 10_000 tokens、至少 5 条、最多 40_000 tokens 的近期原文，并保证工具调用和工具结果成对。
- [x] 2.4 摘要请求不传 tools，提示开头和结尾禁止调用工具。正文要求 9 段，All user messages 尽量保留用户原话。提取 `<summary>`；找不到标签时用整段输出。摘要过长时丢掉最旧约 1/5 分组后重试。
- [x] 2.5 摘要成功后重建为一条 user 消息加 keep tail。该 user 消息含摘要、近期提示、会话路径和恢复块。恢复块使用中文标题，收录最多 5 个最近文件、已激活技能和可用工具。成功后不再裁剪正文。
- [x] 2.6 更新 `microcode/model/messages.py`，合并连续纯文本 user，不合并 tool result。连续 3 次摘要失败后熔断，并提示使用 `/compact`。`microcode/agent/prompt.py` 继续注入记忆、`/init`、技能和 MCP 未发现名单。
- [x] 2.7 在 `tests/test_context_alignment.py` 和 `tests/test_lc_messages.py` 覆盖任务 2.0 的全部证明：自动线、锚点估算、压缩后清零锚点、摘要重建、空工具列表、9 段标题、标签回退、摘要过长时丢掉最旧分组后重试、短前缀跳过、恢复块、user 合并和熔断。

### [x] 3.0 接通 `/compact`、紧急压缩、本地退路和 session 快照

#### 3.0 Proof Artifact(s)

- Test: `/compact` 在 Token 未到自动线时仍会尝试 Layer 2。
- Test: 脚本模型返回 `<summary>` 时，`/compact` 后 messages 为摘要加 keep tail，并写回 session 快照。
- Test: 脚本模型给不出 `<summary>` 时，`/compact` 走本地裁剪，命令有结果说明，会话仍可继续。
- Test: 模型错误表示上下文超长时，系统强制压缩并重试；重试使用压缩后的 messages。
- Test: `--resume` 读到的是压缩后的 messages 快照，而不是压缩前的完整旧历史。
- CLI: 在临时工作区用 `--mock` 执行 `/compact`，能打印压缩结果说明。证明中不出现真实密钥。

#### 3.0 Tasks

- [x] 3.1 更新 `microcode/app/repl.py`：`/compact` 强制 Layer 2，跳过阈值和熔断。CLI、TUI 走同一入口。结果说明区分摘要成功和本地退路。
- [x] 3.2 在 `microcode/agent/graph.py` 和 `microcode/agent/loop.py` 识别上下文超长错误。识别到后强制 Layer 2，成功则用压缩后的 messages 重试本轮。
- [x] 3.3 摘要失败、mock / 脚本模型给不出 `<summary>`、或模型不可用时，走本地裁剪退路，不把本轮判为失败。脚本模型若返回 `<summary>`，走完整 Layer 2。
- [x] 3.4 更新 `microcode/session/store.py` 和会话保存路径：压缩后覆盖写入 messages 快照。Resume 继续读 session JSON；graph 线程有记录时仍可按现有规则覆盖。不写 JSONL `compact_boundary`。tape 只记一行 compact 摘要。
- [x] 3.5 在 `tests/test_context_alignment.py`、`tests/test_session.py` 覆盖强制 `/compact`、摘要成功写回快照、mock 退路、超长重试和 Resume 读到压缩后历史。
- [x] 3.6 在临时工作区做 CLI 证明：`--mock` 下执行 `/compact`，输出含结果说明，且不含真实密钥。

### [x] 4.0 更新状态展示，并让图路径、loop 路径和网页共用压缩模块

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_status.py tests/test_usage.py -q` 通过，且 `/status` 文本包含 Token 估算、窗口和自动触发线，不再出现以 80000 为上限的压缩提示。
- Test: 图路径和 loop 路径在相同超长工具结果下都会写出溢写文件。
- Test: 网页 `/compact` 或等价本地命令能更新会话 messages，并返回可见结果。
- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_compact.py tests/test_context_alignment.py tests/test_status.py -q` 通过。
- Test: `.\.venv\Scripts\python.exe -m pytest -q` 全部通过。
- CLI: `--mock` 下执行 `/status` 能看到 Token 估算、窗口和自动触发线；执行 `/compact` 能看到结果说明。
- 检查：记忆注入、`/init`、技能目录、MCP 提示和子代理隔离仍在；网页三栏布局保持不变。

#### 4.0 Tasks

- [x] 4.1 更新 `microcode/app/status.py`、`microcode/model/usage.py` 和 `microcode/server/sessions.py`：同时显示字符数、Token 估算、窗口和自动触发线。去掉以 80000 为上限的展示。
- [x] 4.2 让 `microcode/agent/graph.py` 和 `microcode/agent/loop.py` 都调用新压缩模块。网页回合继续走图路径，因此自动获得 Layer 1、Layer 2、紧急压缩和 user 合并。
- [x] 4.3 更新 `microcode/server/turns.py` 和 `tests/test_web_commands.py`：网页 `/status` 能看到 Token 字段，网页 `/compact` 能更新 messages 并返回可见结果。
- [x] 4.4 更新 `microcode/tools/task.py`：子代理使用独立替换状态和恢复状态，父会话仍只收回摘要。确认 `microcode/agent/prompt.py` 仍注入记忆、`/init`、技能和 MCP 名单。
- [x] 4.5 更新 `README.md` 中的压缩说明，使其与两层压缩一致。如网页前端写死了 80000，只改状态展示，不改三栏布局。
- [x] 4.6 运行任务 4.0 列出的状态测试、对齐测试和全量 pytest。做 CLI `--mock` 的 `/status` 与 `/compact` 证明。确认权限、取消、超时、plan-only 和 MCP 审批回归仍通过。
