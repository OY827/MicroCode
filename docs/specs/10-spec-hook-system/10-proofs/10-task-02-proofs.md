# 任务 02 证明 - 条件、模板、引擎和 `prompt` 注入

## 任务摘要

本任务让事件触发后先按条件过滤，再执行动作。条件支持 `tool`、`event`、`args.xxx`、`command`，运算符为 `==`、`!=`、`=~`、`~=`。glob 支持 `**`，路径比较前把 `\` 归一成 `/`。模板替换 `$EVENT`、`$TOOL_NAME`、`$FILE_PATH`、`$MESSAGE`、`$ERROR`、`$TOOL_ARGS.xxx`、`$COMMAND`，缺失变量变成空字符串。`prompt` 动作进入提示队列，下一次 `model.next` 前以 `<hook-notification>` 追加到 system prompt，不新增 `role=system` 消息，也不写入会话历史。会话级 `once` 写入 session。Hook 失败只记执行记录，不中断回合。

## 本任务证明了什么

- `tool == "write_file" && args.path ~= "*.py"` 只在对应工具和路径上匹配。`args.path ~= "vendor/**"` 能匹配子目录，Windows 反斜杠路径也能匹配。
- 模板把 `$TOOL_NAME`、`$FILE_PATH`、`$TOOL_ARGS.command` 替换成实际值。缺失的 `$MESSAGE` 变成空字符串。
- `session_start` 的 `prompt` 出现在随后一次模型调用的 system prompt 中，会话消息列表里没有这条提示。
- 同一会话内 `once: true` 的 `session_start` 只生效一次。保存并恢复该会话后仍不再生效。新会话后可以再生效。
- 一条 Hook 动作失败后，主回合仍继续。打开 tape 时，`.microcode/turns.jsonl` 能按该 `id` 看到失败记录。

## 证据摘要

- `pytest tests/test_hooks.py -q`：21 passed。
- 全量 `pytest -q`：749 passed。

## 证据：条件匹配、提示注入、`once` 和失败记录

**证明内容：** 扩展 `tests/test_hooks.py`，覆盖条件、glob、Windows 路径、模板、`session_start` 注入、会话级 `once`，以及失败 Hook 的 tape 记录。

**为何重要：** 提示必须进入下一步模型调用，但不能污染对话历史。`once` 必须跟着会话走，失败也不能把回合打崩。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_hooks.py -q
```

**结果摘要：** 条件、模板、`prompt` 注入和 tape 失败记录测试通过。恢复同一会话后，`once` 的 `session_start` 提示不再注入。

```text
.....................                                                    [100%]
21 passed in 5.83s
```
