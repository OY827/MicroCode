# 12-audit-worktree-system.md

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
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；子 Agent 通过 `Agent` 启动 | 尚未写 Worktree。任务 4.6 更新 README，实现以规格 12 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | 测试目录为 `tests/`；开发依赖为 pytest；已依赖 PyYAML；不新增依赖 | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏；`/undo` 只恢复文件 | 任务 4.6 补上隔离副本和 `/undo` 边界 |
| `.gitignore` | yes | `.microcode/*` 已忽略 | `.microcode/worktrees/` 已被忽略 |

核对说明：规格 Unit 1 至 Unit 4 的功能需求都已落到任务清单中的「需求到测试对照」，以及 1.1 至 1.6、2.1 至 2.7、3.1 至 3.8、4.1 至 4.7 的计划测试、CLI 证明或文档检查。管理器、slug、创建恢复和变更检测落在 1.1 至 1.6；创建后设置与控制面分离落在 2.1 至 2.7；`Agent` 集成、通知、自动提交和自动清理落在 3.1 至 3.8；过期清理、文档和三端接入落在 4.1 至 4.7。规格开放问题已在任务清单假设里收口：失败措辞由实现选择但信息必须完整；`[WORKTREE CONTEXT]` 使用固定标签名并包含五项信息；清理或保留说明使用规格固定措辞。回归风险已覆盖：`tests/test_agents.py` 中拒绝 worktree 的断言改为真正隔离；未要求隔离的规格 11 测试继续通过；plan-only、Skill `fork`、Hook `agent`、`/undo`、图路径和 loop 路径都有计划证明。非目标没有进入任务：不做团队路径、主会话进入 Worktree、手动 `/worktree create`、内置 merge、网页文件树切换、`.mewcode/`、按 Agent 文件缓存、Skill / Hook 自动隔离，不改内置类型默认 isolation，也不把 `git worktree` 加进现有 `git` 工具。
