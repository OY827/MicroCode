# 任务 01 证明 - Hook 模块、配置加载和 `/hooks`

## 任务摘要

本任务把 Hook 收进独立模块 `microcode/hooks/`，拆出事件、模型、条件、执行器、加载和引擎。配置从用户级 `$MICROCODE_HOME/hooks.yaml`（未设置时用 `~/.microcode/hooks.yaml`）、项目级 `.microcode/hooks.yaml` 和本地级 `.microcode/hooks.local.yaml` 追加合并。同名 `id` 由后加载的文件覆盖。缺少必填字段、非法事件、`reject` / `async` 互斥或条件混用的规则会被跳过，同文件其他合法规则继续加载。`.gitignore` 放行 `.microcode/hooks.yaml`。内置写文件工具不能改写项目 Hook 配置。`/hooks` 和 `/hooks reload` 使用规格写明的固定措辞。

## 本任务证明了什么

- 三层规则同时生效。同名 `id` 时本地级覆盖项目级，项目级覆盖用户级。设置 `MICROCODE_HOME` 时用户文件走 `$MICROCODE_HOME/hooks.yaml`。
- 缺少 `id`、非法事件、`reject` 用在非 `pre_tool_use`、`async` 用在 `pre_tool_use`、`&&` 与 `||` 混用的规则被跳过，同文件其他合法规则仍加载。
- `/hooks` 列出已加载规则和跳过原因。没有规则时输出 `No hooks. Add .microcode/hooks.yaml`。用法错误时输出 `Usage: /hooks  |  /hooks reload`。`/hooks reload` 后新增规则出现在列表中。`/help` 含 `List, inspect, or reload hooks`。
- 内置写文件工具不能改写项目 `hooks.yaml` 或 `hooks.local.yaml`。

## 证据摘要

- `pytest tests/test_hooks.py -q`：21 passed。
- `pytest tests/test_hooks.py tests/test_web_commands.py -q`：38 passed。
- 全量 `pytest -q`：749 passed。

## 证据：三层合并、坏规则跳过、`/hooks` 和禁写配置

**证明内容：** 新增 `tests/test_hooks.py`，覆盖任务 1.0 的三层合并、校验跳过、`/hooks` 固定措辞和 Hook 配置禁写。

**为何重要：** 用户要能把规则写进约定文件并看到当前生效项。坏规则不能拖垮其余 Hook，模型也不能改写拦截配置。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_hooks.py -q
```

**结果摘要：** 21 个测试全部通过。三层合并、跳过原因、`/hooks` 列表和 reload、以及禁写 `hooks.yaml` / `hooks.local.yaml` 均通过。测试使用临时目录和 `MICROCODE_HOME`，没有读取真实用户主目录。

```text
.....................                                                    [100%]
21 passed in 5.83s
```
