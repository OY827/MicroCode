# Task 01 Proofs - 事件流补齐 `usage` 与工具耗时

## Task Summary

本任务为默认 LangGraph 引擎补齐 `usage` 事件与 `tool_result.duration_ms`，在不改变现有事件类型、字段和回调签名的前提下，让 CLI、TUI 和网页能够实时获得 token 用量与工具耗时观测数据。网页端将 `usage` 透传为同名 SSE 事件，其它消费端安全忽略未识别字段与事件类型。

## What This Task Proves

- 每次成功模型调用后恰好发出一次 `usage` 事件，单次 token 与累计字段正确，`estimated` 与 `UsageLedger` 记账规则一致。
- 未传入 `UsageLedger` 时按回合累计；无 API `usage` 时使用估算值；上下文溢出重试只在最终成功调用后发出一次 `usage` 事件。
- 串行、并行只读、`plan_only` 拦截、未知工具和工具异常五条路径的 `tool_result` 事件均携带非负整数 `duration_ms`。
- CLI `_print_event` 与 TUI `on_event` 安全忽略 `usage` 事件；网页 `_emit_agent_event` 透传 `usage` SSE。

## Evidence Summary

- 任务证明测试全部通过（34 passed）。
- 脚本模型 Demo 产生 2 次 `usage` 事件（累计 `calls` 1→2、token 120/18 → 280/27）以及带真实耗时 `duration_ms: 36` 的 `tool_result`。

## Artifact: 任务证明与回归测试

**What it proves:** 新增事件字段、估算/记账逻辑、五条工具路径耗时以及三端消费兼容均由自动化测试验证。  
**Why it matters:** 证明事件流增强向后兼容，并未破坏现有回合、异步图或网页 SSE 行为。

**Command:**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_events.py tests/test_agent_loop.py tests/test_async_graph.py tests/test_web_turns.py -q --tb=short
```

**Result summary:** 34 个测试全部通过，涵盖新增 `usage`/`duration_ms` 断言与既有事件字段回归。

```text
..................................                                       [100%]
34 passed in 13.89s
```

## Artifact: 脚本模型事件流 Demo

**What it proves:** 在临时目录中执行一次“工具调用 + 最终回复”的回合，`on_event` 收到累计递增的 `usage` 事件和带耗时的 `tool_result`。  
**Why it matters:** 直观展示事件流字段与数值符合规格，且最终回复与会话消息保持原样。

**Result summary:** 两次 `usage` 累计 token 从 120/18 增至 280/27，`calls` 从 1 增至 2，`estimated` 为 `false`；`echo` 工具被调用一次，`duration_ms` 为 36。

```json
{
  "usage_events": [
    {
      "type": "usage",
      "model": "Scripted",
      "input_tokens": 120,
      "output_tokens": 18,
      "total_input_tokens": 120,
      "total_output_tokens": 18,
      "calls": 1,
      "estimated": false
    },
    {
      "type": "usage",
      "model": "Scripted",
      "input_tokens": 160,
      "output_tokens": 9,
      "total_input_tokens": 280,
      "total_output_tokens": 27,
      "calls": 2,
      "estimated": false
    }
  ],
  "tool_results": [
    {
      "type": "tool_result",
      "name": "echo",
      "output": "echo:hi",
      "is_error": false,
      "duration_ms": 36
    }
  ],
  "final_message": {
    "role": "assistant",
    "content": "done"
  }
}
```

## Reviewer Conclusion

任务 1.0 已满足规格第 1 单元：事件类型和字段向后兼容地扩展，`usage` 与工具耗时在默认图引擎所有路径可用，三端消费行为保持安全。
