# 04-validation-permission-rules.md

## 1) 执行摘要

- **总体结果：** PASS
- **触发的门：** 无
- **可否进入合并前审阅：** Yes。四个演示单元的功能需求本次全部复核通过，任务清单中的证明命令可复跑，当前工作区相对规格 04 开始前的运行时改动都能映射到本规格任务。
- **关键指标：**
  - 功能需求已验证：37/37（100%）
  - 证明材料可用：任务清单中的 16 项证明本次全部复跑通过
  - 变更文件与预期：核心实现文件都能映射到任务或功能需求；规划期 Relevant Files 中未改动的回归文件保持原样

本次验证在提交 `c4448f8` 之后，于仓库根目录独立复跑了任务清单中的证明命令、CLI `/permissions`、网页审批面板和全量 `pytest`。正则黑名单、四层 YAML 规则、三种模式和三种放行、以及 MCP 同一套审批都与规格一致。`MICROCODE_AGENT_ENGINE=loop` 的循环体没有改写。网页继续不自动连接 MCP。

## 2) 覆盖矩阵

### 功能需求

| 需求编号/名称 | 状态 | 证据 |
| --- | --- | --- |
| FR-1 `run_command` 执行前用正则检查，命中后直接失败且不询问 | Verified | `pytest tests/test_command_guard.py`：8 passed；`test_run_command_blocks_before_ask` 断言审批回调未被调用 |
| FR-2 黑名单覆盖空命令、多行、管道和重定向、`rm -rf`、Windows 递归删除、`chmod 777`、`git reset --hard`、`git clean`、`git push --force`、PowerShell 编码执行，以及 `format`、`mkfs`、`fdisk`、`diskpart`、`dd`、`shutdown`、`reboot` | Verified | `test_refuse_remaining_hard_blocks`、`test_refuse_destructive_git_and_rm`、`test_refuse_pipe_and_ampersand`；本次独立调用 `refuse_command` 确认重定向、`mkfs`、`dd`、`reboot`、`diskpart`、`fdisk` 均被拒绝 |
| FR-3 普通 `git push` 不被黑名单拒绝 | Verified | `test_ordinary_git_push_is_not_blacklisted`；独立检查 `refuse_command("git push")` 返回 `None` |
| FR-4 `/mode yes`、本地 allow 和记住的放行都不能打开黑名单命令 | Verified | `pytest tests/test_command_guard.py -k blacklist_survives_allow`：1 passed |
| FR-5 黑名单只作用在 `run_command`；`git` 工具仍只有五个动作 | Verified | `microcode/tools/git.py` 的 `ACTIONS` 仍为 `status`、`diff`、`log`、`add`、`commit`；`tests/test_git.py` 拒绝 `push`；任务 1.6 套件 50 passed |
| FR-6 内置文件工具先 `resolve()` 再判断是否仍在工作区内 | Verified | `microcode/workspace/paths.py` 仍先 `resolve()`；`pytest tests/test_tools.py -k "env or escape"`：4 passed |
| FR-7 路径沙箱只约束内置工具，不额外关进命令进程或 MCP 进程 | Verified | `run_command` 仍只解析工作目录；MCP 包装在审批后直接 `call_tool`；未新增进程路径沙箱 |
| FR-8 写入 `.env` 的现有拒绝保持不变 | Verified | `pytest tests/test_tools.py -k "env or escape"`：4 passed |
| FR-9 规则写法为 `工具名(模式)`，使用现有工具名，不接受 `Bash` | Verified | `test_bash_alias_is_rejected`；`parse_rule` 拒绝 `Bash(...)` |
| FR-10 每条规则的结果只有 allow 或 deny | Verified | `parse_rule` 只产生这两种 effect；未写前缀为 allow，`deny:` 为 deny |
| FR-11 无通配符时精确匹配；`*` 匹配任意长度含空格和 `/`；`?` 匹配一个字符 | Verified | `test_glob_star_matches_slash_and_question_mark` |
| FR-12 四层位置和优先级：本地、会话、项目、用户 | Verified | `PermissionStore.layers()` 按该顺序加载；用户目录使用 `MICROCODE_HOME` 或 `~/.microcode` |
| FR-13 某一层给出结论后不再看更低层 | Verified | `pytest tests/test_permission_rules.py -k precedence`：2 passed |
| FR-14 同一层匹配的 deny 盖过 allow | Verified | `pytest tests/test_permission_rules.py -k same_layer_deny`：1 passed |
| FR-15 YAML 使用 `rules:` 列表结构 | Verified | `dump_rules` / `load_yaml_rules`；CLI `/permissions` 读到该结构 |
| FR-16 未写 `deny:` 为 allow，写了 `deny:` 为 deny | Verified | `test_unquoted_deny_yaml_mapping_is_accepted`；CLI 项目层打印 `deny: write_file(.env)` |
| FR-17 缺失文件表示该层无规则；无效 YAML 失败关闭并指出哪一层 | Verified | `pytest tests/test_permission_rules.py -k invalid_yaml`：2 passed |
| FR-18 读取 YAML 只使用安全加载 | Verified | `microcode/session/permissions.py` 只调用 `yaml.safe_load`；仓库中无 `yaml.load(` |
| FR-19 项目级 YAML 可被 git 跟踪；本地 YAML 和会话文件继续忽略 | Verified | `git check-ignore .microcode/permissions.yaml` 退出码 1；本地 YAML 和会话文件退出码 0 |
| FR-20 旧 `permissions.json` 迁入本地 YAML 后不再作为现行规则来源 | Verified | `pytest tests/test_permission_rules.py -k migrate_json`：1 passed |
| FR-21 `/permissions` 能查看四层；`remove` / `clear` 只改会话级和本地级 | Verified | CLI 列出四层路径；`/permissions clear` 后项目 YAML 仍保留 `deny: write_file(.env)`，本地 YAML 变为 `rules: []` |
| FR-22 继续使用 `ask`、`yes`、`read`，`/mode` 入口不变 | Verified | `test_parse_mode_command`、`test_repl_mode_command_persists` |
| FR-23 `read` 拦截写和命令，即使本地 YAML 有 allow | Verified | `test_read_mode_blocks_even_with_local_allow`；本次独立执行 `run_command` 在 `read` 下失败且未询问 |
| FR-24 `yes` 跳过询问，但不能打开黑名单或已命中的 deny | Verified | `test_yes_mode_skips_prompt_unless_deny`；`blacklist_survives_allow`；本次独立执行命令在 `yes` 下未询问且成功 |
| FR-25 `ask` 下 allow 不再询问，deny 直接拒绝，四层都无结论时才询问 | Verified | 优先级和同层 deny 测试中 `asked == []`；`mcp_reject` 在无规则时进入审批 |
| FR-26 询问提供本次、本会话、始终允许和拒绝；写文件仍可在批准前修改 | Verified | CLI 提示 `[y/N/s/a]` 和 `[y/N/s/a/e]`；TUI 含 `[s] session`；网页可见 Yes / Session / Always / Edit / No / Cancel |
| FR-27 本次放行不写文件 | Verified | `test_yes_once_does_not_remember` |
| FR-28 本会话放行写入当前会话文件，且只在同一会话生效 | Verified | `test_session_allow_stays_in_same_session` |
| FR-29 始终允许写入本地 YAML，不写项目级或用户级 | Verified | `test_always_allow_writes_local_yaml` |
| FR-30 CLI / TUI / 网页都能表达三种放行，网页三栏布局不变 | Verified | 任务 3.8 套件本次 63 passed；网页截图显示三栏和 Session 按钮 |
| FR-31 权限拒绝、黑名单、deny 和只读拦截都作为该次工具失败返回，本轮继续 | Verified | `test_user_reject_continues_turn`；`mcp_deny` 与 `mcp_reject` 都在失败后继续到后续模型回复 |
| FR-32 CLI 连接 MCP 后，调用先走同一套规则、模式和审批 | Verified | `microcode/workspace/mcp.py` 在 `call_tool` 前调用 `approve()`；`microcode/app/main.py` 仍在 CLI 启动后 `connect_mcp` |
| FR-33 MCP 规则使用 `mcp__<server>__<tool>`，匹配参数的稳定单行文本，`*` 可匹配任意参数 | Verified | `test_mcp_argument_text_is_stable_and_star_matches`；`mcp_deny` 使用 `mcp__fake__echo(*)` |
| FR-34 deny、`read` 和用户拒绝阻止 MCP 调用；allow、`yes` 和用户放行后才发出调用 | Verified | `mcp_deny`、`mcp_reject`；本次独立检查 `read` 下替身未写出 `mcp-called.txt`，`yes` 下返回 `echo:yes-ok` 且未询问 |
| FR-35 网页继续不自动连接 MCP | Verified | `microcode/server/app.py` 与 `turns.py` 不含 `connect_mcp`；`_mcp_status` 只列出配置 |
| FR-36 MCP 被拒绝时本轮继续，晚到结果不得改写已结束的拒绝结果 | Verified | `mcp_deny` / `mcp_reject` 在拒绝前不调用替身，因此没有晚到 MCP 结果；现有 `test_mcp_cancel_ends_turn_and_drops_late_result` 含在全量 579 passed 中 |
| FR-37 取消或拒绝说明不含密钥、令牌或完整敏感请求内容 | Verified | `mcp_reject` 断言消息不含占位密钥 `sk-placeholder-secret`；审批摘要为 `Call MCP tool mcp__fake__echo?` |

### 仓库规范

| 规范领域 | 状态 | 证据与说明 |
| --- | --- | --- |
| 编码规范 | Verified | 继续使用 `microcode/` 包结构、`ToolContext.approve()`、现有工具名；`run_command` 仍不经过 shell |
| 测试模式 | Verified | 新测试位于 `tests/test_permission_rules.py`；用仓库 `.venv` 运行 pytest；用户级目录用 `MICROCODE_HOME` 隔离；MCP 使用本地替身 |
| 质量门 | Verified | 全量 `pytest`：579 passed；`web/` 下 `npm run build` 成功。`npm run lint` 仍有一条既有的 `set-state-in-effect` 警告，与本次 Session 按钮无关 |
| 文档 | Verified | 规格、任务、审计、四份证明和本验证报告都在 `docs/specs/04-spec-permission-rules/` |
| 依赖 | Verified | `pyproject.toml` 只新增 PyYAML；`web/package.json` 无 diff |

### 证明材料

| 单元/任务 | 证明材料 | 状态 | 复核结果 |
| --- | --- | --- | --- |
| 1.0 | `pytest tests/test_command_guard.py` | Verified | 8 passed |
| 1.0 | `pytest tests/test_command_guard.py -k blacklist_survives_allow` | Verified | 1 passed, 7 deselected |
| 1.0 | `pytest tests/test_tools.py -k "env or escape"` | Verified | 4 passed, 23 deselected |
| 2.0 | `pytest tests/test_permission_rules.py -k precedence` | Verified | 2 passed, 14 deselected。后续任务追加用例后，deselected 从证明中的 7 变为 14 |
| 2.0 | `pytest tests/test_permission_rules.py -k same_layer_deny` | Verified | 1 passed, 15 deselected |
| 2.0 | `pytest tests/test_permission_rules.py -k invalid_yaml` | Verified | 2 passed, 14 deselected |
| 2.0 | `pytest tests/test_permission_rules.py -k migrate_json` | Verified | 1 passed, 15 deselected |
| 2.0 | CLI `/permissions` 列出四层 | Verified | 临时目录中输出包含 local / session / project / user 四层路径 |
| 3.0 | `pytest tests/test_permission_rules.py -k "read_mode or yes_mode"` | Verified | 2 passed, 14 deselected |
| 3.0 | `pytest tests/test_permission_rules.py -k "session_allow or always_allow"` | Verified | 2 passed, 14 deselected |
| 3.0 | `pytest tests/test_permissions.py -k "reject or read_mode"` | Verified | 3 passed, 14 deselected |
| 3.0 | 网页审批面板和三栏布局 | Verified | mock 服务上可见 Yes / Session / Always / Edit / No / Cancel，以及 `tree-pane`、`editor-pane`、`chat-pane`。点 No 后 `notes.md` 未创建 |
| 4.0 | `pytest tests/test_permission_rules.py -k mcp_deny` | Verified | 1 passed, 15 deselected |
| 4.0 | `pytest tests/test_permission_rules.py -k mcp_reject` | Verified | 1 passed, 15 deselected |
| 4.0 | `pytest tests/test_mcp.py` | Verified | 5 passed |
| 4.0 | 权限与 MCP 套件，以及 gitignore 检查 | Verified | 46 passed；项目级 YAML 不被忽略，本地级 YAML 仍被忽略 |

## 3) 验证问题

| 严重程度 | 问题 | 影响 | 建议 |
| --- | --- | --- | --- |
| MEDIUM | 规格 04 的实现和文档目前都还在工作区，没有对应的实现提交。HEAD 仍是 `c4448f8`。 | 提交历史暂时对不上四个父任务。 | 需要入库时再按任务提交；本次功能复核不受影响。 |
| MEDIUM | 任务 2.9 规定套件在 2.0 证明中是 35 个测试，本次复跑是 43 个；任务 3.8 规定套件从 60 个变为 63 个。原因是后续任务给 `tests/test_permission_rules.py` 追加了用例。这些命令本次仍然通过。 | 旧证明数字和当前套件对不上。 | 如需材料与当前套件完全一致，可在旧证明里补一句后续任务追加了用例。 |
| LOW | 规划期 Relevant Files 没有列出后来改动的 `microcode/app/shortcuts.py`、`microcode/tools/batch_ops.py`、`microcode/tools/edit_file.py`、`microcode/tools/patch_file.py`、`tests/test_status.py`、`tests/fake_mcp_server.py`。这些文件分别对应快捷命令绑定会话规则、写工具传入工具名、测试隔离用户目录，以及 MCP 替身记录是否收到调用。 | 文件清单和实际改动不完全重合，但不妨碍需求复核。 | 合并前如需清单一致，可把这些文件补进任务说明。 |
| LOW | 任务说明写 `microcode/workspace/edit.py` 保持不变，实际为了把 `write_file` / `edit_file` / `patch_file` 传给规则匹配，给 `apply_file_change()` 增加了 `tool` 参数。`.env` 拒绝仍然有效。 | 规划说明和实现不完全一致。 | 如需说明一致，可把这处改动记为规则匹配所需。 |
| LOW | 任务 3.7 写 `tests/test_web_decisions.py` 覆盖 Session 决定，该文件本次没有新增 Session 用例。网页 Session 按钮和 `turns.py` 的映射由界面复核和现有审批回归覆盖。 | Session 的网页后端缺少单独测试名。 | 若要材料更齐，可补一条网页 Session 决定用例。 |
| LOW | 任务 3.0 证明当时无法截图。本次验证重新打开 mock 网页，截到了审批面板和三栏布局。 | 旧证明的网页证据弱于本次复核。 | 审阅网页行为时以本次截图为准。 |
| LOW | `npm run lint` 仍报告 `web/src/App.jsx` 第 131 行既有的 `set-state-in-effect` 警告。 | 不影响本次审批面板验收。 | 可另开任务处理该警告。 |
| LOW | 工作区仍有未跟踪的 `.cursor/` 和 `evaluation/reports/`。它们不是本规格实现文件。 | 不影响本次功能复核。 | 不要把这些本地产物提交进规格 04。 |

以上问题都不是 CRITICAL 或 HIGH，因此不触发 GATE A。未列入 Relevant Files 的核心改动都能映射到本规格任务，不构成 GATE D1。

## 4) 证据附录

### 分析过的 git 状态

当前分支：`cursor/langgraph-web-ui`  
HEAD：`c4448f8`  
对照基线：`c4448f8`（规格 03 实现提交）  
工作区：规格 04 的实现、证明和本验证报告尚未提交。本地仍有未跟踪的 `.cursor/` 和 `evaluation/reports/`。

规格 04 没有新的实现提交。本次按工作区相对 `c4448f8` 的改动做映射。

### 相对 `c4448f8` 的工作区 diff

核心实现：

```text
.gitignore
microcode/app/main.py
microcode/app/repl.py
microcode/app/shortcuts.py
microcode/server/turns.py
microcode/session/permissions.py
microcode/session/store.py
microcode/tools/batch_ops.py
microcode/tools/edit_file.py
microcode/tools/git.py
microcode/tools/patch_file.py
microcode/tools/registry.py
microcode/tools/run_command.py
microcode/tools/test_runner.py
microcode/tools/web_fetch.py
microcode/tools/web_search.py
microcode/tui/app.py
microcode/tui/chrome.py
microcode/tui/keys.py
microcode/workspace/edit.py
microcode/workspace/guard.py
microcode/workspace/mcp.py
pyproject.toml
web/src/App.jsx
```

本规格测试与支持文件：

```text
tests/fake_mcp_server.py
tests/test_command_guard.py
tests/test_permission_rules.py
tests/test_permissions.py
tests/test_status.py
tests/test_tui.py
docs/specs/04-spec-permission-rules/**
```

Relevant Files 中保持未改动、且本次回归仍通过的文件：

```text
microcode/workspace/paths.py
microcode/memory/store.py
microcode/server/app.py
tests/test_tools.py
tests/test_git.py
tests/test_mcp.py
tests/test_web_decisions.py
tests/test_repl.py
```

`microcode/agent/loop.py` 相对 `c4448f8` 无 diff。

### 独立复跑的证明命令

```text
pytest tests/test_command_guard.py -q
8 passed in 0.84s

pytest tests/test_command_guard.py -k blacklist_survives_allow -q
1 passed, 7 deselected in 1.01s

pytest tests/test_tools.py -k "env or escape" -q
4 passed, 23 deselected in 0.84s

pytest tests/test_command_guard.py tests/test_tools.py tests/test_git.py -q
50 passed in 6.74s

pytest tests/test_permission_rules.py -k precedence -q
2 passed, 14 deselected in 0.91s

pytest tests/test_permission_rules.py -k same_layer_deny -q
1 passed, 15 deselected in 0.88s

pytest tests/test_permission_rules.py -k invalid_yaml -q
2 passed, 14 deselected in 1.01s

pytest tests/test_permission_rules.py -k migrate_json -q
1 passed, 15 deselected in 0.96s

pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_repl.py -q
43 passed in 3.13s

pytest tests/test_permission_rules.py -k "read_mode or yes_mode" -q
2 passed, 14 deselected in 0.83s

pytest tests/test_permission_rules.py -k "session_allow or always_allow" -q
2 passed, 14 deselected in 0.87s

pytest tests/test_permissions.py -k "reject or read_mode" -q
3 passed, 14 deselected in 1.01s

pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_tui.py tests/test_web_decisions.py -q
63 passed in 4.83s

pytest tests/test_permission_rules.py -k mcp_deny -q
1 passed, 15 deselected in 1.10s

pytest tests/test_permission_rules.py -k mcp_reject -q
1 passed, 15 deselected in 1.01s

pytest tests/test_mcp.py -q
5 passed in 1.01s

pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_command_guard.py tests/test_mcp.py -q
46 passed in 2.01s

pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_command_guard.py tests/test_mcp.py tests/test_tools.py tests/test_git.py -q
88 passed in 7.81s

pytest -q
579 passed in 102.89s (0:01:42)
```

CLI：

```text
$env:MICROCODE_HOME = "<temp>\user-home"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/permissions"
local: <temp>\.microcode\permissions.local.yaml
  run_command(git *)
session: <temp>\.microcode\sessions\20261223-125215.json
  无规则
project (hand-edited): <temp>\.microcode\permissions.yaml
  deny: write_file(.env)
user (hand-edited): <temp>\user-home\permissions.yaml
  run_command(pytest *)

.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/permissions clear"
Cleared session and local permission rules.
项目 YAML 仍为 deny: write_file(.env)
本地 YAML 变为 rules: []
```

网页：

```text
npm run build
✓ built in 144ms

服务：.\.venv\Scripts\python.exe -u -m microcode.server.main --cwd <temp> --mock
打开 http://127.0.0.1:8765
新建会话 20261223-125420
发送 /write notes.md::validate-session
审批面板出现 Yes / Session / Always / Edit / No / Cancel
三栏 FILES、编辑区、对话区仍在
点 No 后 notes.md 不存在
```

截图路径：`docs/specs/04-spec-permission-rules/04-proofs/spec04-web-approval-panel.png`

![网页审批面板显示 Yes、Session、Always、Edit、No、Cancel，并保持三栏布局](04-proofs/spec04-web-approval-panel.png)

### 文件检查

- 任务清单 Relevant Files 均存在。
- `microcode/agent/loop.py` 相对 `c4448f8` 未改。
- `microcode/app/main.py` 仍在 CLI 启动后调用 `connect_mcp`。
- `microcode/server/app.py` 与 `microcode/server/turns.py` 不含 `connect_mcp`。
- `microcode/session/permissions.py` 只使用 `yaml.safe_load`。
- 证明文件中未发现 API key、token、password。
- `git diff c4448f8 -- web/package.json` 无输出。

**验证完成时间：** 2026-12-23 8:55 PM UTC+8  
**验证执行者：** Grok 4.7
