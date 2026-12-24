# 05-spec-permission-alignment.md

## Introduction/Overview

规格 04 已经让 MicroCode 具备正则黑名单、工作区路径限制、四层 YAML 规则、`ask` / `yes` / `read` 和 MCP 共用审批。对照文档里的六层防御链，仍缺安全命令白名单，敏感路径也还只拦住 `.env`。本功能在保留规格 04 已确认行为的前提下，补上这两处，并把文档黑名单中尚未被现有硬拦截覆盖的项并入现有名单。OS 级沙箱本次不做，留到后续规格。

## Goals

- `ask` 模式下，固定名单里的只读 `run_command` 在未命中黑名单和 deny 时直接执行，不再询问。
- `read` 模式继续拒绝本会话的全部写和命令，包括白名单命令。
- 现有黑名单保持有效，并确保文档列出的高危模式都不能执行。
- 内置写类工具继续只能写工作区，并且不能改写约定的敏感路径。
- 四层规则、三种模式、三种放行、plan-only 和 MCP 审批保持规格 04 与规格 02 的现有含义。

## User Stories

- **作为使用 MicroCode 改代码的人**，我想让 `ls`、`git status` 这类只读命令直接运行，这样就不用为查看目录反复点审批。
- **作为使用 MicroCode 改代码的人**，我想在 `/mode read` 下仍然跑不了任何命令，这样只读会话不会因为白名单而重新变成可执行会话。
- **作为项目维护者**，我想让代理即使获得批准，也不能改写 `.env`、权限文件和技能目录，这样本地规则和密钥不会被一次写入改掉。
- **作为维护 MicroCode 的工程师**，我想继续使用现有工具名、四层规则和三种模式，这样规格 04 的 YAML 和 `/permissions` 不用重做。

## Demoable Units of Work

### Unit 1: 安全命令白名单

**Purpose:** 让已确认的只读命令在 `ask` 模式下直接执行，同时保住 `read` 和 deny 的拦截。

**Functional Requirements:**

- 系统应为 `run_command` 增加安全命令白名单。白名单只作用于 `run_command`，不作用于 `git`、`test_runner`、`web_fetch`、`web_search` 或 MCP。
- 白名单固定为：`ls`、`dir`、`pwd`、`echo`、`cat`、`head`、`tail`、`wc`、`whoami`、`hostname`、`ver`、`where`、`git status`、`git diff`、`git log`、`python --version`、`python -V`、`py --version`、`java -version`、`java --version`。
- 去掉首尾空白后，命令文本与某一名单项完全相同，或等于“名单项 + 一个空格 + 后续参数”，即视为命中该名单项。`git status` 可以匹配 `git status -sb`，不能匹配 `git statusfoo`。Tab 不作为名单项和参数之间的分隔。
- 命令中若出现 `|`、`;`、`&&`、`>`、`$(` 或反引号，不得按白名单放行。现有对管道、重定向和多行命令的拒绝保持不变。
- 判定顺序应为：先黑名单；再检查规则文件是否无效，以及是否命中 deny；然后若模式为 `read`，拒绝全部 `run_command`；然后若规则给出 allow，放行；然后若命中白名单，放行且不询问；然后若模式为 `yes`，放行；否则按现有方式询问本次、本会话、始终允许或拒绝。
- 白名单不得打开黑名单命中的命令，也不得打开任何已命中的 deny。
- `/mode yes`、本地 allow 和记住的放行继续按规格 04 生效。白名单是额外的自动放行，不改写这些入口。
- `git` 工具的 `status`、`diff`、`log` 保持现有行为。本次不把 `git` 工具改名为白名单命令。

**Proof Artifacts:**

- Test: `ask` 模式下，`run_command` 执行 `git status` 或 `pwd` 时不询问，并真正启动该命令。
- Test: 本地 deny 规则 `deny: run_command(git status)` 命中时，即使命令在白名单中，也不执行。
- Test: `read` 模式下，`pwd` 被拒绝，文件和命令都不执行。
- Test: `python -c "print(1)"` 不在白名单中，`ask` 模式下仍进入审批。

### Unit 2: 黑名单补齐和敏感路径禁写

**Purpose:** 保持现有硬拦截，并让内置写类工具不能改写敏感文件。

**Functional Requirements:**

- 系统应继续在执行 `run_command` 前做现有硬拦截，至少包括：空命令、多行命令、管道和重定向、`rm -rf`、现有 Windows 递归删除、`chmod 777`、`git reset --hard`、`git clean`、`git push --force`、PowerShell 编码执行，以及 `format`、`mkfs`、`fdisk`、`diskpart`、`dd`、`shutdown`、`reboot`。
- 普通 `git push` 仍不得被黑名单拒绝。
- 文档中的这些模式也必须继续失败，不得因为本次改动而放行：递归强制删除根目录、`mkfs`、`dd` 写磁盘设备、`chmod -R 777 /`、fork bomb、`curl` 或 `wget` 管道到 shell、以及重定向覆盖磁盘设备。若现有拒绝管道、重定向或现有黑名单已经拦住其中某项，保持拒绝即可。
- `/mode yes`、白名单、本地 allow 和记住的放行都不得打开黑名单命中的命令。
- 内置文件工具应继续先 `resolve()`，再拒绝离开工作区的路径。系统临时目录不因此成为内置工具的可写根。
- 内置写类工具不得改写这些路径：名为 `.env` 的文件、`.microcode/permissions.local.yaml`、`.microcode/permissions.yaml`、`.microcode/skills/` 下的任何路径、`.microcode/mcp.json`。写类工具包括 `write_file`、`edit_file`、`patch_file`、`batch_copy`、`batch_move`、`batch_delete`。
- 禁写在路径解析之后判断。即使目标仍在工作区内，命中上述路径也返回失败，不写入。
- 读取这些路径不因本次禁写名单而新增拒绝。现有对 `.env` 的列出和搜索跳过保持不变。
- `/permissions`、始终允许和本会话放行仍可按规格 04 写入本地级或会话级规则。这些入口不是内置写类工具。
- 路径沙箱和禁写继续只约束内置工具。`run_command` 启动后的进程读写，以及 MCP 进程内部的文件访问，本次仍不关进路径沙箱。

**Proof Artifacts:**

- Test: `pytest tests/test_command_guard.py` 继续通过，普通 `git push` 不被黑名单拒绝，`git push --force` 仍被拒绝。
- Test: 文档中的 fork bomb 或 `curl` 管道到 shell 这类命令仍然失败，且不会进入审批。
- Test: `write_file` 写入 `.microcode/permissions.local.yaml` 失败，文件内容不变。
- Test: `write_file` 写入工作区内普通文件的现有审批路径继续可用。
- Test: 现有路径越界用例继续通过。

### Unit 3: 保持现有规则、模式和运行面

**Purpose:** 确认这次只补白名单、黑名单和禁写，不推翻已经验收的权限行为。

**Functional Requirements:**

- 系统应继续使用 `ask`、`yes`、`read`，名称和 `/mode` 入口保持不变。不新增 `acceptEdits`、`plan`、`bypassPermissions`、`custom`、`dontAsk`。
- 规则继续使用 `工具名(模式)`，工具名使用现有名字。不接受 `Bash(...)`。`run_command` 继续不经过系统 shell。
- 规则层继续为本地、会话、项目、用户，本地最高。同一层 deny 优先于 allow。无效 YAML 继续失败关闭。始终允许继续写入该次调用的完整主体，不改成前缀加 `*`。
- `/permissions` 的查看、删除和清空范围保持规格 04。
- plan-only 继续按规格 02 独立存在。打开后仍拦截全部非只读工具，不并入权限模式，也不允许写计划文件。
- MCP 调用继续先走与内置工具相同的规则、模式和审批。白名单不自动放行 MCP。`read`、deny 和用户拒绝仍阻止 MCP 调用发出。
- 默认图路径，以及 CLI、TUI、网页，都应使用同一套白名单、黑名单、禁写、规则和模式。
- `MICROCODE_AGENT_ENGINE=loop` 的旧路径本次保持现状。
- 权限拒绝、黑名单命中、deny、禁写和 `read` 拦截都应作为该次工具的失败结果返回。默认图路径把该结果交回模型，本轮继续。
- 网页继续不自动连接 MCP。

**Proof Artifacts:**

- Test: 规格 04 中本地 allow 盖过更低层 deny、同层 deny 盖过 allow、无效 YAML 失败关闭的用例继续通过。
- Test: `yes` 模式下，未命中 deny 的非白名单命令不再询问；命中 deny 的命令仍然失败。
- Test: plan-only 打开后，`write_file` 仍被拦截。
- Test: 本地 deny 命中 MCP 替身工具时，替身不会收到调用。
- CLI: `/mode read` 后执行白名单命令失败；`/mode ask` 后执行同一条白名单命令不再询问。

## Non-Goals (Out of Scope)

1. **不做 OS 级沙箱：** 不实现 seatbelt、bubblewrap、Windows AppContainer、`/sandbox`，也不因沙箱开启而自动放行命令。命令进程和 MCP 进程内部的文件访问本次仍不关进内核沙箱。
2. **不改规格 04 的规则语义：** 不改成文档中的三层规则、用户层优先、同层后写优先、无效 YAML 静默跳过，也不把始终允许改成前缀规则。
3. **不改权限模式名称：** 继续使用 `ask`、`yes`、`read`。
4. **不引入 Bash 别名：** 规则不接受 `Bash(...)`。不新增 Bash 工具。
5. **不改 plan-only：** 不把 plan-only 并进权限模式，也不增加计划文件写例外。
6. **不扩大内置工具的可写范围：** 不把系统临时目录或 `~` 展开后的工作区外路径纳入内置工具可写根。
7. **不做网络配额和审计日志。**

## Design Considerations

- 白名单是内置名单，不做成用户可改的 YAML。用户若要放行其他命令，继续写现有 allow 规则，或在审批时选择本次、本会话、始终允许。
- 禁写失败信息应指出被拒绝的路径，便于模型改写到其他文件。
- CLI、TUI、网页不新增模式开关。白名单命中时，界面上不应再出现该次命令的审批提示。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。本次只改命令判定、写路径保护和审批顺序，不改循环引擎。
- 黑名单和白名单放在现有 `microcode/workspace/guard.py` 附近。禁写放在现有路径解析和 `microcode/workspace/edit.py` 附近。审批顺序继续经过 `ToolContext.approve()`。
- 测试继续不联网、不调用真实模型。MCP 使用现有本地替身。

## Technical Considerations

- 权限 YAML 仍可能来自仓库或用户手改。继续只使用 `yaml.safe_load`，不使用会构造任意对象的加载方式。来源为 PyYAML 官方文档，文档持续更新。
- 规则 glob 继续沿用规格 04：`*` 匹配任意长度字符，包括空格和 `/`。白名单匹配不使用 glob，只使用整句相等或“名单项 + 空格 + 参数”。
- 白名单命令仍须先通过现有命令拆分。拆分失败的命令不得按白名单放行。
- 禁写判断使用解析后的工作区相对路径，避免用未解析的 `..` 或链接绕过名单。

## Security Considerations

- 黑名单先于白名单、规则 allow、`yes` 和人工放行。
- deny 和无效规则文件先于白名单。白名单不能把失败关闭变成放行。
- `read` 先于白名单和 allow。只读会话不能靠白名单执行命令。
- 禁写不能被 allow、`yes` 或人工放行打开。
- `/permissions` 仍是用户改本地规则的入口。代理不能通过 `write_file` 改本地或项目权限文件。
- 证明使用临时目录和本地替身，不提交真实 `.env`、会话文件或用户主目录里的规则文件。
- 拒绝说明不得包含密钥、令牌或完整的敏感请求内容。

## Success Metrics

1. **只读命令少问一次：** `ask` 模式下，名单中的命令不再询问即可执行。
2. **只读模式仍只读：** `read` 模式下，白名单命令也不能执行。
3. **硬拦截不回退：** 现有黑名单和文档中的高危模式都不能被白名单、allow 或 `yes` 打开。
4. **敏感路径写不进去：** 内置写类工具不能改写约定的权限文件、技能目录、MCP 配置和 `.env`。
5. **旧行为仍在：** 四层规则、三种放行、plan-only 和 MCP 审批的规格 04 / 规格 02 用例继续通过。

## Open Questions

1. Windows 上 `PWD` 与 `pwd` 是否视为同一条白名单命令。这只影响大小写，不影响名单内容和判定顺序。实现时可先按精确大小写匹配。
2. 禁写失败时的英文或中文句子可以由实现选择，只要能看出是敏感路径被拒绝。
