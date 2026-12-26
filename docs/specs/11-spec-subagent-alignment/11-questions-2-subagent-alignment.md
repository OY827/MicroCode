# 11 澄清问题第 2 轮 - 子 Agent 对齐

请直接在本文件中回答下面每一题（勾选一项或多项，或在题目下补充说明）。保存后告诉我即可继续写规格。

第 1 轮已确认：

- `Agent` 按 MCP 同一套延迟加载：初始列表不出现，先经 `ToolSearch` 发现后再给完整 schema
- 后台通知在下一次模型请求前注入；`--once` 等到本轮后台任务结束并写入通知后再退出
- 取消仍结束本轮并停止前台子 Agent；另外提供与取消分开的切后台入口
- plan-only 下只允许只读 Explore / Plan；拦截 Fork、`general`、Verification 和可写后台任务
- Explore 可调用 `git` 和现有判定为只读的 `run_command`，仍走审批；plan-only 下继续拦住命令
- 用可选环境变量映射 `haiku` / `sonnet` / `opus`，未配置则回退父循环模型
- `permissionMode` 按推荐落地，但不能绕过 deny、`read`、plan-only 和路径禁写
- 取消 mock `/task` 和 `/explore`；图路径和 loop 路径都接入；子 Agent 内部继续固定走图路径
- Verification 用 `MICROCODE_ENABLE_VERIFICATION_AGENT` 打开，默认关闭

还有一处会改变工具列表和验收。规格 06 已确认：至少有一个 MCP 工具时才注册 `ToolSearch`；没有任何 MCP 工具时，不注册 `ToolSearch`。第 1 轮第 1 题又要求 `Agent` 默认延迟加载，并且先调用 `ToolSearch`。如果继续沿用规格 06 的注册条件，没有 MCP 的会话里模型看不到 `ToolSearch`，也就发现不了 `Agent`。第 1 轮第 8 题取消了 mock `/task` 和 `/explore` 后，测试也会改走 `Agent`。

## 1. 没有 MCP 时，怎样发现延迟加载的 `Agent`

`Agent` 要对所有会话可用，不能依赖用户先配好 MCP。`ToolSearch` 现在只搜索已取回的 MCP 工具，说明文字也只写 MCP。

- [x] (A) 始终注册 `ToolSearch`。它同时搜索延迟加载的 MCP 工具和 `Agent`。没有 MCP 时也可以搜索并发现 `Agent`。系统提示词列出尚未发现的延迟工具名，包括 `Agent`
- [ ] (B) 没有 MCP 时，`Agent` 直接进入初始工具列表，并给出完整 schema。有 MCP 时，`Agent` 仍延迟加载，靠现有 `ToolSearch` 发现
- [ ] (C) 继续只在有 MCP 工具时注册 `ToolSearch`。没有 MCP 时不提供子 Agent
- [ ] (D) 其他（请说明）

**推荐答案：** [(A)]

**推荐理由：**

- `(A)` 保住第 1 轮选的延迟加载，也让没有 MCP 的会话仍能开子 Agent。规格 06 里“没有 MCP 就不注册 `ToolSearch`”由本条取代。
- `(B)` 实现省事，但同一工具会随 MCP 配置出现两种暴露方式。
- `(C)` 保住规格 06，但默认安装将无法使用子 Agent。
