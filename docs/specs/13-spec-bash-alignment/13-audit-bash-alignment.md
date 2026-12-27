# 13-audit-bash-alignment.md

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
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；写文件和跑命令要审批 | 尚未写 `Bash`。任务 3.8 更新 README，实现以规格 13 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | 测试目录为 `tests/`；开发依赖为 pytest；已依赖 PyYAML；不新增依赖 | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏；`/undo` 只恢复文件 | 任务 3.8 补上 `Bash` |
| `.gitignore` | yes | `.microcode/*` 已忽略 | none |

核对说明：规格 Unit 1 至 Unit 3 的功能需求都已落到任务清单中的「需求到测试对照」，以及 1.1 至 1.7、2.1 至 2.8、3.1 至 3.9 的计划测试、CLI 证明或文档检查。工具名、shell 执行和保留的运行行为落在 1.1 至 1.7；黑名单、白名单和权限规则落在 2.1 至 2.8；子 Agent、Hook、重放、提示词和三端接入落在 3.1 至 3.9。规格开放问题已在任务清单假设里收口：失败措辞由实现选择但信息必须完整；旧定义项和 Hook 条件的提示至少写进 README 或 Hook 说明；控制符判定继续沿用规格 05 的字符标记。回归风险已覆盖：现有拒绝管道的测试改为新行为；旧权限规则和旧调用重放单独证明；Explore、plan-only、`read`、Worktree cwd、图路径和 loop 路径都有计划证明。非目标没有进入任务：不改超时到 120 / 600，不取消流式输出，不把 `run_command` 暴露给模型，不改 `/cmd` 名称，不优先 Git Bash，不扩大白名单，不自动映射自定义定义和 Hook 条件里的旧名字，不做 OS 沙箱，不取消 `git` 和 `test_runner`，不回写历史规格，不重开权限模式或 Hook `command` 执行器。
