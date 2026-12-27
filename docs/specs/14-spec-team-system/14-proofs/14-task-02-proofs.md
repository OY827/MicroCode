# 任务 02 证明 - 共享任务、邮箱和 `SendMessage`

## 任务摘要

本任务在有活动团队时，把 Lead 的 `Task*` 切到该团队的共享任务，并支持 `addBlocks` / `addBlockedBy`。没有活动团队时，这四个工具仍表示规格 11 的后台子 Agent 任务。`SendMessage` 只在建团队后对 Lead 可见。Lead 邮箱在下一轮模型请求前被收成 `<team-notification>`，并与 `<task-notification>` 分开。`*` 广播只写给其他队员，不自动进入 Lead 对话。普通 SubAgent 继续不能调用 `Task*` 和 `SendMessage`。

## 本任务证明了什么

- 没有活动团队时，`TaskCreate` 仍生成后台子 Agent 任务记录。
- `TeamCreate` 之后，`TaskCreate` 写入 `tasks.json`，`TaskUpdate` 加上 `addBlockedBy` 后，`TaskList` 能看到该依赖。
- `TeamDelete` 之后，`Task*` 回到后台子 Agent 任务语义，工具表再次不含 `SendMessage`。
- 纯文本 `SendMessage` 缺少 `summary` 失败；未知收件人失败；非 Lead 不能发 `plan_approval_response`；`shutdown_response` 不能发给非 Lead。
- Lead 邮箱有未读消息时，注入结果出现 `<team-notification>`。队员 A 广播后，队员 B 邮箱能读到，Lead 对话不因这次广播自动出现该内容。
- 普通 SubAgent 调用 `TaskList` 或 `SendMessage` 失败。

## 证据摘要

- `pytest tests/test_teams.py tests/test_agents.py -q`：28 passed。
- 临时目录里直接调用共享任务和通知注入，能看到依赖字段和 `<team-notification>`。
- 本任务不提交。

## 证据：任务 2.0 测试套件

**证明内容：** 共享任务切换、`SendMessage` 可见性和校验、Lead 通知、广播隔离，以及普通 SubAgent 禁令。规格 11 的后台任务测试也一起回归。

**为何重要：** 这是任务 2.0 列出的自动化证明，并确认没有活动团队时旧 `Task*` 语义还在。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_teams.py tests/test_agents.py -q --tb=short
```

**结果摘要：** 28 个测试全部通过。测试使用临时目录和本地脚本，没有调用真实模型。

```text
............................                                             [100%]
28 passed in 8.52s
```

## 证据：临时目录中的共享任务和团队通知

**证明内容：** 不经过 pytest 夹具时，建团队后 `SendMessage` 出现在工具表；共享任务能写入依赖；Lead 邮箱未读消息会被收成 `<team-notification>`。

**为何重要：** 审阅者可以独立看到工具可见性、`tasks.json` 内容和通知文本。

**命令：**

```powershell
.\.venv\Scripts\python.exe -c "<TeamCreate, TaskCreate, TaskUpdate addBlockedBy, TaskList, inject_pending_notifications>"
```

**结果摘要：** 建团队前工具表不含 `SendMessage`，建团队后含有。共享任务 `api` 在更新后带上 `blocked_by: ["dep-1"]`。注入结果含发送者 `alice` 和来信内容。

```text
before False
True
after True
{"id": "68aae323", "title": "api", "status": "pending", "owner": "", "description": "", "blocks": [], "blocked_by": []}
{"id": "68aae323", "title": "api", "status": "pending", "owner": "", "description": "", "blocks": [], "blocked_by": ["dep-1"]}
[{"id": "68aae323", "title": "api", "status": "pending", "owner": "", "description": "", "blocks": [], "blocked_by": ["dep-1"]}]
<team-notification>
from: alice
kind: message
type: text
summary: ready
message: api landed
</team-notification>
```

## Reviewer Conclusion

任务 2.0 已经能在活动团队期间使用共享任务和 `SendMessage`，并在下一轮请求前把 Lead 邮箱收成独立的 `<team-notification>`。队员 spawn、Worktree 和空闲续写留给任务 3.0。
