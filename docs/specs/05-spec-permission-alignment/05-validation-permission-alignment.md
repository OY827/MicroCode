# 05-validation-permission-alignment.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。三个演示单元的功能需求本次全部复核通过。任务清单中的证明命令可复跑。规格 05 新增的核心实现都能映射到白名单、黑名单或禁写。
- **关键指标：**
  - 功能需求已验证：28/28（100%）
  - 证明材料可用：任务清单中的证明命令本次全部复跑通过；`-k` 命中数因后续用例名重叠而多于旧证明
  - 变更文件与预期：规格 05 的核心改动在 `guard.py`、`registry.py`、`edit.py`、`batch_ops.py`；工作区里同时还有规格 04 的未提交改动

本次验证在提交 `c4448f8` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI `/mode read` 与 `/mode ask`、网页白名单命令，以及全量 `pytest`。白名单只作用于 `run_command`。`read` 和 deny 仍然先拦截。敏感路径禁写在路径解析之后生效。OS 级沙箱没有实现。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 白名单只作用于 `run_command` | Verified | `approve()` 仅在 `tool == "run_command"` 时调用 `is_safe_command()`；`test_whitelist_does_not_auto_allow_web_search`、`test_mcp_whitelist_text_still_asks` |
| FR-2 固定 20 条白名单 | Verified | `SAFE_COMMANDS` 与规格名单一致；独立打印长度为 20 |
| FR-3 整句相等或“名单项 + 空格 + 参数”；`git statusfoo` 和 Tab 不命中 | Verified | 独立检查 `git status -sb` 为真、`git statusfoo` 和 Tab 分隔为假 |
| FR-4 `|`、`;`、`&&`、`>`、`$(`、反引号不得按白名单放行 | Verified | 独立脚本确认这四类含元字符的命令都不命中；管道和重定向仍被 `refuse_command()` 拒绝 |
| FR-5 判定顺序：黑名单、无效规则/deny、`read`、allow、白名单、`yes`、询问 | Verified | `run_command` 先 `refuse_command()`；`ToolContext.approve()` 按该顺序返回 |
| FR-6 白名单不能打开黑名单或 deny | Verified | `test_whitelist_does_not_skip_blacklist`、`test_whitelist_deny_blocks_git_status`、`test_blacklist_wiki_patterns_fail_before_ask` |
| FR-7 `yes`、本地 allow 和记住的放行继续按规格 04 生效 | Verified | `test_whitelist_yes_mode_still_allows_non_listed`、`test_whitelist_allow_rule_still_allows_non_listed`、`test_denywrite_permissions_and_remember_still_write_rules` |
| FR-8 `git` 工具的 `status`、`diff`、`log` 保持现有行为 | Verified | `ACTIONS` 仍为 `status`、`diff`、`log`、`add`、`commit`；只读动作不走白名单审批；`tests/test_git.py` 含在 59 passed 中 |
| FR-9 现有硬拦截保持 | Verified | `pytest tests/test_command_guard.py`：8 passed；独立调用确认 `rm -rf`、`mkfs`、`dd`、`chmod -R 777 /`、`git push --force` 仍被拒绝 |
| FR-10 普通 `git push` 不被黑名单拒绝 | Verified | 独立检查 `refuse_command("git push")` 返回 `None` |
| FR-11 文档高危模式仍然失败且不询问 | Verified | fork bomb 被拒绝；`curl`/`wget` 管道和设备重定向被管道/重定向检查拒绝；`test_blacklist_wiki_patterns_fail_before_ask` |
| FR-12 `yes`、白名单、allow 不能打开黑名单 | Verified | 黑名单用例在 `permission_mode="yes"` 且本地 allow 下仍失败，`asked == []` |
| FR-13 内置路径先 `resolve()`，系统临时目录不是可写根 | Verified | `resolve_tool_path()` 仍先 `resolve()` 再比较工作区；`pytest tests/test_tools.py tests/test_batch_ops.py`：41 passed |
| FR-14 写类工具不能改写 `.env`、权限文件、技能目录和 `mcp.json` | Verified | `protected_write_path()`；独立写入 `.microcode/permissions.local.yaml` 失败且内容不变；denywrite 用例覆盖其余路径和批量工具 |
| FR-15 禁写发生在路径解析之后，`../` 绕不过 | Verified | `test_denywrite_dotdot_cannot_bypass` |
| FR-16 读取禁写路径不新增拒绝；列出和搜索仍跳过 `.env` | Verified | `test_denywrite_read_file_still_reads_sensitive_paths`；`list_files`、`file_tree`、`grep_files` 仍跳过 `.env` |
| FR-17 `/permissions`、始终允许、本会话放行仍能写规则 | Verified | `test_denywrite_permissions_and_remember_still_write_rules` |
| FR-18 路径沙箱和禁写只约束内置工具 | Verified | `run_command` 仍用 argv 启动进程，`subprocess.Popen` 不经过 shell；MCP 在审批后直接 `call_tool`；仓库运行时代码没有 OS 沙箱实现 |
| FR-19 模式仍为 `ask`、`yes`、`read` | Verified | `PERMISSION_MODES`；`test_modes_remain_ask_yes_read`；CLI `/mode plan` 返回用法说明 |
| FR-20 规则仍是 `工具名(模式)`，不接受 `Bash(...)`，命令不经 shell | Verified | `test_bash_alias_is_rejected` 含在 59 passed 中；`process.py` 注释写明 Run argv without a shell |
| FR-21 四层规则、同层 deny、无效 YAML 失败关闭、始终允许写完整主体 | Verified | `tests/test_permission_rules.py` 含在 59 passed 中；`test_always_allow_writes_local_yaml` 断言规则为 `write_file(notes.txt)` |
| FR-22 `/permissions` 查看、删除、清空范围保持规格 04 | Verified | `microcode/session/permissions.py` 本次没有改规则语义；规格 04 的 `/permissions` 用例含在 `tests/test_permissions.py` 中 |
| FR-23 plan-only 仍独立拦截非只读工具 | Verified | `tests/test_plan_only.py` 含在 59 passed 中；网页 Plan only 仍是独立开关 |
| FR-24 MCP 共用审批；白名单不自动放行；`read`、deny、用户拒绝阻止调用 | Verified | `test_mcp_whitelist_text_still_asks`、`test_mcp_read_mode_blocks_call`、`test_mcp_deny_blocks_call_and_continues_turn`；`tests/test_mcp.py` 含在 59 passed 中 |
| FR-25 默认图路径、CLI、TUI、网页共用 `approve()` | Verified | `graph.py`、`main.py`、`tui/app.py`、`server/turns.py` 都传入 `on_approve`；网页白名单命令没有审批面板，非白名单命令出现 Yes / Session / Always / Edit / No / Cancel |
| FR-26 `MICROCODE_AGENT_ENGINE=loop` 保持现状 | Verified | `git diff -- microcode/agent/loop.py` 为空；`loop.py` 不含白名单或禁写符号 |
| FR-27 拒绝、黑名单、deny、禁写和 `read` 作为工具失败返回，本轮继续 | Verified | `pytest tests/test_permission_alignment.py -k "continue_turn or modes"`：4 passed |
| FR-28 网页继续不自动连接 MCP | Verified | `microcode/server/app.py` 与 `turns.py` 不含 `connect_mcp`；`_mcp_status()` 写明 not connected in web |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包、`ToolContext.approve()` 和现有工具名。白名单在 `guard.py`，禁写在 `edit.py`，审批顺序在 `registry.py` |
| 测试模式 | Verified | 新测试位于 `tests/test_permission_alignment.py`；用仓库 `.venv` 运行 pytest；用户级目录用 `MICROCODE_HOME` 隔离；MCP 使用本地替身 |
| 质量门 | Verified | 全量 `pytest`：605 passed。规格任务写明本次不改网页前端，不要求 `npm run build` |
| 文档 | Verified | 规格、任务、审计、三份证明和本验证报告都在 `docs/specs/05-spec-permission-alignment/`。`README.md` 和 `docs/design.md` 的冲突已在任务假设中记录，以规格 05 为准 |
| 依赖 | Verified | 规格 05 没有新增依赖。`pyproject.toml` 里的 PyYAML 来自规格 04；`web/package.json` 无 diff |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_permission_alignment.py -k "whitelist"` | Verified | 14 passed, 12 deselected。旧证明是 11 passed；后续 `continue_turn` 和 MCP 用例名也含 `whitelist` |
| 1.0 | 同一文件中 deny 盖过白名单、`read` 拒绝 `pwd` | Verified | `-k "whitelist_deny or whitelist_read"`：3 passed, 23 deselected。旧证明是 2 passed；多出的是 `test_continue_turn_after_whitelist_deny` |
| 1.0 | CLI `/mode ask` 后白名单命令不再询问 | Verified | 临时工作区会话 `20261224-041600` 执行 `git status`，`APPROVAL_PROMPT=no`，`COMMAND_OK=yes` |
| 2.0 | `pytest tests/test_command_guard.py` | Verified | 8 passed |
| 2.0 | `pytest tests/test_permission_alignment.py -k "blacklist or denywrite"` | Verified | 11 passed, 15 deselected。旧证明是 10 passed；多出的是 `test_continue_turn_after_denywrite` |
| 2.0 | `pytest tests/test_tools.py tests/test_batch_ops.py` | Verified | 41 passed |
| 3.0 | 规格 04、MCP、plan-only、git 回归 | Verified | 59 passed |
| 3.0 | `pytest tests/test_permission_alignment.py -k "continue_turn or modes"` | Verified | 4 passed, 22 deselected |
| 3.0 | CLI `/mode read` 失败，`/mode ask` 不再询问 | Verified | `read` 会话 `20261224-041834` 被只读模式拦住；`ask` 会话 `20261224-042006` 成功且无审批提示；`/mode plan` 返回用法说明 |
| 3.0 | `loop.py`、网页 MCP 边界和三栏布局 | Verified | `loop.py` 与 `server/app.py` 相对 HEAD 无 diff；网页仍有 `tree-pane`、`editor-pane`、`chat-pane` |
| 3.0 | 全量 pytest | Verified | 605 passed in 141.45s |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| MEDIUM | 规格 05 的实现、证明和本验证报告都还在工作区，没有对应的实现提交。HEAD 仍是 `c4448f8`。 | 提交历史暂时对不上三个父任务。 | 需要入库时再按任务提交；本次功能复核不受影响。 |
| MEDIUM | 任务 1.0 和 2.0 的 `-k` 证明数字小于本次复跑。原因是任务 3.0 追加了名字里含 `whitelist`、`denywrite` 的用例。这些命令本次仍然通过。 | 旧证明数字和当前套件对不上。 | 审阅时以本次验证报告的计数为准。 |
| LOW | 工作区同时包含规格 04 的未提交源码和文档。它们已经在规格 04 验证中映射过，不是规格 05 新引入的无关功能。 | 两个规格的 diff 叠在同一工作区。 | 入库时分开提交规格 04 和规格 05。 |
| LOW | `README.md` 仍写跑命令默认审批，`docs/design.md` 仍写不把 `git push` 交给代理。任务假设已记录以规格 05 为准。 | 仓库说明和当前行为不完全一致。 | 如需文档一致，可另开说明更新。 |
| LOW | 工作区仍有未跟踪的 `.cursor/` 和 `evaluation/reports/`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 05。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。规格 05 的核心改动都能映射到本规格任务，不构成 GATE D1。覆盖矩阵没有 Unknown。证明文件中没有发现真实密钥、令牌或密码。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`c4448f8`  
对照基线：`c4448f8`  
工作区：规格 04 和规格 05 的实现、证明和本验证报告尚未提交。

规格 05 没有新的实现提交。本次按工作区相对 `c4448f8` 的改动做映射，并把规格 04 已验证的文件和规格 05 新增文件分开记录。

### 规格 05 直接改动的文件

核心实现：

```text
microcode/workspace/guard.py
microcode/tools/registry.py
microcode/workspace/edit.py
microcode/tools/batch_ops.py
```

本规格测试与支持文件：

```text
tests/test_permission_alignment.py
tests/test_web_decisions.py
docs/specs/05-spec-permission-alignment/**
```

`tests/test_web_decisions.py` 只把网页审批用例从白名单命令 `python --version` 改成非白名单命令 `python -c "print('approve-ok')"`。

Relevant Files 中保持规格 05 语义、且本次回归仍通过的文件：

```text
microcode/tools/run_command.py
microcode/workspace/paths.py
microcode/tools/write_file.py
microcode/tools/edit_file.py
microcode/tools/patch_file.py
microcode/tools/git.py
microcode/session/permissions.py
microcode/workspace/mcp.py
microcode/agent/graph.py
microcode/agent/loop.py
microcode/server/app.py
```

`microcode/agent/loop.py`、`microcode/server/app.py`、`web/package.json` 相对 `c4448f8` 无 diff。`web/src/App.jsx` 相对 HEAD 只有规格 04 的 Session 按钮，规格 05 没有再改布局。

### 独立复跑的证明命令

```text
pytest tests/test_permission_alignment.py -q -k "whitelist"
14 passed, 12 deselected in 2.40s

pytest tests/test_permission_alignment.py -q -k "whitelist_deny or whitelist_read"
3 passed, 23 deselected in 3.60s

pytest tests/test_command_guard.py -q
8 passed in 3.17s

pytest tests/test_permission_alignment.py -q -k "blacklist or denywrite"
11 passed, 15 deselected in 1.66s

pytest tests/test_tools.py tests/test_batch_ops.py -q
41 passed in 3.63s

pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_mcp.py tests/test_plan_only.py tests/test_git.py -q
59 passed in 8.67s

pytest tests/test_permission_alignment.py -q -k "continue_turn or modes"
4 passed, 22 deselected in 1.63s

pytest -q
605 passed in 141.45s (0:02:21)
```

独立匹配：

```text
SAFE_COMMANDS 长度 20
git status -sb => True
git statusfoo => False
git status<TAB>-sb => False
PWD => False
python -c "print(1)" => False
echo $(whoami) => False
echo `whoami` => False
git push => None
git push --force => Refusing command: git push --force
fork bomb => Refusing command: fork bomb
write_file .microcode/permissions.local.yaml => ok False, asked [], unchanged True
ask 下 git status => ok True, asked []
```

CLI：

```text
$env:MICROCODE_HOME = "<temp>\user-home"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/mode ask"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --resume 20261224-041600 "/cmd git status"
APPROVAL_PROMPT=no
COMMAND_OK=yes

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/mode read"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --resume 20261224-041834 "/cmd git status"
READ_APPROVAL_PROMPT=no
READ_BLOCKED=yes

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/mode ask"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --resume 20261224-042006 "/cmd git status"
ASK_APPROVAL_PROMPT=no
ASK_COMMAND_OK=yes

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui --resume 20261224-042006 "/mode plan"
Usage: /mode  |  /mode ask  |  /mode yes  |  /mode read
MODE_PLAN_REJECTED=yes
```

网页：

```text
服务：.\.venv\Scripts\python.exe -u -m microcode.server.main --cwd <temp> --mock --port 8766
打开 http://127.0.0.1:8766
会话 20261224-042158 发送 /cmd git status
没有审批按钮，命令返回 exit_code: 0 和 On branch master
会话 20261224-042217 发送 /cmd python -c "print('approve-ok')"
出现 Yes、Session、Always、Edit、No、Cancel
点 No 后结果为 User rejected command
页面仍有 tree-pane、editor-pane、chat-pane
```

截图路径：`docs/specs/05-spec-permission-alignment/05-proofs/spec05-web-whitelist-git-status.png`

![网页执行白名单 git status，没有审批面板，并保持三栏布局](05-proofs/spec05-web-whitelist-git-status.png)

截图路径：`docs/specs/05-spec-permission-alignment/05-proofs/spec05-web-nonwhitelist-approval.png`

![网页对非白名单命令显示 Yes、Session、Always、Edit、No、Cancel](05-proofs/spec05-web-nonwhitelist-approval.png)

### 文件检查

- 三个父任务均为 `[x]`。
- 三份证明文件都存在，并且先写结论再给命令输出。
- `microcode/session/permissions.py` 只使用 `yaml.safe_load`。
- 证明文件中未发现 API key、token 或 password。
- 临时目录和 `MICROCODE_HOME` 都指向系统临时路径。

**验证完成时间：** 2026-12-24 12:23 PM UTC+8  
**验证执行者：** Grok 4.7
