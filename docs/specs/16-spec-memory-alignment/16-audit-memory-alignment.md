# 16-audit-memory-alignment.md

## Executive Summary

- Overall Status: PASS
- Required Gate Failures: 0
- Flagged Risks: 1（LOW：实现阶段需实测 SQLite 单条提交耗时是否稳定超过 10ms，并按规格记录后决定保持 `FULL` 或降为 `NORMAL`）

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
| `README.md` | yes | Python 3.11+；pytest 回归；`--mock` 可离线；写文件和跑命令要审批；网页三栏卡通工作台已由规格 15 完成 | 尚未描述 `MICROCODE.md`、SQLite 会话和自动笔记，任务 4.11 更新，实现以规格 16 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录 `tests/`；已有依赖含 `PyYAML`、`langgraph-checkpoint-sqlite`；不新增依赖 | none |
| `.gitignore` | yes | `.microcode/*` 已忽略，会话库与记忆目录默认不入库 | none |
| `SPEC.md` | yes | 基线规格：F1–F47、N1–N5、AC1–AC29 | 依赖 `conversation.jsonl` 的条款按已确认选择 3A 在规格 16 中改写为 SQLite 等价条款 |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页/团队/状态词已按规格 15 更新 | 尚未写项目指令、SQLite 会话和自动笔记，任务 4.11 补上 |

核对说明：

- **澄清收口**：5 个关键点均已由用户勾选（1A、2A、3A、4A、5A），没有未决问题。其余适配项（SQLite 字段映射、验收改写、session ID 与目录、TUI 状态互斥、提示模块化、自动笔记、`/init` 与项目指令关系、旧能力退役范围、N1–N5）已在规格 16 的“已确定假设与边界”和任务清单的已记录假设中写实。
- **需求追踪**：Unit 1 的 F1–F8 / F32–F34 / F43 / F45、Unit 2 的 F9–F16 / F44、Unit 3 的 F17–F26 / F46、Unit 4 的 F27–F42 / F47 及 N1–N5 都已落到任务 1.1–1.9、2.1–2.11、3.1–3.12、4.1–4.12 和“需求到测试对照”表；没有悬空需求或没有证明的任务。
- **证明可验证性**：每个父任务都给出 pytest 目标文件和可断言的临时目录、SQLite、mock 模型或源码断言；不依赖联网、真实模型或手工观察（TUI 选择器另有 Demo，但关键状态和渲染仍有测试）。SQLite 性能 N1 明确要求在证明中记录实测值和同步级别选择。
- **回归风险**：规格 15 的界面/审批/团队/MCP/Hook/权限测试需继续通过；新增测试需覆盖旧 `.json` 忽略、旧 `memory.json` 不注入、`/memory add|search` 退役、`/init` 不写 `MICROCODE.md`、压缩边界与事务回滚、恢复截断与 6 小时提醒、三端共用触发路径、并发 `/compact` 安全。任务 2.9、3.10、3.11、4.10、4.12 已覆盖这些风险。
- **非目标泄漏检查**：未把 JSONL、`mewcode` / `.mewcode/` 命名、旧数据迁移、向量/稀疏/图谱/精排、全笔记注入、工具调用型记忆更新、Textual、网页三栏重做或历史规格回写写进任务。规格 16 明确排除这些能力。
- **已知风险（LOW）**：`synchronous=FULL` 下单条消息提交可能超过 SPEC N1 的 10ms；规格与任务已写明“先 FULL，实测稳定超过则记录后降为 NORMAL”，不构成实现阻塞。用户数据目录使用 `MICROCODE_HOME` 适配，测试需隔离临时根目录避免污染真实 `~/.microcode/`。
