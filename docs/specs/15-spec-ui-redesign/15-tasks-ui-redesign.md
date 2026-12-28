# 15-tasks-ui-redesign.md

对应规格：`docs/specs/15-spec-ui-redesign/15-spec-ui-redesign.md`

实现时采用以下已记录假设：

- 会话短标题取首条用户消息，去掉首尾空白后截到 40 个字符。没有用户消息时回退为会话 id。
- 默认栏宽：左栏 280px，右栏 360px。最小栏宽：左栏 200px，右栏 240px，中栏 320px。窄屏切换阈值 900px。
- 卡通配色使用浅奶油底、圆角卡片和一组高饱和点缀色。具体色值由实现选择，但代码、Diff、路径和命令必须保持等宽可读。
- 状态时长：不足 1 分钟显示秒，例如 `Working · 12s`；达到或超过 1 分钟显示分和秒，例如 `Working · 1m 12s`。结束后保留总时长。
- 审批原因、只读失败和路径逃逸的具体句子由实现选择，只要用户能看出原因。
- SSE 事件名可以继续用 `cancelled`。网页、TUI 和 CLI 的用户可见结束状态写成 `Stopped`。
- 测试不联网、不调用真实模型。网页证明使用临时目录和 `--mock`。涉及队员 Worktree 的证明使用临时 Git 仓库，并配置本地 `user.name` / `user.email`。
- 规格 12 到 14 中断言旧三栏 class 名、以及“不改三栏布局”的测试，实现时改到本规格。历史规格正文不回写。
- 不实现多项目、内置 PR、TUI 三栏、TUI 卡通、CLI 布局重做、hunk 级审阅、取消后自动 undo、队员视图发消息、网页保存队员 Worktree、子 Agent 完整对话回放，也不新增前端依赖。

父任务按依赖排列：先做网页三栏外壳、拖动宽度和卡通外观，再做流式工具卡片、中断和状态词，然后做 Diff 先行的审批和按文件审阅，最后做代理谱系、结果查看、三端收口和说明更新。

## 仓库规范证据

| 来源文件 | 读取状态 | 提取到的规范 | 冲突 |
| --- | --- | --- | --- |
| `AGENTS.md` | not found | 无 | none |
| `README.md` | yes | Python 3.11+；pytest 回归；默认图路径；`--mock` 可离线；默认全屏 TUI；网页是可选本地 UI；写文件和跑命令要审批 | 尚未写新三栏职责和卡通工作台。任务 4.8 补上，实现以规格 15 为准 |
| `CONTRIBUTING.md` | not found | 无 | none |
| `.github/pull_request_template.md` | not found | 无 | none |
| `pyproject.toml` | yes | Python 3.11+；测试目录为 `tests/`；不新增依赖 | none |
| `web/package.json` | yes | Vite + React；`npm run build`；`oxlint`；现有依赖只有 `react` 和 `react-dom` | none |
| `docs/design.md` | yes | 写文件和跑命令要审批；路径不得离开工作区；网页三栏目前写成左文件、中编辑、右对话；`/undo` 只恢复文件；团队队员改各自 Worktree | 任务 4.8 改成新三栏职责，实现以规格 15 为准 |
| `.gitignore` | yes | `.microcode/*` 已忽略 | none |

规范置信度：中。根目录 `README.md`、`pyproject.toml`、`web/package.json`、`docs/design.md` 和 `.gitignore` 已读；仓库没有 `AGENTS.md`、`CONTRIBUTING.md` 或 PR 模板。

## Relevant Files

| File | Why It Is Relevant |
| --- | --- |
| `web/src/App.jsx` | 网页三栏、会话列表、对话、审批、文件编辑和结果栏。 |
| `web/src/App.css` | 三栏布局、拖动分隔条、卡通外观和窄屏切换。 |
| `web/src/index.css` | 当前把 `#root` 限制成居中窄栏。需要改成铺满窗口。 |
| `web/package.json` | 确认不新增前端依赖，构建命令仍是 `npm run build`。 |
| `microcode/server/app.py` | 会话列表、变更、文件读写，以及后续子 Agent、团队和只读 Worktree 接口。 |
| `microcode/server/sessions.py` | 会话公开字段。需要补标题、状态、最新步骤和时长。 |
| `microcode/server/turns.py` | SSE 事件、审批等待和取消。界面把 `cancelled` 显示成 `Stopped`。 |
| `microcode/session/checkpoint.py` | 会话变更和 Diff 的对比基准。 |
| `microcode/workspace/edit.py` | 现有 unified diff 预览，审批右栏可复用。 |
| `microcode/agents/tasks.py` | 普通子 Agent 的名称、状态、摘要和结果。 |
| `microcode/teams/manager.py` | 活动团队和队员花名册。 |
| `microcode/teams/transcript.py` | 队员 transcript 只读查看。 |
| `microcode/tui/app.py` | TUI 状态词和审批摘要。 |
| `microcode/tui/chrome.py` | TUI 页脚和审批条。 |
| `microcode/tui/transcript.py` | TUI 工具行短标记和展开后的状态词。 |
| `microcode/app/main.py` | CLI 结束用语。 |
| `microcode/app/repl.py` | REPL 取消和结束用语。 |
| `README.md` | 说明新网页三栏、状态词和卡通工作台。 |
| `docs/design.md` | 把网页三栏从左文件、中编辑、右对话改成左导航、中对话、右结果。 |
| `tests/test_mcp_alignment.py` | 旧三栏 class 名断言要改到新名字。 |
| `tests/test_web_sessions.py` | 会话列表标题和状态。 |
| `tests/test_web_tree.py` | 主仓库文件树保持不变。 |
| `tests/test_web_decisions.py` | 审批决策、Diff 和 Edit。 |
| `tests/test_web_turns.py` | 流式事件和取消。 |
| `tests/test_web_commands.py` | 网页命令、斜杠补全和团队调用。 |
| `tests/test_tui.py` | TUI 状态词与审批说明。 |
| `tests/test_repl.py` | CLI 取消、失败和完成的结束用语。 |
| `tests/test_hooks.py` | Hook 拒绝后不弹审批。 |
| `tests/test_plan_only.py` | plan-only 边界在界面重塑后仍失败在原处。 |
| `tests/test_permission_alignment.py` | `read`、白名单和 deny 继续有效。 |
| `tests/test_checkpoint.py` | 取消后已写入文件仍留在变更结果，不自动 undo。 |
| `tests/test_teams.py` | 队员谱系和 Worktree 只读查看的后端数据。 |
| `tests/test_ui_redesign.py` | 新建：三栏 class、拖动宽度、卡通样式、工具卡片、状态词和谱系界面的源码与接口证明。 |

### Notes

- 测试命令使用仓库约定：在仓库根目录运行 `.\.venv\Scripts\python.exe -m pytest`。网页构建在 `web` 下运行 `npm run build`。
- 证明材料只用临时目录、临时 Git 仓库、`--mock`、脚本模型和本地 pytest。
- 现有审批、取消、plan-only、MCP、规格 11 子 Agent、规格 12 Worktree、规格 13 `Bash` 和规格 14 团队测试应继续通过。
- 历史规格 01 到 14 的验收记录不回写。

## Tasks

### [x] 1.0 重排网页三栏，并加上拖动宽度和卡通外观

#### 1.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_ui_redesign.py tests/test_web_sessions.py tests/test_web_tree.py tests/test_mcp_alignment.py -q` 通过。网页源码包含 `nav-pane`、`chat-pane`、`result-pane`，不再包含作为布局标识的 `tree-pane` 和 `editor-pane`。`tests/test_mcp_alignment.py` 的三栏断言改到新名字。
- Test: 会话列表渲染短标题，而不是只渲染会话 id。有首条用户消息时标题来自该消息；没有用户消息时回退为会话 id。
- Test: 打开主仓库文件后，右栏出现该文件内容，保存后磁盘内容更新。未保存切换文件时仍先确认。`/api/tree` 和 `/api/file` 仍绑定主仓库。保存路径逃出工作区或写入 `.env` 时失败，目标文件不被改写。
- Test: `web` 下 `npm run build` 成功。`web/package.json` 不新增依赖。
- Demo: 浏览器里能看到浅色卡通三栏。拖动左右分隔条后宽度变化；刷新后宽度保持；双击分隔条后回到默认宽度。窄屏下仍能分别打开导航、对话和结果。

#### 1.0 Tasks

- [x] 1.1 在 `public_session()` 或等价会话摘要里补 `title`。短标题取首条用户消息，去掉首尾空白后截到 40 个字符；没有用户消息时回退为会话 id。本任务先不改状态词，状态字段留给任务 2.7。
- [x] 1.2 把网页三栏 class 改成左 `nav-pane`、中 `chat-pane`、右 `result-pane`。页面不再把 `tree-pane` 或 `editor-pane` 当作布局标识。同步改 `tests/test_mcp_alignment.py` 的三栏断言。历史规格 01 到 14 的验收记录不回写。
- [x] 1.3 左栏显示当前工作区、会话列表和主仓库文件树。会话列表渲染短标题，并继续提供新建和删除。不新增多项目切换，也不做 PR 面板。点文件在右栏打开，不再占用中栏。
- [x] 1.4 中栏保留当前会话的对话、输入区和现有斜杠命令补全。plan-only 开关、查看、批准、驳回继续可用。现有 Background 切后台按钮、`ask_required` 回答和等待中的取消继续可用。本任务先保持对话流式刷新，工具卡片留给任务 2.0。
- [x] 1.5 右栏在未审批时能打开主仓库文件，并继续提供编辑和保存。未保存切换文件时仍先确认是否丢弃。保存仍走现有工作区文件接口，路径不能逃出工作区，也不能写入 `.env`。当前 `/api/file` 只拦路径逃逸，实现时要把 `.env` 一并拒绝。
- [x] 1.6 左右两条竖向分隔条可用鼠标拖动，分别调整左栏和右栏宽度。中栏吃掉剩余空间。默认和最小宽度按已记录假设：左栏 280/200px，右栏 360/240px，中栏最小 320px。拖动后的宽度记在浏览器本地，刷新后保持。双击分隔条恢复默认宽度。宽度只影响布局，不写入会话文件。
- [x] 1.7 网页整体改成卡通工作台：圆角卡片、稍厚描边、软阴影、浅色底和高饱和点缀色。标题和按钮可以更圆。代码、Diff、路径和命令继续使用等宽字体。只改现有 CSS 和现有 React / Vite，不新增前端框架、编辑器内核、图标库或插画包。`#root` 铺满可用窗口，不再限制成居中 1126px 窄栏。
- [x] 1.8 视口窄于 900px 时，三栏可以收成可切换的三页，但仍能分别到达导航、对话和结果，不能改成只能聊天。
- [x] 1.9 编写并运行任务 1.0 的证明，包括 `npm run build`。确认斜杠补全、plan-only、会话删除、Background 按钮和 `ask_required` 回答仍在。保存 `.env` 或逃出工作区失败。拖动、刷新保持、双击恢复默认和卡通外观以源码断言加 Demo 核对。

### [x] 2.0 做出流式工具卡片、中断和统一状态词

#### 2.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_ui_redesign.py tests/test_web_turns.py tests/test_web_sessions.py tests/test_tui.py tests/test_repl.py -q` 通过。网页在收到 `tool_start` 后立刻出现带工具名和关键参数的卡片；随后 `tool_output` 追加到该卡片，而不是等 `tool_result` 才出现。
- Test: 运行中的网页能取消本轮，页面状态变为 `Stopped`，且取消后已写入文件仍在。
- Test: 没有活动回合时状态为 `Idle`。会话处于等待审批或等待回答时，状态为 `Waiting`；正常结束后为 `Done`；出错结束后为 `Failed`。会话行显示状态和时长。
- Test: TUI 运行中状态使用 `Working`，取消后使用 `Stopped`。TUI 仍不是三栏，也不是卡通外观。
- Test: CLI 取消或失败时，结束用语出现 `Stopped` 或 `Failed`，不再把用户可见结束状态写成 `cancelled`。可用临时目录里的 `tests/test_repl.py`，以及 `.\.venv\Scripts\microcode.exe --cwd <tmp> --mock --once --no-tui` 的失败或完成路径核对。CLI 过程输出格式保持原样。

#### 2.0 Tasks

- [x] 2.1 模型文本增量继续在生成时出现，不等整轮结束后一次性渲染。`thinking` 事件仍可显示，不要求把思考过程做成新的子对话。
- [x] 2.2 每次工具调用显示为结构化卡片，不再只显示 `Exploring` / `Editing` 这类阶段折叠行。卡片至少包含工具名、状态、关键参数、已收到的输出和耗时。收到 `tool_start` 后立刻出现该卡片。
- [x] 2.3 关键参数至少覆盖路径、命令、队员名这类能判断方向的字段。默认不把整段原始 JSON 当作唯一展示。
- [x] 2.4 `Bash`、`test_runner` 和现有会发出 `tool_output` 的工具，卡片输出继续边跑边追加，不等 `tool_result` 才出现。
- [x] 2.5 工具卡片状态使用 `Running`、`Done`、`Failed`、`Stopped`、`Waiting`。失败卡片默认展开错误。同一状态在左栏、中栏标题、工具卡片、悬停卡片和结束行使用同一套词。
- [x] 2.6 网页中栏在本轮运行、等待审批或等待回答时，始终能取消。取消后该轮用户可见状态写成 `Stopped`。网页不再用 `cancelled` 作为用户可见的结束状态。取消不自动执行 `/undo`。已经写入的主仓库文件仍留在变更结果里。
- [x] 2.7 会话和当前回合的状态词统一为 `Idle`、`Working`、`Waiting`、`Stopped`、`Failed`、`Done`。没有活动回合时为 `Idle`。等待审批或等待 `ask_required` 回答时为 `Waiting`。会话摘要补状态、最新步骤、开始时间和时长。网页会话行直接显示状态和时长；悬停显示完整标题、最新步骤、运行时长；结束后显示结束原因和时间。时长格式按已记录假设。
- [x] 2.8 TUI 页脚和结束说明改用同一套状态词。工具行可以继续保留 `ok` / `err` 短标记，但展开后的状态词与网页一致。TUI 不改成三栏，也不改成卡通。CLI 不改布局和过程输出格式，只把取消、失败、完成这些结束用语改成同一套状态词。
- [x] 2.9 编写并运行任务 2.0 的证明，包括 CLI 结束用语核对。确认取消后已写入文件仍在，SSE 事件名仍可以是 `cancelled`。等待回答期间仍可取消。

### [x] 3.0 把审批改成 Diff 先行，并按文件审阅

#### 3.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_ui_redesign.py tests/test_web_decisions.py tests/test_web_turns.py tests/test_tui.py tests/test_plan_only.py tests/test_permission_alignment.py tests/test_hooks.py -q` 通过。`ask` 下写文件时，网页先在右栏出现该文件 Diff 和原因，中栏出现 Yes / Session / Always / Edit / No。点 No 后目标文件不被创建。
- Test: 白名单命令、`yes` 模式和已记住的 allow 不出现审批面板。批量改文件在 `ask` 下仍要审批。Hook 拒绝的调用不弹审批。`read`、plan-only 和路径逃逸继续按原边界失败。
- Test: 点 Edit 后可在右栏改正文；确认写入后磁盘内容等于修改后的正文，而不是原来的拟写入内容。确认前不落盘。
- Test: 审批按钮在面板出现后 200ms 内不可点，之后可点。TUI 审批不加这段延迟。
- Test: 会话变更数据能按新增、修改、删除分组，并能展开 Diff，而不只是 `+/-` 行数。
- Test: 审批等待期间取消后状态为 `Stopped`，该次写入不落盘。

#### 3.0 Tasks

- [x] 3.1 审批决策种类保持 Yes、Session、Always、Edit、No。命令审批继续没有 Edit 正文。审批时中栏只保留决策按钮和取消。
- [x] 3.2 `ask` 模式下，写文件、批量改文件和未放行命令仍要审批。`yes`、白名单、已记住的 allow，以及已被 Hook 拒绝的调用，都不弹审批。
- [x] 3.3 `read`、plan-only、deny、黑名单和路径沙箱继续有效。界面不能绕过这些拒绝。
- [x] 3.4 写文件或批量改文件需要审批时，右栏先按文件展示 Diff，并说明改了什么、为什么改。现有 `approval_required` 已带 `path`、`proposed` 和含 preview 的 `summary`；实现要把 Diff 和原因放到右栏，不能只在中栏展示拟写入正文。
- [x] 3.5 “改了什么”至少包含路径、动作和 Diff。“为什么改”优先使用工具摘要；没有单独原因字段时，使用当前用户请求的短摘录。界面不编造模型没有给出的理由。
- [x] 3.6 会话变更结果从现在的路径加 `+/-` 行数，升级为可按新增、修改、删除分组，并能展开查看 Diff。对比基准仍是本会话该文件的第一次快照和当前内容。现有 `added` / `removed` 可以保留，作为分组旁的计数。
- [x] 3.7 点 Edit 后，右栏从 Diff 切到可编辑正文。中栏保留确认写入和返回。确认前不落盘。确认后按现有 Edit 语义写入修改后的正文。第一期按文件审阅这一次拟写入，不提供 hunk 级接受、拒绝或回滚。
- [x] 3.8 网页审批按钮在面板出现后 200ms 才可点。TUI 审批条继续留在底部。摘要先给出路径、`+/-` 和原因；完整 Diff 仍可按现有方式给出。TUI 继续靠显式按键确认，不加这段延迟。
- [x] 3.9 审批等待期间仍可取消。取消后状态为 `Stopped`，该次写入不落盘。编写并运行任务 3.0 的证明，包括 Hook 拒绝不弹审批。

### [x] 4.0 接上代理谱系、只读结果查看和说明更新

#### 4.0 Proof Artifact(s)

- Test: `.\.venv\Scripts\python.exe -m pytest tests/test_ui_redesign.py tests/test_web_commands.py tests/test_web_tree.py tests/test_teams.py tests/test_agents.py tests/test_tui.py -q` 通过。启动普通后台子 Agent 后，左栏或等价会话摘要能看到该子 Agent 的名称和状态。选中后右栏能看到其结果摘要，中栏仍是主会话。
- Test: `TeamCreate` 并 spawn 队员后，左栏能看到团队和队员。选中队员后中栏出现该队员记录且不能从该视图发送。右栏能只读看到其 Worktree 文件。
- Test: 选中队员后，`/api/tree` 仍列出主仓库文件，不改列该队员 Worktree 根。
- Test: 试图通过网页保存队员 Worktree 文件时失败，该 Worktree 文件内容不变。主仓库文件仍可保存。
- Test: CLI `--mock --once --yes "discover-team crew alice"` 仍能完成团队调用。网页对同一条 mock 调用给出同类结果。
- Diff: `README.md` 和 `docs/design.md` 能看到新三栏职责、右栏看结果、状态词和卡通工作台，不再把网页写成左文件、中编辑、右对话。
- Test: 任务 4.0 相关回归和全量 pytest 通过。`web` 下 `npm run build` 成功。

#### 4.0 Tasks

- [x] 4.1 左栏按当前工作区列出会话。当前会话下，如有普通子 Agent 或活动团队，列出这些对象及其状态。没有普通子 Agent 时，不显示空的子 Agent 节点。没有活动团队时，不显示空的团队节点。普通子 Agent 和队员要能区分；队员显示在团队节点下。
- [x] 4.2 选中普通子 Agent 后，中栏仍显示主会话。右栏显示该任务的状态、摘要和结果。不新做子 Agent 完整内部对话回放。查看子 Agent 不得取消或替换当前 Lead 回合。
- [x] 4.3 选中队员后，中栏只读显示该队员 transcript。输入框仍属于当前会话的 Lead。查看队员时不能从该只读视图发消息。要给队员说话，先回到 Lead 视图，再由 Lead 调用 `SendMessage`。
- [x] 4.4 选中队员后，右栏显示该队员 Worktree 的路径、分支、是否有未合并改动，并能只读打开其中的文件和 Diff。网页不能把队员 Worktree 文件保存回去。
- [x] 4.5 主仓库文件树继续列出主仓库文件。选中队员不得把文件树根切到该队员 Worktree。现有 `/api/tree` 对主仓库的行为保持不变，继续跳过 `.microcode/`。
- [x] 4.6 增加网页只读入口，读取当前会话的子 Agent 状态、活动团队成员、队员 transcript，以及队员 Worktree 内的只读文件内容。这些读取不能逃出对应根目录。失败关闭，不回退成主仓库写入。现有 `/api/file` 保存入口不得写成队员 Worktree。
- [x] 4.7 进程重启后不把上次活动团队恢复成当前团队。左栏也不把旧团队目录画成活动团队。
- [x] 4.8 更新 `README.md` 和 `docs/design.md`。写明网页已改成左导航、中对话、右结果，右栏看结果和文件，状态词，以及卡通工作台。TUI 仍是默认交互面，不改成三栏或卡通。CLI、TUI、网页对同一条工具调用和审批给出同类结果。图路径和 loop 路径不因这次界面重塑改变工具语义。规格 01 到 14 的历史验收记录保持原文，不回写。
- [x] 4.9 运行任务 4.0 的证明、CLI 证明、全量 pytest 和 `npm run build`。确认斜杠命令、plan-only、Session / Always / Edit、`read`、Hook、MCP、路径沙箱和三端同类结果仍成立。

## 需求到测试对照

| 规格要求 | 任务 | 计划证明 |
| --- | --- | --- |
| 三栏 class 改为 `nav-pane`、`chat-pane`、`result-pane`，不再依赖旧布局标识 | 1.2、1.9 | `tests/test_ui_redesign.py`、`tests/test_mcp_alignment.py` |
| 左栏显示当前工作区、会话列表和主仓库文件树；不做多项目和 PR | 1.3 | `tests/test_ui_redesign.py`、`tests/test_web_tree.py` |
| 会话短标题；没有用户消息时回退会话 id | 1.1、1.3 | `tests/test_web_sessions.py` |
| 中栏保留对话、输入、斜杠补全、plan-only 和会话删除 | 1.4、1.9 | `tests/test_web_commands.py`、`tests/test_web_sessions.py` |
| Background 按钮、`ask_required` 回答和等待中取消继续可用 | 1.4、1.9、2.9 | `tests/test_web_turns.py`、`tests/test_ui_redesign.py` |
| 右栏打开、编辑、保存主仓库文件；未保存切换先确认 | 1.5 | `tests/test_web_tree.py`、`tests/test_ui_redesign.py` |
| 网页保存不能逃出工作区，也不能写入 `.env` | 1.5、1.9 | `tests/test_web_tree.py` |
| 左栏点文件在右栏打开，不再占用中栏 | 1.3、1.5 | `tests/test_ui_redesign.py` |
| 左右分隔条可拖；最小宽度；中栏吃剩余空间 | 1.6 | `tests/test_ui_redesign.py`、Demo |
| 宽度写入浏览器本地；刷新保持；双击恢复默认 | 1.6 | `tests/test_ui_redesign.py`、Demo |
| 窄屏收成可切换三页，仍能到达导航、对话和结果 | 1.8 | `tests/test_ui_redesign.py`、Demo |
| 卡通工作台；代码和 Diff 等宽；不新增前端依赖 | 1.7、1.9 | `web/package.json`、`npm run build`、Demo |
| 根布局铺满窗口，不再居中窄栏 | 1.7 | `tests/test_ui_redesign.py` |
| 模型文本增量继续在生成时出现 | 2.1 | `tests/test_web_turns.py` |
| 工具调用改成结构化卡片，`tool_start` 后立刻出现 | 2.2 | `tests/test_ui_redesign.py`、`tests/test_web_turns.py` |
| 卡片含工具名、状态、关键参数、输出和耗时 | 2.2、2.3 | `tests/test_ui_redesign.py` |
| 关键参数覆盖路径、命令、队员名；不只展示原始 JSON | 2.3 | `tests/test_ui_redesign.py` |
| `Bash`、`test_runner` 等 `tool_output` 边跑边追加 | 2.4 | `tests/test_web_turns.py` |
| 工具卡片状态词；失败卡片默认展开错误 | 2.5 | `tests/test_ui_redesign.py` |
| 运行中或等待审批时始终能取消；结束写成 `Stopped` | 2.6 | `tests/test_web_turns.py`、`tests/test_web_decisions.py` |
| 取消不自动 `/undo`；已写入文件仍在 | 2.6 | `tests/test_web_turns.py`、`tests/test_checkpoint.py` |
| 无活动回合为 `Idle`；等待审批或回答为 `Waiting`；会话行显示状态和时长；悬停显示完整标题、最新步骤和结束原因 | 2.7 | `tests/test_web_sessions.py`、`tests/test_ui_redesign.py` |
| 同一套状态词用于左栏、中栏标题、工具卡片、悬停和结束行 | 2.5、2.7 | `tests/test_ui_redesign.py` |
| TUI 对齐状态词，不改成三栏或卡通 | 2.8 | `tests/test_tui.py` |
| CLI 只改结束用语，不改布局和过程输出 | 2.8 | CLI `--once`、`tests/test_repl.py` |
| 审批种类保持；命令审批没有 Edit 正文 | 3.1 | `tests/test_web_decisions.py` |
| `ask` 下写文件、批量改文件和未放行命令仍要审批；`yes`、白名单、已记住 allow、Hook 拒绝不弹窗 | 3.2 | `tests/test_web_decisions.py`、`tests/test_hooks.py` |
| `read`、plan-only、deny、黑名单和路径沙箱继续有效 | 3.3 | `tests/test_plan_only.py`、`tests/test_permission_alignment.py`、`tests/test_web_tree.py` |
| 审批时右栏先按文件展示 Diff 和原因；中栏只留决策按钮 | 3.4、3.5 | `tests/test_web_decisions.py`、`tests/test_ui_redesign.py` |
| 原因优先工具摘要，否则用用户请求短摘录，不编造 | 3.5 | `tests/test_ui_redesign.py` |
| 会话变更可按新增、修改、删除分组，并能展开 Diff | 3.6 | `tests/test_web_decisions.py` 或会话变更接口测试 |
| 按文件审阅；不做 hunk 级接受 | 3.7 | `tests/test_web_decisions.py` |
| Edit 在右栏改正文；确认前不落盘；确认后写入修改后正文 | 3.7 | `tests/test_web_decisions.py` |
| 网页审批按钮延迟 200ms；TUI 不加延迟 | 3.8 | `tests/test_ui_redesign.py`、`tests/test_tui.py` |
| TUI 审批条留在底部；摘要先给路径、`+/-` 和原因 | 3.8 | `tests/test_tui.py` |
| 审批等待可取消；取消后 `Stopped` 且写入不落盘 | 3.9 | `tests/test_web_decisions.py` |
| 左栏列出会话、子 Agent 和队员；空节点不显示 | 4.1 | `tests/test_ui_redesign.py`、`tests/test_teams.py` |
| 普通子 Agent 和队员可区分 | 4.1 | `tests/test_ui_redesign.py` |
| 选中普通子 Agent 后中栏仍是主会话，右栏看状态、摘要和结果 | 4.2 | `tests/test_ui_redesign.py` |
| 选中队员后中栏只读；不能从该视图发消息 | 4.3 | `tests/test_ui_redesign.py` |
| 选中队员后右栏只读查看 Worktree 路径、分支、改动和文件 | 4.4 | `tests/test_ui_redesign.py`、`tests/test_teams.py` |
| 网页不能保存队员 Worktree；主仓库文件仍可保存 | 4.4、4.6 | `tests/test_ui_redesign.py`、`tests/test_web_tree.py` |
| `/api/tree` 仍列主仓库，不切到队员 Worktree | 4.5 | `tests/test_web_tree.py` |
| 子 Agent、团队、transcript 和 Worktree 只读入口不能逃出对应根 | 4.6 | `tests/test_ui_redesign.py` |
| 查看队员或子 Agent 不取消或替换当前 Lead 回合 | 4.2、4.3、4.6 | `tests/test_ui_redesign.py` |
| 进程重启后不恢复上次活动团队 | 4.7 | `tests/test_teams.py`、`tests/test_ui_redesign.py` |
| README 和 design 说明新三栏职责 | 4.8 | 文档检查 |
| CLI、TUI、网页同类结果；图路径和 loop 路径工具语义不变 | 4.8、4.9 | `tests/test_web_commands.py`、`tests/test_tui.py`、CLI `discover-team` |
| 历史规格验收记录不回写 | 1.2、4.8 | 历史规格正文检查 |
| 旧能力回归 | 4.9 | 全量 pytest、`npm run build` |
