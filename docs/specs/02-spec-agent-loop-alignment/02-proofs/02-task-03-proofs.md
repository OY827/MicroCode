# 任务 03 证明 - plan-only 开关、写类拦截和计划审批

## 任务摘要

本任务增加与 `/mode read` 分开的 plan-only 开关。开关跟随当前会话。打开后，默认图路径只执行读类工具；写类工具被拦截，工作区不被修改，并提示先关闭 plan-only。回合结束交出有序计划清单和最终规划说明。批准只记录认可，不关闭开关，也不自动写文件。真正改动须先 `/plan off`，再发送继续执行的消息。

## 本任务证明了什么

- `/plan on` 后写类工具被拦截，工作区文件保持原样；读类工具仍可执行。
- plan-only 回合结束后能读到有序计划清单和最终规划说明。模型没有发起写类工具时，清单仍有有序条目。
- 批准计划后 plan-only 仍保持打开，且不会自动开始写操作。
- 拒绝或未明确批准后，plan-only 仍保持打开。
- 计划清单只用于展示和审批，plan-only 打开期间不会拿去执行。
- CLI `/plan`、`/plan on`、`/plan off` 能查看和切换当前会话状态。
- 网页控件能查看和切换当前会话的 plan-only 状态，三栏布局保持不变。
- `/mode read` 的现有含义没有被改掉。

## 证据摘要

- `pytest tests/test_plan_only.py -k intercept` 通过。
- `pytest tests/test_plan_only.py -k plan_list` 通过 2 个测试。
- `pytest tests/test_plan_only.py -k approve` 通过。
- `pytest tests/test_plan_only.py -k continue_after_off` 通过。
- `pytest tests/test_plan_only.py -k reject` 通过。
- 网页 `pytest tests/test_web_commands.py tests/test_web_turns.py -k plan` 通过 2 个测试。
- `pytest tests/test_permissions.py` 通过 16 个测试。
- 任务 3.10 规定套件 72 个测试通过。
- CLI 会话依次输出 `plan-only: off`、`plan-only: on`、`plan-only: off`。
- 网页改动后 `npm run build` 成功。浏览器里 On / Off 能切换当前会话，三栏仍在。

## 证据：写类拦截，读类仍可执行

**证明内容：** plan-only 打开后，写类工具被拦截且工作区文件不被修改，读类工具仍可执行。

**为何重要：** 这是 plan-only 与普通权限模式分开后的核心行为。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plan_only.py -k intercept -q
```

**结果摘要：** 拦截用例通过。

```text
.                                                                        [100%]
1 passed, 5 deselected in 0.89s
```

## 证据：有序计划清单和最终规划说明

**证明内容：** plan-only 回合结束后能读到有序计划清单和最终规划说明；即使模型没有发起写类工具，清单仍有有序条目。同一 `-k plan_list` 也覆盖“清单只用于展示和审批，打开期间不会拿去执行”。

**为何重要：** 用户要先看到计划，再决定是否认可。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plan_only.py -k plan_list -q
```

**结果摘要：** 两个计划清单用例通过。

```text
..                                                                       [100%]
2 passed, 4 deselected in 0.98s
```

## 证据：批准只记录认可

**证明内容：** 批准计划后 plan-only 仍保持打开，且不会自动开始写操作。

**为何重要：** 批准不等于开工。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plan_only.py -k approve -q
```

**结果摘要：** 批准用例通过。

```text
.                                                                        [100%]
1 passed, 5 deselected in 1.24s
```

## 证据：关闭 plan-only 后再继续执行

**证明内容：** 要真正改动时，必须先 `/plan off`，再发送继续执行的消息，写类工具才会重新可用。

**为何重要：** 这是从只规划回到可改工作区的唯一路径。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plan_only.py -k continue_after_off -q
```

**结果摘要：** 关闭后再执行的用例通过。

```text
.                                                                        [100%]
1 passed, 5 deselected in 1.02s
```

## 证据：拒绝或未明确批准

**证明内容：** 拒绝或未明确批准后，plan-only 仍保持打开。

**为何重要：** 没有明确批准时，工作区继续保持只规划。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plan_only.py -k reject -q
```

**结果摘要：** 拒绝用例通过。

```text
.                                                                        [100%]
1 passed, 5 deselected in 0.97s
```

## 证据：CLI 查看和切换 plan-only

**证明内容：** 在默认引擎会话中运行 `/plan`、`/plan on`、`/plan off`，输出能显示当前会话的打开或关闭状态。

**为何重要：** CLI 和 REPL 必须能直接操作这个开关。

**命令：**

```powershell
@"
/plan
/plan on
/plan
/plan off
/exit
"@ | .\.venv\Scripts\microcode.exe --mock --no-tui
```

**结果摘要：** 会话先显示关闭，打开后显示打开，关闭后再次显示关闭。`/exit` 后进程以 1 结束，因为最后一条消息不是 assistant，这是现有 REPL 收口。

```text
config: using mock model
approval: prompt for writes and commands
memory: loaded 365 chars from D:\Projects\MicroCode\.microcode\MEMORY.md
session: 20261223-063223
Interactive session. Type /help or /exit.
session: 20261223-063223
you> plan-only: off
decision: none
you> plan-only: on
you> plan-only: on
decision: none
you> plan-only: off
you> Memory tiers unchanged.
bye
```

## 证据：网页查看和切换 plan-only

**证明内容：** 网页对应控件能查看和切换当前会话的 plan-only 状态。

**为何重要：** 三端都要能操作同一个会话开关。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_web_commands.py tests/test_web_turns.py -k plan -q
```

**结果摘要：** 网页命令和回合里的 plan 用例通过。浏览器打开 `http://127.0.0.1:8765/` 后，新建会话，点 On 显示 `Plan only: on`，点 Off 显示 `Plan only: off`。文件树、编辑区和对话区仍是原来的三栏。

```text
..                                                                       [100%]
2 passed, 14 deselected in 1.45s
```

## 证据：`/mode read` 保持原样

**证明内容：** `/mode read` 的现有含义没有被改掉。

**为何重要：** plan-only 是独立开关，不能重做现有权限链路。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permissions.py -q
```

**结果摘要：** 16 个权限测试通过。

```text
................                                                         [100%]
16 passed in 1.10s
```

## 证据：任务回归套件与网页构建

**证明内容：** 任务 3.10 列出的测试文件通过，网页改动后构建成功。

**为何重要：** 父任务完成要求规定命令通过，且现有会话、REPL、TUI、网页行为不被破坏。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plan_only.py tests/test_permissions.py tests/test_session.py tests/test_repl.py tests/test_tui.py tests/test_web_commands.py tests/test_web_turns.py -q
npm run build
```

**结果摘要：** 规定套件 72 个测试通过。`web/` 下 `npm run build` 成功。

```text
........................................................................ [100%]
72 passed in 3.92s
```

```text
> web@0.0.0 build
> vite build

vite v8.4.1 building client environment for production...
transforming...
✓ 17 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.45 kB │ gzip:  0.29 kB
dist/assets/index-TMrmGF-B.css    8.08 kB │ gzip:  2.30 kB
dist/assets/index-Di7QCxiw.js   236.51 kB │ gzip: 73.43 kB

✓ built in 193ms
```

## 审阅结论

任务 3.0 已经加上独立的 plan-only 开关。打开后默认图路径只跑读类工具，写类被拦截，回合结束交出计划清单。批准和拒绝都不会自动改工作区。`/mode read` 回归仍然通过。
