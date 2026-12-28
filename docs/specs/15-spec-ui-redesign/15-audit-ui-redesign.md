# 15-audit-ui-redesign.md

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
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；默认全屏 TUI；网页是可选本地 UI；写文件和跑命令要审批 | 尚未写新三栏职责和卡通工作台。任务 4.8 更新 README，实现以规格 15 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；不新增依赖 | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint`；现有依赖只有 `react` 和 `react-dom` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏目前写成左文件、中编辑、右对话；`/undo` 只恢复文件；团队队员改各自 Worktree | 任务 4.8 改成新三栏职责，实现以规格 15 为准 |
| `.gitignore` | yes | `.microcode/*` 已忽略 | none |

核对说明：规格 Unit 1 至 Unit 4 的功能需求都已落到任务清单中的「需求到测试对照」，以及 1.1 至 1.9、2.1 至 2.9、3.1 至 3.9、4.1 至 4.9 的计划测试、CLI 证明、文档检查或 Demo。网页三栏、拖动宽度和卡通外观落在 1.1 至 1.9；流式工具卡片、中断和状态词落在 2.1 至 2.9；Diff 先行的审批和按文件审阅落在 3.1 至 3.9；代理谱系、只读结果查看和说明更新落在 4.1 至 4.9。规格开放问题已在任务清单假设里收口：短标题截到 40 字；默认栏宽 280/360px，最小栏宽 200/240/320px，窄屏阈值 900px；卡通配色由实现选择，但必须是浅色底、圆角卡片，代码和 Diff 保持等宽；状态时长区分不足 1 分钟和超过 1 分钟，结束后保留总时长；失败、只读和路径逃逸措辞由实现选择但信息必须完整。回归风险已覆盖：`tests/test_mcp_alignment.py` 的旧三栏 class 断言改到新名字；斜杠补全、plan-only、会话删除、Background、`ask_required`、Session / Always / Edit、`read`、Hook、MCP、路径沙箱、取消不自动 undo、主文件树不切到队员 Worktree、图路径和 loop 路径都有计划证明。当前 `/api/file` 只拦路径逃逸，任务 1.5 要求实现时同时拒绝写入 `.env`。非目标没有进入任务：不做多项目和内置 PR，不把 TUI 改成三栏或卡通，不重做 CLI 布局，不做 hunk 级审阅，不在取消后自动 undo，不让队员只读视图发消息，不让网页保存队员 Worktree，不新做子 Agent 完整对话回放，不新增前端依赖，不重开审批种类、plan-only、`read`、Hook、MCP、团队后端或 Coordinator 开关，也不回写历史规格。
