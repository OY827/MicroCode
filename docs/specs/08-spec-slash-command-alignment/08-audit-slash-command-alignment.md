# 08-audit-slash-command-alignment.md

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
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`/help` 查看斜杠命令；`--mock` 可离线 | none |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | 测试目录为 `tests/`；开发依赖为 pytest；已依赖 PyYAML | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏布局；对得上的斜杠行不经过模型 | 未知 `/xxx` 现在 CLI / TUI 会交给模型。任务 4.7 可改这一句，实现以规格 08 为准 |

核对说明：规格 Unit 1 至 Unit 4 的功能需求都已落到 1.1 至 1.8、2.1 至 2.8、3.1 至 3.8、4.1 至 4.8 的计划测试、CLI 证明或结构检查。注册、解析、别名和补全落在 1.1 至 1.7；现有命令分类、`/help`、`/status`、`/compact` 落在 2.1 至 2.6；`/clear`、会话子命令、`/plan`、`/do`、`/review` 落在 3.1 至 3.6；文件命令、Skill 命令、重名优先级和三端命令表落在 4.1 至 4.6。规格中的三条开放问题已在任务清单假设里收口：提示措辞由实现选择但审查要点必须完整，`/api/commands` 增加 `aliases`，`/skills info` 必须显示名称、说明和路径。非目标没有进入任务：不拆一个命令一个 handler 文件，不加 5000 token 门槛，不改 `/memory` 和 `/permissions` 名称，不做 Skill `fork`，不把快捷方式改成 `PROMPT`，不引入 `.mewcode/`，不改网页三栏布局。
