# 任务 03 证明 - 三种权限模式和本次、本会话、始终允许

## 任务摘要

本任务保留 `ask`、`yes`、`read` 三个模式名称和 `/mode` 入口。`read` 拦截写和命令，即使本地 YAML 有 allow。命中 deny 后直接拒绝，`yes` 不能打开 deny。规则没有结论时，询问提供本次、本会话、始终允许和拒绝。本次不落盘，本会话写入当前会话 JSON，始终允许写入 `.microcode/permissions.local.yaml`。CLI 和 TUI 使用 `y` / `s` / `a` / `n`，写文件保留编辑。网页审批面板增加 Session，三栏布局保持不变。用户拒绝后，该次工具失败，本轮继续。

## 本任务证明了什么

- `read` 下本地 allow 仍不能写文件。
- `yes` 跳过未命中 deny 的询问，但本地 deny 仍然失败。
- 本会话放行只在同一会话生效，规则写在会话 JSON，不写本地 YAML。
- 始终允许写入 `permissions.local.yaml`，不写项目级或用户级文件。
- 用户拒绝后模型仍能继续，只读模式仍拦截写入。
- 网页 mock 服务上的审批面板能看到 Yes、Session、Always、Edit、No、Cancel，三栏 `tree-pane`、`editor-pane`、`chat-pane` 保持不变。
- 点击 No 后 `notes.md` 没有被创建。

## 证据摘要

- `read_mode or yes_mode` 通过 2 个测试。
- `session_allow or always_allow` 通过 2 个测试。
- `reject or read_mode` 通过 3 个测试。
- 任务 3.8 规定套件 60 个测试通过。
- `npm run build` 成功。`npm run lint` 仍有一条既有的 `set-state-in-effect` 警告，与本次审批按钮无关。
- 网页审批面板和三栏布局已核对。Grok Build 窗口当时隐藏，截图失败，改用页面文本和按钮列表作为证据。

## 证据：read 拦住 allow，yes 不能打开 deny

**证明内容：** `read` 下本地 allow 仍不能写文件；`yes` 跳过未命中 deny 的询问，但 deny 仍然失败。

**为何重要：** 这是任务 3.0 对三种模式和 deny 优先级的直接检查。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k "read_mode or yes_mode" -q
```

**结果摘要：** 2 个模式测试通过。

```text
..                                                                       [100%]
2 passed, 11 deselected in 1.20s
```

## 证据：本会话和始终允许的落点

**证明内容：** 本会话放行只在同一会话生效；始终允许写入 `permissions.local.yaml`。

**为何重要：** 三种放行必须能区分，临时操作不能变成永久规则。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k "session_allow or always_allow" -q
```

**结果摘要：** 2 个放行落点测试通过。

```text
..                                                                       [100%]
2 passed, 11 deselected in 1.29s
```

## 证据：拒绝后本轮继续，只读仍拦截

**证明内容：** 用户拒绝后模型仍能继续；只读模式仍拦截写入。

**为何重要：** 拒绝是该次工具的失败结果，不能把整轮停掉，也不能让只读被提示放行绕过。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permissions.py -k "reject or read_mode" -q
```

**结果摘要：** 3 个拒绝和只读测试通过。

```text
...                                                                      [100%]
3 passed, 14 deselected in 1.30s
```

## 证据：网页审批面板和三栏布局

**证明内容：** mock 网页审批面板能看到本次、本会话、始终允许和拒绝，三栏布局保持不变。

**为何重要：** 规格要求网页能选择三种放行，并且不改现有三栏。

**命令：**

```powershell
.\.venv\Scripts\python.exe -u -m microcode.server.main --cwd <temp> --mock
```

打开 `http://127.0.0.1:8765`，发送 `/write notes.md::session-proof`。

**结果摘要：** 审批面板标题为 `Approve write?`。按钮为 Yes、Session、Always、Edit、No、Cancel。页面同时存在 `tree-pane`、`editor-pane`、`chat-pane`。点击 No 后审批结束，临时目录里没有 `notes.md`。当时无法截图，因为 Grok Build 窗口处于隐藏或最小化状态。

```text
buttons: Yes, Session, Always, Edit, No, Cancel
panes: tree-pane, editor-pane, chat-pane
text includes: FILES, Open a file, Approve write?
notes.md missing after No
```

## 证据：任务 3.8 回归套件和网页构建

**证明内容：** 新模式测试和现有权限、TUI、网页审批回归一起通过，网页可以构建。

**为何重要：** 确认三种放行没有带偏现有审批界面。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_tui.py tests/test_web_decisions.py -q
```

```powershell
npm run build
```

**结果摘要：** 60 个测试全部通过。Vite 构建成功。

```text
............................................................             [100%]
60 passed in 4.34s
```

```text
vite v8.4.1 building client environment for production...
✓ 17 modules transformed.
dist/index.html                   0.45 kB │ gzip:  0.29 kB
dist/assets/index-DyJeSF7j.css    8.13 kB │ gzip:  2.31 kB
dist/assets/index-mJFPS4vK.js   237.10 kB │ gzip: 73.52 kB
✓ built in 142ms
```

## 审阅结论

任务 3.0 的三种模式和三种放行已经生效。`read` 拦住 allow，`yes` 不能打开 deny，本会话和始终允许分别写入会话 JSON 和本地 YAML，拒绝后本轮继续。网页审批面板能选择 Session，三栏布局保持不变。
