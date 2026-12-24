# 06-audit-mcp-alignment.md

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
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；MCP 目前写的是 stdio；网页是另加界面 | 与规格 06 冲突：README 只写 MCP（stdio）。任务清单已记录以规格 06 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | 测试目录为 `tests/`；开发依赖为 pytest；默认依赖尚无 `mcp` | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏布局 | none |

核对说明：规格 Unit 1 至 Unit 3 的功能需求都已落到 1.1 至 1.6、2.1 至 2.6、3.1 至 3.6 的计划测试、CLI 证明或结构检查。其中 HTTP 同站重定向、`enabled: false`、缺失配置、stderr 丢弃、白名单不自动放行 MCP、始终允许写新名字、已发现集合不落盘，分别落在 1.5、2.6 和 3.6。规格中的三条开放问题已在任务清单假设里收口：`ToolSearch` 默认最多 5 条，失败信息用英文且不含参数和密钥，已发现集合只在进程内保持。
