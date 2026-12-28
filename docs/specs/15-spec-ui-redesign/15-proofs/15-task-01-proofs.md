# 任务 01 证明 - 重排网页三栏、拖动宽度和卡通外观

## 任务摘要

本任务把网页三栏从“左文件树、中打开文件、右对话”改成“左导航、中对话、右结果”。三栏 class 改为 `nav-pane`、`chat-pane`、`result-pane`，不再把 `tree-pane`、`editor-pane` 当作布局标识。会话列表改为显示由首条用户消息生成的短标题，没有用户消息时回退为会话 id。主仓库文件改在右栏打开、编辑和保存，保存接口同时拒绝路径逃逸和写入 `.env`。

网页整体改成浅色卡通工作台：奶油底、圆角卡片、厚描边、软阴影和高饱和点缀色，代码与 Diff 保持等宽。左右分隔条可拖动，宽度记在浏览器 `localStorage`，双击恢复默认。视口窄于 900px 时三栏收成 Nav / Chat / Result 三页切换。`#root` 不再限制成 1126px 居中窄栏。

## 本任务证明了什么

- 网页源码包含 `nav-pane`、`chat-pane`、`result-pane`，不含 `tree-pane`、`editor-pane`；`tests/test_mcp_alignment.py` 的三栏断言已改到新名字。
- `public_session()` 新增 `title`：取首条用户消息去空白后截到 40 个字符，没有用户消息时回退为会话 id。
- 会话列表渲染 `s.title || s.id`，左栏还显示当前工作区路径。
- 文件编辑器在右栏 `result-pane` 内；左栏点文件后右栏打开该文件，未保存切换仍先确认。`/api/tree` 和 `/api/file` 仍绑定主仓库。
- `/api/file` 保存拒绝路径逃逸，并拒绝写入 `.env`，目标文件不被改写；会话文件保存入口同样处理。
- 左右分隔条都有拖动处理、最小宽度约束、`localStorage` 持久化、双击恢复默认；宽度只写浏览器本地，不写会话文件。
- 视口窄于 900px 时显示 Nav / Chat / Result 切换，仍能分别到达导航、对话和结果。
- 卡通外观只用现有 CSS 和 `react` / `react-dom` 依赖；`web/package.json` 没有新增依赖。
- 中栏保留斜杠补全、plan-only、会话删除、Background 按钮和 `ask_required` 回答与等待中取消。

## 证据摘要

- `pytest tests/test_ui_redesign.py tests/test_web_sessions.py tests/test_web_tree.py tests/test_mcp_alignment.py -q`：40 passed。
- `pytest tests/test_web_commands.py tests/test_web_decisions.py tests/test_web_turns.py -q`：38 passed。
- `web` 下 `npm run build` 成功；`npm run lint` 只有既有的 `ActivityBlock` effect 警告，本任务没有新增错误。
- 浏览器核对：宽度 891px 时进入窄屏布局，Nav / Chat / Result 可切换；Nav 页显示工作区 `D:\Projects\MicroCode` 和短标题会话列表；点 `README.md` 后在 Result 页打开，编辑器标题为 `README.md`。视口 1280px 时三栏宽度实测 280 / 600 / 360px，两个分隔条存在，`localStorage["microcode.paneWidths"]` 为 `{"nav":280,"result":360}`。
- 未完成项：拖动分隔条、刷新保持和双击恢复默认的鼠标交互核对，因本窗口 computer use 后续不可用而没有做完浏览器点击拖动测试。对应代码路径由 `tests/test_ui_redesign.py` 的源码断言覆盖（持久化键、默认与最小宽度、双击复位、窄屏切换）；建议验证阶段在浏览器里再点一次拖动、刷新和双击。
- 本任务不提交。

## 证据：任务 1.0 测试套件

**证明内容：** 新三栏 class、会话短标题、右栏文件编辑器、拖动宽度与窄屏切换、卡通外观与依赖约束、主仓库文件保存与 `.env` 拒绝。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_ui_redesign.py tests/test_web_sessions.py tests/test_web_tree.py tests/test_mcp_alignment.py -q --tb=short
```

**结果摘要：** 40 个测试全部通过。测试使用临时目录、`--mock` 和源码断言，不联网、不调用真实模型。

```text
........................................                                 [100%]
40 passed in 23.83s
```

## 证据：相关网页回归

**证明内容：** 斜杠命令补全、审批决策、流式回合和取消在重排后继续通过。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_commands.py tests/test_web_decisions.py tests/test_web_turns.py -q --tb=short
```

**结果摘要：** 38 个测试全部通过。

```text
......................................                                   [100%]
38 passed in 17.30s
```

## 证据：网页构建

**证明内容：** 新版三栏、拖动和卡通样式可以构建出静态资源，前端依赖没有增加。

**命令：**

```powershell
cd web
npm run build
```

**结果摘要：** Vite 构建成功，生成 `dist/index.html`、CSS 和 JS 资源。`web/package.json` 的 `dependencies` 仍只有 `react` 和 `react-dom`。

```text
✓ 17 modules transformed.
dist/index.html                   0.45 kB │ gzip:  0.29 kB
dist/assets/index-0YfURaXo.css   10.40 kB │ gzip:  2.70 kB
dist/assets/index-dn1vIr6G.js   240.67 kB │ gzip: 74.53 kB
✓ built in 230ms
```

## 证据：浏览器核对

**证明内容：** 浏览器打开 `http://127.0.0.1:8765/`（mock 服务）后，三栏 class、默认宽度、工作区标签、会话短标题、窄屏切换和右栏打开文件符合预期。

**结果摘要：**

- 视口 1280px：`.nav-pane` 280px、`.chat-pane` 600px、`.result-pane` 360px；页面有两个 `.splitter`；`localStorage` 为 `{"nav":280,"result":360}`。
- 视口 891px：窄屏切换按钮 `Nav` / `Chat` / `Result` 出现；点 `Nav` 后左栏显示工作区路径和会话短标题（如 `列出 microcode 目录`、`list the workspace`，无用户消息的会话显示 id）。
- 点 `README.md` 后，右栏编辑器标题为 `README.md`，内容已加载；窄屏下自动切到 Result 页。
- 已删除验证时临时创建的 `.temp/ui-proof.md`，并停止 mock 网页服务。
