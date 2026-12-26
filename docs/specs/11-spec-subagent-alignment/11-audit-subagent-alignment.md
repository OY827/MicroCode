# 11-audit-subagent-alignment.md

## Executive Summary

- Overall Status: PASS
- Required Gate Failures: 0
- Flagged Risks: 0

## Gateboard

| Gate | Status | Why it failed (<=10 words) | Exact fix target |
| --- | --- | --- | --- |
| Requirement-to-test traceability | PASS |  |  |
| Proof artifact verifiability | PASS |  |  |
| Repository standards consistency | PASS |  |  |
| Open question resolution | PASS |  |  |
| Regression-risk blind spots | PASS |  |  |
| Non-goal leakage | PASS |  |  |

## Standards Evidence Table (Required)

| Source File | Read | Standards Extracted | Conflicts |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；子 Agent 目前写成 `explore` / `plan` / `general` | 与规格 11 冲突。任务 4.8 更新 README，实现以规格 11 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | 测试目录为 `tests/`；开发依赖为 pytest；已依赖 PyYAML；当前没有 package data | 内置 Markdown 需要 package data。任务 1.1 补上 |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏布局；子代理行带 `via` | 任务 4.8 补上不能再开 `Agent`，以及 plan-only 只放行只读预定义类型 |

核对说明：规格 Unit 1 至 Unit 4 的功能需求都已落到任务清单中的「需求到测试对照」，以及 1.1 至 1.8、2.1 至 2.8、3.1 至 3.8、4.1 至 4.9 的计划测试、CLI 证明或文档检查。模块、加载和 `Agent` 入口落在 1.1 至 1.8；定义式、过滤、模型和权限落在 2.1 至 2.8；Fork、Skill `fork` 和嵌套限制落在 3.1 至 3.8；后台任务、内置类型、plan-only 和三端落在 4.1 至 4.9。规格开放问题已在任务清单假设里收口：切后台固定为 TUI `Ctrl+B`、CLI `/bg`、网页独立按钮；`/bg` 只结束本轮等待并移交当前前台子 Agent，Task 管理仍走 `Task*` 工具；跳过和拒绝措辞由实现选择但信息必须完整；通知和 boilerplate 使用规格标签名，通知必须带结果、耗时和 token。回归风险已覆盖：`tests/test_mcp_alignment.py` 中“没有 MCP 就不注册 `ToolSearch`”改为始终注册；`tests/test_tool_timeout.py` 中子 Agent 120 秒失败改为转后台；`tests/test_task.py`、`tests/test_explore.py`、`tests/test_tool_contract.py`、`tests/test_turn_tape.py`、`tests/test_hooks.py` 和 mock `/task` `/explore` 改为 `Agent`；MCP 搜索和审批继续回归。非目标没有进入任务：不保留 `task` / `explore`，不做 Worktree 和团队路径，不做插件级 Agent，不让子 Agent 跟随 loop，不新建文件缓存，不把 `/jobs` 改成子 Agent 任务管理，不引入 `.mewcode/`，不改网页三栏布局。
