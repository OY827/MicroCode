# 14-audit-team-system.md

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
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；子 Agent 通过 `Agent` 启动；Worktree 隔离副本 | 尚未写 Team。任务 4.8 更新 README，实现以规格 14 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | 测试目录为 `tests/`；开发依赖为 pytest；已依赖 PyYAML；不新增依赖 | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏；`/undo` 只恢复文件；Worktree 子 Agent 改隔离副本 | 任务 4.8 补上团队队员 Worktree 边界 |
| `.gitignore` | yes | `.microcode/*` 已忽略 | `.microcode/teams/` 已被忽略 |

核对说明：规格 Unit 1 至 Unit 4 的功能需求都已落到任务清单中的「需求到测试对照」，以及 1.1 至 1.8、2.1 至 2.8、3.1 至 3.9、4.1 至 4.9 的计划测试、CLI 证明或文档检查。团队模块和生命周期落在 1.1 至 1.8；共享任务、邮箱和 `SendMessage` 落在 2.1 至 2.8；In-process 队员、Worktree、空闲续写和计划审批落在 3.1 至 3.9；Coordinator Mode、plan-only、`--once` 和三端接入落在 4.1 至 4.9。规格开放问题已在任务清单假设里收口：失败措辞由实现选择但信息必须完整；Lead 邮箱文件名使用 `lead`；`--once` 沿用现有后台轮询；旧团队目录第一期不自动清理。回归风险已覆盖：拒绝 `team_name` 的旧断言改为新分发；不带 `name` 的普通 `Agent`、无团队时的 `Task*`、plan-only、`read`、Skill `fork`、Hook `agent`、图路径和 loop 路径都有计划证明。非目标没有进入任务：不做 tmux / iTerm2、Pane 唤醒、独立 CLI 队员进程、`.mewcode/`、网页文件树切换、内置 merge、Skill / Hook 自动建团队、普通 SubAgent 网状通信、队员再开 `Agent`、`/coordinator`、启动时自动恢复上次团队，也不回写历史规格。
