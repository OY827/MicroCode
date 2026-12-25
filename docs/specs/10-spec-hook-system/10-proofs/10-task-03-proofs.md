# 任务 03 证明 - 工具拦截、权限顺序和事后动作

## 任务摘要

本任务让 loop 路径、图路径、工具快捷方式和子 Agent 都走共用的 `invoke_tool()`。一次工具调用先处理未知工具、plan-only 和只读模式，再处理权限 deny，然后才跑 `pre_tool_use`。`reject: true` 时先跑完该条动作，把固定拒绝措辞返回给模型和用户，工具本身不执行。Hook 未拒绝时，写文件和跑命令仍走现有审批。成功写文件后触发 `post_tool_use` 和 `file_change`；失败写文件只触发 `post_tool_use`。`command` 动作支持超时和 shell 引用。`http` 动作用可替换请求函数证明。`async` 规则在后台执行。

## 本任务证明了什么

- `pre_tool_use` 且 `reject: true` 时，匹配的 `write_file` 不落盘，模型收到的工具结果含 `Hook 'no-vendor' rejected write_file: ...`。
- 同一调用若已被权限 deny 或 plan-only 拦住，不再执行该次 `pre_tool_use` 拒绝动作，文件仍不被改。
- Hook 未拒绝时，写文件仍走现有审批。用户拒绝后文件不被改。
- 图路径和 loop 路径对同一条拒绝规则都不落盘，并返回同类错误结果。
- `write_file` 成功后触发 `post_tool_use` 和 `file_change`；失败的写文件触发 `post_tool_use`，但不触发 `file_change`。
- `command` 动作超时后主回合继续。带空格的 `$FILE_PATH` 不会被拆成额外命令。
- CLI `--mock --once --yes` 拒绝 `vendor/**` 写入后，文件不存在，输出含拒绝原因。

## 证据摘要

- `pytest tests/test_hooks.py -q`：21 passed。
- CLI 拒绝证明：退出码 0，`vendor/a.py` 不存在，输出含 `Hook 'no-vendor' rejected write_file: vendor is frozen`。
- 全量 `pytest -q`：749 passed。

## 证据：拒绝、权限顺序、双引擎和事后动作

**证明内容：** 用脚本模型覆盖拒绝、deny / plan-only 优先、审批保留、`post_tool_use` / `file_change`、超时和路径引用。图路径和 loop 路径分别跑同一条拒绝规则。

**为何重要：** Hook 只能追加拒绝，不能绕过已有 deny、plan-only 或用户点 No。两条执行引擎必须给出同类结果。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_hooks.py -q
```

**结果摘要：** 拒绝后文件不落盘，工具结果含固定措辞。deny 和 plan-only 已拦截时，标记文件没有被 `pre_tool_use` 写出。

## 证据：CLI `--mock --once` 拒绝 `vendor/**`

**证明内容：** 临时工作区放入拒绝 `vendor/**` 写入的 Hook，再用 `--mock --once --yes --no-tui` 执行 `/write vendor/a.py::nope`。`--mock` 下这条写入走工具快捷方式，但仍经过同一套 `invoke_tool()`。脚本模型的工具调用拒绝由 pytest 覆盖。

**为何重要：** 规格要求命令行演示拒绝后文件不存在，输出能看到原因。

**命令：**

```powershell
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --yes --no-tui "/write vendor/a.py::nope"
```

**结果摘要：** 退出码 0。`vendor/a.py` 不存在。工具结果为 `Hook 'no-vendor' rejected write_file: vendor is frozen`。证明使用临时目录，没有读取 `.env` 密钥。

```text
→ tool write_file {'path': 'vendor/a.py', 'content': 'nope'}
hook no-vendor pre_tool_use [ok] rejected vendor is frozen
← write_file [error]
Hook 'no-vendor' rejected write_file: vendor is frozen
```
