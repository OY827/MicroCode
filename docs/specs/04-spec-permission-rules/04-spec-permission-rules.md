# 04-spec-permission-rules.md

## Introduction/Overview

MicroCode 现在能拦住一批危险命令、把内置文件工具限制在工作区内，并在写文件或跑命令前询问用户。记住的放行只是当前工作区里的精确字符串，没有按工具和模式声明 allow 或 deny，也没有本地、项目、用户三层规则。本功能在现有 `ask` / `yes` / `read` 之上补上这套规则：危险命令改为正则硬拦截；内置工具继续走路径沙箱；规则用可手改的 YAML 分层存放；MCP 调用走同一套规则、模式和审批。拒绝后本轮继续，让模型可以改策略。

## Goals

- 危险命令在询问前用正则拦住，并且不能被规则或放行模式打开。
- 内置文件工具继续先解析真实路径，再拒绝离开工作区。
- 用户可以用 `工具名(模式)` 声明 allow 或 deny，并按本地级、会话级、项目级、用户级逐层判断。
- 规则未命中时，CLI、TUI、网页仍能选择本次、本会话或始终允许。
- MCP 工具调用纳入同一套规则、模式和审批。拒绝后仍把失败结果交回模型，本轮继续。

## User Stories

- **作为使用 MicroCode 改代码的人**，我想让已知高危命令在询问前就被拒绝，这样放行模式或一条宽泛的 allow 规则也不能把它们打开。
- **作为使用 MicroCode 改代码的人**，我想用手改 YAML 来放行 `run_command(git *)` 或拒绝写入某个路径，这样不用每次都点审批，也不用记住整条命令。
- **作为项目维护者**，我想把团队共用规则提交进仓库，同时把个人覆盖留在不提交的本地文件里，这样我的偏好不会覆盖同事的项目规则，除非我明确写在本地层。
- **作为使用 MicroCode 改代码的人**，我想在规则没有命中时选择只放行这一次、只放行本会话，或始终允许，这样临时操作不会变成永久规则。
- **作为维护 MicroCode 的工程师**，我想让 MCP 工具和内置写操作走同一套审批，这样外部工具不会绕过已经声明的规则。

## Demoable Units of Work

### Unit 1: 正则黑名单和内置工具路径沙箱

**Purpose:** 让危险命令在进入审批前失败，并保持内置文件工具不能写出工作区。

**Functional Requirements:**

- 系统应在执行 `run_command` 前用正则检查命令文本。命中已知高危命令时，直接返回失败结果，不再询问用户。
- 这条黑名单应覆盖现有硬拦截的行为，至少包括：空命令、多行命令、管道和重定向、`rm -rf`、现有 Windows 递归删除、`chmod 777`、`git reset --hard`、`git clean`、`git push --force`、PowerShell 编码执行，以及 `format`、`mkfs`、`fdisk`、`diskpart`、`dd`、`shutdown`、`reboot`。
- 普通 `git push` 不应被黑名单拒绝。它继续进入后续规则和审批。
- `/mode yes`、本地 allow 规则和记住的放行都不得打开黑名单命中的命令。
- 黑名单只作用在 `run_command`。`git` 工具继续只提供 `status`、`diff`、`log`、`add`、`commit`，不因为本次新增 push。
- 内置文件工具应继续先 `resolve()` 再判断路径是否仍在工作区内。越界路径返回失败，不写入工作区外。
- 路径沙箱继续只约束内置工具。`run_command` 启动后的进程读写，以及 MCP 进程内部的文件访问，本次不额外关进沙箱。
- 写入 `.env` 的现有拒绝保持不变。

**Proof Artifacts:**

- Test: `pytest tests/test_command_guard.py` 通过，证明高危命令被拒绝，普通 `git push` 不被黑名单拒绝。
- Test: 一条本地 allow 规则或 `/mode yes` 仍不能执行 `git push --force`。
- Test: 现有路径越界用例继续通过，证明内置工具仍不能离开工作区。

### Unit 2: 分层 YAML 规则

**Purpose:** 让用户、项目和当前会话用可手改的规则决定放行或拒绝，并按已确认的优先级生效。

**Functional Requirements:**

- 系统应支持规则写法 `工具名(模式)`。工具名使用本项目现有名字，例如 `run_command`、`write_file`、`git`。不接受 `Bash` 别名。
- 每条规则的结果只有 `allow` 或 `deny`。
- 模式支持精确文本和 glob。`*` 匹配任意长度字符，包括空格和 `/`。`?` 匹配一个字符。没有通配符时按整段精确匹配。
- 规则应放在四个位置，优先级从高到低为：
  1. 本地级：`.microcode/permissions.local.yaml`，不提交。
  2. 会话级：当前会话文件 `.microcode/sessions/<id>.json` 中的规则。
  3. 项目级：`.microcode/permissions.yaml`，可以提交。
  4. 用户级：`~/.microcode/permissions.yaml`。若设置了 `MICROCODE_HOME`，用户级目录改为该路径。
- 某一层对当前工具和模式给出结论后，系统不再查看更低层。本地级因此盖过会话级、项目级和用户级。
- 同一层里，只要有一条匹配的 `deny`，结果就是拒绝；否则只要有一条匹配的 `allow`，结果就是放行；都没有则继续下一层。
- YAML 文件使用下面的结构，方便人工修改：

```yaml
rules:
  - run_command(git *)
  - deny: write_file(.env)
```

- 未写 `deny:` 前缀的条目表示 allow。写了 `deny:` 前缀的条目表示 deny。
- 缺失的规则文件表示该层没有规则。文件存在但 YAML 无效、条目无法解析时，本次工具调用返回失败，并说明是哪一层文件无效。不得把无效文件当成“没有拒绝”。
- 读取 YAML 时只使用安全加载。不得使用会构造任意对象的加载方式。
- 项目级文件应能被 git 跟踪。`.gitignore` 改为忽略 `.microcode/` 下的本地状态，但不再忽略 `.microcode/permissions.yaml`。`.microcode/permissions.local.yaml` 和会话文件继续忽略。
- 若工作区里仍有旧的 `.microcode/permissions.json`，系统应把它的写路径和命令当作 allow 规则迁入本地级 YAML，并在迁移成功后不再把它当作现行规则来源。
- `/permissions` 应能查看四层规则。自动写入和 `/permissions remove`、`/permissions clear` 只改会话级和本地级。项目级和用户级只通过手改 YAML 改变。

**Proof Artifacts:**

- Test: 本地 allow 盖过会话 deny、项目 deny 和用户 deny，证明本地级最高。
- Test: 本地层没有命中时，会话 deny 盖过项目 allow。
- Test: 同一层同时有匹配的 allow 和 deny 时，结果为 deny。
- Test: 无效 YAML 使该次工具调用失败，并且没有执行写入或命令。
- Test: 旧 `permissions.json` 中的一条命令被迁到本地 YAML 后，下一次相同命令不再询问。
- CLI: `/permissions` 能列出本地、会话、项目、用户四层中的规则。

### Unit 3: 权限模式和三种放行

**Purpose:** 保留现有三档模式，并在规则没有给结论时把决定交回用户。

**Functional Requirements:**

- 系统应继续使用 `ask`、`yes`、`read` 三个模式，名称和 `/mode` 入口保持不变。
- `read` 应继续拦截本会话的写和命令，即使更低层或本层有 allow。黑名单和 deny 也仍然拒绝。
- `yes` 应继续跳过询问。它不能打开黑名单，也不能打开任何已命中的 deny。没有 deny 时，`yes` 可以执行原本需要询问的写和命令。
- `ask` 下，规则给出 allow 则不再询问；给出 deny 则直接拒绝；四层都没有结论时询问用户。
- 询问时应提供三种放行：本次、本会话、始终允许。拒绝仍然可用。写文件继续可以在批准前修改内容。
- 本次放行只作用于这一次调用，不写文件。
- 本会话放行写入当前会话文件，且只在本地级没有更高结论时生效。
- 始终允许写入 `.microcode/permissions.local.yaml`，不写入项目级或用户级。
- CLI 和 TUI 应能用现有审批入口表达这三种放行。网页审批面板应提供对应控件，且不破坏现有三栏布局。
- 权限拒绝、黑名单命中、deny 规则和只读模式拦截都应作为该次工具的失败结果返回。默认图路径把该结果交回模型，本轮继续。

**Proof Artifacts:**

- Test: `read` 模式下，即使本地 YAML 允许写入，文件也不会被创建。
- Test: `yes` 模式下，未命中 deny 的命令不再询问；命中 deny 的命令仍然失败。
- Test: 选择本会话放行后，同一会话的下一次匹配调用不再询问；新会话仍会询问。
- Test: 选择始终允许后，规则出现在 `permissions.local.yaml`，并且下一次匹配调用不再询问。
- Test: 用户拒绝后，模型仍能收到失败结果并给出后续回复。
- 网页: mock 服务上的审批面板能看到本次、本会话、始终允许和拒绝，三栏布局保持不变。

### Unit 4: MCP 纳入同一套审批

**Purpose:** 让 MCP 工具不能绕过规则、模式和人工确认。

**Functional Requirements:**

- CLI 启动并连接 MCP 后，MCP 工具调用应先走与内置工具相同的规则、模式和审批，再发送外部调用。
- MCP 规则中的工具名使用现有包装名，例如 `mcp__server__echo`。模式匹配该调用参数的稳定单行文本。`*` 可以匹配任意参数。
- deny、`read` 模式和用户拒绝都应阻止这次 MCP 调用发出。allow、`yes` 模式和用户放行后才发出调用。
- 网页继续不自动连接 MCP。网页若将来已经持有 MCP 工具，本次不新增自动连接；已连接路径上的规则行为由 CLI 启动路径证明。
- MCP 调用被拒绝时，本轮继续，晚到结果不得改写已经结束的拒绝结果。
- 取消或拒绝说明不得包含密钥、令牌或完整的敏感请求内容。

**Proof Artifacts:**

- Test: 本地 deny 规则命中 MCP 替身工具时，替身不会收到调用，本轮以失败工具结果继续。
- Test: 没有规则时，MCP 调用会进入审批；用户拒绝后替身不会收到调用。
- Test: 现有 MCP 连接测试继续通过，证明纳入审批没有改掉连接边界。

## Non-Goals (Out of Scope)

1. **不沙箱命令进程和 MCP 进程：** `run_command` 启动后的程序，以及 MCP 服务器进程内部的文件访问，不要求留在项目目录内。
2. **不改权限模式名称：** 继续使用 `ask`、`yes`、`read`。
3. **不引入 Bash 别名：** 规则不接受 `Bash(...)`。`run_command` 继续不经过系统 shell。
4. **不扩大黑名单语义：** 普通 `git push` 不加入不可放开的硬拦截。`git` 工具不新增 push。
5. **不做网络配额和审计日志：** 不新增请求配额、资源限制或独立审计日志。`web_fetch` 现有地址限制保持不变。
6. **不改 plan-only：** plan-only 继续按规格 02 拦截写类工具，不并入本次规则文件。
7. **不自动改项目级和用户级文件：** 始终允许和 `/permissions` 的删除、清空只写会话级和本地级。

## Design Considerations

- 规则文件优先保证人手能改。条目使用 `run_command(git *)` 和 `deny: write_file(.env)` 这种单行形式。
- CLI / TUI 在现有审批提示中增加本会话选项。建议按键为：本次 `y`，本会话 `s`，始终允许 `a`，拒绝 `n`。写文件保留现有编辑选项。
- 网页在现有审批面板增加 Session 按钮，放在 Yes 和 Always 旁边。Cancel、No、Edit 保持可用。三栏布局不变。
- `/permissions` 先按层打印规则来源路径，再打印该层条目。项目级和用户级标明“手改文件”，避免用户以为删除命令会改团队规则。

## Repository Standards

- 继续使用 Python 3.11+、`microcode/` 包结构和 `tests/` 下的 pytest。
- 默认回合继续走现有 LangGraph 路径。本次只改审批和规则判断，不改循环引擎。
- 权限逻辑集中在现有 `microcode/session/permissions.py` 和 `microcode/workspace/guard.py` 附近，工具通过现有 `ToolContext.approve()` 进入。
- 测试继续不联网、不调用真实模型。MCP 使用现有本地替身。
- 新增 YAML 依赖写入 `pyproject.toml`，不加入与规则解析无关的包。

## Technical Considerations

- 规则文件由人编写，也可能来自仓库。PyYAML 官方文档说明 `yaml.load` 可以构造任意对象，不应加载不可信文档；`yaml.safe_load` 只解析标准 YAML 类型。本次读取权限 YAML 必须使用 `yaml.safe_load`。来源为 PyYAML 官方文档，文档持续更新。
- glob 不使用会在 `/` 处停下的路径语义。`write_file(docs/*)` 应能匹配 `docs/a.md`。
- 旧 `permissions.json` 只作为迁移输入。迁移写入本地 YAML 时保留原有 allow 含义。
- `.gitignore` 需要从忽略整个 `.microcode/` 改为忽略该目录下的内容，并用例外放行 `.microcode/permissions.yaml`。
- 会话规则存在会话 JSON 中，因为会话本身已经是 JSON。它仍参与优先级，但不是 YAML 层。
- MCP 包装名保持 `mcp__<server>__<tool>`。规则匹配发生在真正 `call_tool` 之前。

## Security Considerations

- 黑名单和路径沙箱先于模式和规则执行。
- deny 不能被 `yes`、allow 或本次放行绕过；只有更高层的明确结论可以盖过更低层。
- 无效规则文件失败关闭，不默许放行。
- 自动生成的始终允许规则只写入本地级，不改团队共享的项目级文件。
- 权限 YAML、会话文件和证明输出不得包含 API 密钥、令牌或环境变量值。
- 证明使用临时目录和本地替身，不提交真实 `.env`、会话数据库或用户主目录里的规则文件。

## Success Metrics

1. **高危命令拦得住：** 黑名单命中的命令在审批前失败，普通 `git push` 仍可进入审批。
2. **规则分层生效：** 本地级盖过会话级，会话级盖过项目级，项目级盖过用户级；同层 deny 盖过 allow。
3. **三种放行可区分：** 本次不落盘，本会话写入会话文件，始终允许写入本地 YAML。
4. **MCP 走审批：** deny 或用户拒绝时，MCP 替身收不到调用。
5. **拒绝不中断回合：** 失败工具结果回到模型后，本轮还能继续。

## Open Questions

1. 生成的本地 YAML 是否在每条自动规则上方写注释，记录它来自哪一次“始终允许”。这只影响文件可读性，不影响匹配结果。
2. `/permissions` 的空层是省略不打印，还是打印“无规则”。两种都能验收查看命令，实现时可选择更短的输出。
