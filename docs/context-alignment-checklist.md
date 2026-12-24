# 上下文系统对照清单

对照文档是 [Python源码解析：上下文压缩与溢写](https://my.feishu.cn/wiki/Fiy1wiYXXimKjdkSVSLcisRsnPc)。文档走读 MewCode 的两层压缩：Layer 1 工具结果预算与溢写，Layer 2 摘要旧消息并保留近期原文。下面按文档条目列出，并补上 MicroCode 已有、文档没写的行为。未勾选的项本次不做。

## 填写结果

已按你的勾选收口。原则选 **(B) 以文档为准**。冲突项按文档改：独立 context 模块、Layer 1 的 50_000 / 200_000 预算、按 `toolUseId` 就地替换、`O_EXCL` 溢写、Token 窗口与用量锚点、熔断、LLM 九段摘要、对话重建、恢复块、连续 user 合并、紧急压缩。

同时保留文档没写、但已勾选的现有行为：头尾预览、`[compacted]` 和 `read_file` 恢复说明、记忆注入、`/init`、技能目录、未发现 MCP 工具名、子代理隔离、过大工具参数裁剪。

第 14 题现选 `14.3`：继续用完整 messages 快照，压缩后覆盖保存。原则 (B) 里举例的 `compact_boundary` / JSONL 本次不做。`2.3` 仍成立：压缩模块返回边界对象，session 层把重建后的 messages 写入现有 JSON 和 graph 快照。

第 5 题未选 `5.3`。预览不改成文档的前 2KB + `<persisted-output>`，继续用头尾预览和 `[compacted]`。

后续已确认：

- 取消 `80000` 总字符阈值。Layer 1 每轮按 50_000 / 200_000 做工具结果预算。Layer 2 只在估算 Token 达到自动触发线时摘要。`/compact` 和紧急压缩跳过阈值和熔断。默认窗口 `200_000` 时，自动线 `167_000`。
- 摘要成功后不再裁正文。`15.6` 只在摘要失败、熔断、或 `/compact` 明确要求本地裁剪时作为退路。
- 新逻辑继续把 `[compacted]` 开头视为已压缩；旧路径仍可 `read_file`。新产生的结果写入替换缓存和 `{toolUseId}.txt`。
- 上下文窗口默认 `200_000`，允许环境变量覆盖。状态栏同时显示 Token 估算和字符数。
- 压缩逻辑放进独立模块。图路径、loop 路径、`/compact`、紧急压缩都调用它。网页回合走图路径，一并覆盖。

清单勾选与后续确认都已收口。

## 1. 对齐原则

- [ ] (A) 保留现有按字符裁剪、`/compact`、记忆注入和会话快照；只补文档缺口
- [x] (B) 以文档为准。冲突项改成文档写法，包括 Token 窗口、LLM 摘要、就地替换缓存、`compact_boundary`
- [ ] (C) 逐项决定：下面各题分别选择
- [ ] (D) 其他（请说明）

**推荐：** (A)。先补 Layer 1 预算和 Layer 2 摘要，不先改会话存储和记忆系统。

## 2. 模块与入口

文档把两层逻辑平铺在 `context/manager.py`，`__init__.py` 统一导出。连续 user 消息合并放在 `serialization.py`。`auto_compact` 返回 `CompactEvent`，session 层自行写盘。当前压缩集中在 `microcode/agent/compact.py`，由 `loop.py` 和 `graph.py` 在每次模型调用前调用。

- [x] 2.1 按文档拆出独立 context 模块，压缩逻辑不再和工具结果清理混在一个文件
- [ ] 2.2 继续放在 `microcode/agent/compact.py`，只补能力
- [x] 2.3 压缩模块不直接写 session；返回边界对象，由 session 层持久化
- [ ] 2.4 其他（请说明）

**推荐：** 2.2、2.3。

## 3. Layer 1 常量与触发

文档常量：单条 `SINGLE_RESULT_CHAR_LIMIT = 50_000`，聚合 `AGGREGATE_CHAR_LIMIT = 200_000`。就地替换后内容在后续轮次保持不变，保证 Prompt Cache 前缀稳定。当前默认总字符上限 `MICROCODE_COMPACT_CHARS=80000`；未超总上限时，即使单条工具结果很大也不溢写。超限后，旧回合里超过 400 字符的工具结果都会被裁成预览。

- [x] 3.1 增加单条 50_000 字符溢写，不依赖总上下文是否超限
- [x] 3.2 增加聚合 200_000 字符预算；超限时按大小降序，从最大的未替换结果开始溢写
- [ ] 3.3 保留现有总字符阈值，作为额外触发条件

后续确认：取消 `80000` 总字符阈值。Layer 1 每轮按 50_000 / 200_000 执行；Layer 2 只按 Token 自动触发线摘要。
- [ ] 3.4 继续只用 `MICROCODE_COMPACT_CHARS` 和 400 字符预览阈值
- [ ] 3.5 其他（请说明）

**推荐：** 3.1、3.2、3.3。总字符上限可继续作为本仓库的额外保护。

## 4. 就地替换与 Prompt Cache

文档用 `ContentReplacementState`（`set` + `dict`）记录已替换的 `tool_use_id` 和替换文本。已替换的结果在后续轮次直接复用同一段预览，不再重新生成。当前每次压缩都按当时内容重新写 stub；已带 `[compacted]` 前缀的消息不会二次包装，但没有稳定的替换缓存。

- [x] 4.1 增加替换状态：按 `toolUseId` 记住预览，后续轮次原样复用
- [x] 4.2 替换后的工具结果在后续请求里保持同一前缀，便于 Prompt Cache
- [ ] 4.3 继续只靠 `[compacted]` 前缀避免二次包装
- [ ] 4.4 其他（请说明）

**推荐：** 4.1、4.2。

## 5. 溢写文件与预览

文档 `persist_tool_result` 用 `{tool_use_id}.txt` 存盘，`os.O_EXCL` 独占创建，捕获 `FileExistsError`。预览取正文前 2KB，包在 `<persisted-output>` 里，并写明完整路径。当前文件名是 `{时间}-{工具名}-{sha1前10}.txt`，`write_text` 覆盖写入；预览保留头 200 和尾 200 字符，格式为 `[compacted] {tool} ({n} chars): saved {path} | {preview}`。系统提示要求模型用 `read_file` 读回完整结果。

- [x] 5.1 溢写文件名改为 `{toolUseId}.txt`
- [x] 5.2 用 `O_EXCL` 独占创建；文件已存在则复用，不覆盖
- [ ] 5.3 预览改为前 2KB，并用 `<persisted-output>` 标记
- [x] 5.4 继续保留头尾预览，避免丢掉末尾报错
- [x] 5.5 继续保留 `[compacted]` 和系统提示里的 `read_file` 恢复说明
- [ ] 5.6 其他（请说明）

**推荐：** 5.1、5.2、5.4、5.5。头尾预览对本仓库的命令输出更有用；2KB 可叠加，不必替换头尾。

## 6. 溢写文件清理

文档明确不做基于轮次的过期裁剪：一旦就地替换，后续轮次内容保持不变。当前每次压缩都会清理 `.microcode/tool-results/`：超过 7 天，或只保留最新 40 个文件。清理后，旧 stub 里的路径可能失效。

- [ ] 6.1 停止按天数和文件数删除已溢写结果
- [x] 6.2 保留清理，但只删会话里已经不再引用的文件
- [ ] 6.3 继续 7 天 / 40 文件清理
- [ ] 6.4 其他（请说明）

**推荐：** 6.2。磁盘可回收，同时避免 stub 指向已删文件。

## 7. Layer 2 阈值与 Token 估算

文档按 Token 窗口计算：`effectiveWindow - safetyMargin`。`SUMMARY_OUTPUT_RESERVE = 20_000`，自动压缩余量 13_000，手动余量 3_000。200K 窗口下自动触发线 167_000，手动 177_000。Token 用 `UsageAnchor`：有真实 API 用量时用精确基准加增量估算，没有时全量估算。当前只用字符数，没有上下文窗口、没有 Token 锚点。`UsageLedger` 会记录 `input_tokens`，但不参与压缩决策。

- [x] 7.1 增加模型上下文窗口配置，按 Token 计算自动/手动阈值
- [x] 7.2 用最近一次 API `input_tokens` 做锚点，再估算新增消息
- [x] 7.3 没有用量时回退到全量估算
- [ ] 7.4 继续只用字符阈值
- [ ] 7.5 其他（请说明）

**推荐：** 7.1、7.2、7.3。字符阈值可暂时并存。

## 8. 自动压缩入口、熔断与手动压缩

文档入口是 `auto_compact`。先做 Layer 1，再按裁剪后的视图估算 Token。超过阈值才压缩。连续失败 3 次后熔断，提示手动处理或使用 `/compact`。`manual=True` 跳过阈值检查和熔断器。当前每次模型调用前都跑 `compact_messages`；`/compact` 以 `force=True` 再裁一遍旧工具结果。没有失败计数，也没有熔断。

- [x] 8.1 自动压缩只在超过 Token 阈值时触发
- [x] 8.2 连续失败 3 次后熔断，并提示使用 `/compact`
- [x] 8.3 `/compact` 跳过阈值和熔断，强制压缩
- [ ] 8.4 继续每步按字符阈值裁剪，`/compact` 继续 `force=True`
- [ ] 8.5 其他（请说明）

**推荐：** 8.1、8.2、8.3。

## 9. 保留尾部与工具配对

文档保留近期原文：约 10_000 tokens、至少 5 条消息、最多 40_000 tokens。切割点若落在 `tool_result` 上，往前退到对应 `tool_use`。待摘要前缀估算不到 2000 tokens 则不压缩。当前只保护 system 和最近 1 个 user 回合；更早的 user / assistant 正文在仍超限时也会被裁成头尾预览。没有工具配对对齐，也没有最小前缀检查。

- [x] 9.1 按 Token 预算保留近期原文，并设最少消息数和上限
- [x] 9.2 切割点对齐工具调用和工具结果，保证配对完整
- [x] 9.3 前缀过短时跳过摘要
- [ ] 9.4 继续只保护最近 1 个 user 回合
- [ ] 9.5 其他（请说明）

**推荐：** 9.1、9.2、9.3。

## 10. 摘要生成

文档只把前缀序列化后发给 LLM，不传 tools。`SUMMARY_PROMPT` 要求先写 `<analysis>` 草稿，再写 `<summary>` 正文，正文含 9 段：Primary Request and Intent、Key Technical Concepts、Files and Code Sections、Errors and fixes、Problem Solving、All user messages、Pending Tasks、Current Work、Optional Next Step。找不到标签时回退为整段原文。摘要过长时丢掉最旧约 1/5 分组再试。当前压缩不调用模型，只做字符串裁剪。

- [x] 10.1 超阈值后调用当前模型生成结构化摘要
- [x] 10.2 摘要请求不传 tools，并在提示开头和结尾禁止调用工具
- [x] 10.3 摘要必须包含文档中的 9 段，尤其是「All user messages」原文保留
- [x] 10.4 提取 `<summary>`；找不到标签时回退为整段原文
- [x] 10.5 摘要失败或过长时按文档重试，失败计入熔断
- [ ] 10.6 继续只做本地裁剪，不增加 LLM 摘要
- [ ] 10.7 其他（请说明）

**推荐：** 10.1 至 10.5。这是文档 Layer 2 的核心缺口。

## 11. 对话重建与恢复块

文档压缩后的结构是：一条 user 消息（摘要 + 近期消息提示 + 会话记录路径 + 恢复块）加上保留的尾部原文，没有 assistant 确认消息。`replace_history` 同时清零 Token 锚点。恢复块包含最近读过的文件（最多 5 个，每个 5000 tokens）、已激活技能（总预算 25000 tokens）、可用工具列表，并提示不要根据摘要猜测代码细节。`RecoveryState` 按 path / name 去重，只保留最新快照。当前压缩后仍是原消息列表，只是旧工具结果被换成 stub；没有恢复块，也没有压缩后清零用量锚点。

- [x] 11.1 压缩后用「摘要 user 消息 + keep tail」重建对话
- [x] 11.2 压缩后清零 Token 锚点，下一轮重新估算
- [x] 11.3 增加恢复块：最近文件、已激活技能、可用工具
- [x] 11.4 恢复块标题和截断提示用中文
- [ ] 11.5 继续在原列表上就地替换，不重建对话
- [ ] 11.6 其他（请说明）

**推荐：** 11.1、11.2、11.3、11.4。

## 12. 连续 User 消息合并

文档在发给模型前合并连续的纯文本 user 消息，因为压缩后摘要 user 和 keep tail 的首条可能都是 user，而 Anthropic 要求 user/assistant 交替。当前 `to_langchain_messages` 按条转换，不合并连续 user。

- [x] 12.1 在发给模型前合并连续纯文本 user 消息
- [x] 12.2 不合并 `tool_result` 或其他非纯文本内容
- [ ] 12.3 保持现有逐条转换
- [ ] 12.4 其他（请说明）

**推荐：** 12.1、12.2。OpenAI 兼容接口通常也能接受合并后的单条 user。

## 13. 紧急压缩

文档在 Agent Loop 检测到上下文超长时，调用 `auto_compact(..., manual=True)` 做紧急压缩。自动压缩是预防，紧急压缩是治疗。当前没有识别「prompt too long」一类错误，超长时回合会直接失败。

- [x] 13.1 模型返回上下文超长时，强制压缩后重试本轮
- [x] 13.2 紧急压缩跳过阈值和熔断
- [ ] 13.3 继续让超长错误直接失败
- [ ] 13.4 其他（请说明）

**推荐：** 13.1、13.2。

## 14. 会话边界持久化

文档 `auto_compact` 返回 `CompactEvent`，其中 `CompactBoundary` 携带摘要和 keep tail。session 层追加 `compact_boundary` 到 JSONL。Resume 时找到最后一条 boundary，从它开始重建对话。当前 session 把完整 `messages` 列表存进 JSON；压缩后直接覆盖 `session.messages`。tape 只记录一行 compact 摘要，没有 boundary，resume 也不会从边界重建。

- [ ] 14.1 增加 `compact_boundary` 记录，保存摘要和 keep tail
- [ ] 14.2 Resume 从最后一条 boundary 重建对话
- [x] 14.3 继续用完整 messages 快照，压缩后覆盖保存
- [ ] 14.4 其他（请说明）

**推荐：** 14.3 先保留。边界持久化依赖 JSONL 会话格式，改动面大于压缩本身。若选 (B)，再改 14.1、14.2。

## 15. 文档没写、本仓库已有

这些能力不在对照文档里。对齐压缩时默认保留，除非你勾选删除。

- [x] 15.1 保留记忆注入：user / project / local，working / short / long / archival，检索后写入 system prompt
- [x] 15.2 保留 `/init` 的工作区说明和技能目录注入
- [x] 15.3 保留未发现 MCP 工具名列表和 `ToolSearch` 提示
- [x] 15.4 保留子代理独立上下文，父会话只收回摘要
- [x] 15.5 保留对过大 `assistant_tool_call` 参数的裁剪
- [x] 15.6 保留压缩后仍超限时，对旧 user / assistant 正文做头尾预览

后续说明：摘要成功后不再裁正文。`15.6` 只在摘要失败、熔断、或 `/compact` 明确要求本地裁剪时作为退路。
- [ ] 15.7 其他（请说明）

**推荐：** 15.1 至 15.6 全部保留。

## 本次范围摘要

要做：

- 拆出独立 context 模块；压缩模块返回边界对象，由 session 层持久化
- Layer 1：单条 50_000、聚合 200_000、按 `toolUseId` 溢写、`O_EXCL`、替换状态复用
- 预览继续保留头尾和 `[compacted]`，并写明存盘路径；系统提示继续要求 `read_file` 恢复
- 清理改为只删会话不再引用的溢写文件
- Layer 2：Token 阈值、用量锚点、熔断、保留近期原文、工具配对、LLM 九段摘要、对话重建、恢复块
- `/compact` 强制压缩；上下文超长时紧急压缩后重试
- 发给模型前合并连续纯文本 user 消息
- 压缩逻辑放进独立模块；图路径、loop 路径、`/compact`、紧急压缩都调用它
- 上下文窗口默认 `200_000`，允许环境变量覆盖；状态栏同时显示 Token 估算
- 旧 `[compacted]` stub 继续视为已压缩，旧路径仍可 `read_file`
- 摘要成功后不再裁正文；`15.6` 只作为摘要失败、熔断或 `/compact` 明确要求本地裁剪时的退路
- 取消 `80000` 总字符阈值；Layer 1 每轮做工具结果预算，Layer 2 只按 Token 自动线摘要
- 保留记忆、init、技能、MCP 提示、子代理隔离、过大工具参数裁剪

不做：

- 继续用 `MICROCODE_COMPACT_CHARS=80000` 触发压缩
- 把 session 从完整 messages 快照改成 JSONL `compact_boundary`
- Resume 从最后一条 boundary 重建对话
- 把预览改成前 2KB + `<persisted-output>`
- 删除记忆系统和现有 `[compacted]` 恢复提示
- 为对齐文档而取消头尾预览
