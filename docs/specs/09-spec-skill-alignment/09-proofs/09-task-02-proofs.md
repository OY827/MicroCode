# 任务 02 证明 - 目录注入、`load_skill`、激活状态和 `/skills`

## 任务摘要

本任务把系统提示词、`load_skill`、激活状态和 `/skills` 接到新的 Skill 加载结果上。系统提示词继续只注入名称和说明，并提示先调用 `load_skill`。目录包含项目级和用户级 Skill，同名时保留项目级。`load_skill` 仍用原工具名和返回格式，只读、不走写文件或跑命令审批；调用时从磁盘重读，返回原文，不做 `$ARGUMENTS` 替换。成功后记录激活。未知名称会列出当前可用 Skill。`/skills` 继续列出磁盘 Skill，有激活时增加「已激活」一段。`/skills info` 和 `/skills reload` 保持原语义。压缩恢复继续带回 `load_skill` 加载过的 Skill。内置写文件工具仍不能改写项目 `.microcode/skills/`。

## 本任务证明了什么

- 系统提示词包含项目级和用户级 Skill 的名称与说明，并提示 `load_skill`。同名时只出现项目级说明。
- `load_skill` 返回原文，正文里的 `$ARGUMENTS` 保持原样。调用时不弹出审批。
- 未知名称时列出当前可用 Skill。
- 成功加载后，`/skills` 出现「已激活」。
- `/skills`、`/skills info`、`/skills reload` 仍可用。`reload` 后新增的 Skill 出现在列表和命令表中。
- 压缩恢复块包含通过 `load_skill` 激活过的 Skill 正文。
- 内置写文件工具仍不能改写项目 `.microcode/skills/`。

## 证据摘要

- `pytest tests/test_skills.py -q`：18 passed。
- `pytest tests/test_context_alignment.py tests/test_permission_alignment.py -q`：51 passed。
- 任务 2.8 相关套件合计：69 passed。
- 全量 `pytest -q`：707 passed。

## 证据：目录、`load_skill`、激活和 `/skills`

**证明内容：** 更新 `tests/test_skills.py`，覆盖任务 2.0 的目录注入、原文返回、未知名称列表、激活列表和 reload 后的命令表。

**为何重要：** 这是任务 2.0 的主证明。用户和模型都要能看到两级目录，按需加载原文，并在 `/skills` 里看到已激活 Skill。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_skills.py -q
```

**结果摘要：** 18 个测试全部通过。

```text
..................                                                       [100%]
18 passed in 1.52s
```

## 证据：压缩恢复和技能目录禁写

**证明内容：** 压缩恢复测试改为用真实 `load_skill` 输出构造会话，恢复块包含该 Skill 正文。权限测试继续验证项目 `.microcode/skills/` 禁写。

**为何重要：** 任务 2.5 和 2.6 要求压缩恢复和禁写这两条旧能力在新加载路径上仍然成立。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_context_alignment.py tests/test_permission_alignment.py -q
```

**结果摘要：** 51 个测试全部通过。

```text
...................................................                      [100%]
51 passed in 4.46s
```

## 证据：全量回归

**证明内容：** 全量 pytest 确认目录注入、激活状态和 `/skills` 改动没有打断现有回归。

**为何重要：** `load_skill`、系统提示词、`/skills` 和压缩恢复都被这次改动碰到，需要确认旧路径还在。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 707 个测试全部通过。

```text
707 passed in 151.61s (0:02:31)
```

## 未纳入本任务的部分

- `inline` 分发、`$ARGUMENTS` 替换和配对工具结果留给任务 3.0。
- 通过 `/<name>` 激活后的压缩恢复留给任务 3.0 和 4.0。
- `fork`、plan-only 只读、三端和双引擎接入留给任务 4.0。
- `/<name>` 目前仍按规格 08 注册为 `PROMPT` 命令。

任务 2.0 已经可演示：系统提示词能列出项目级和用户级 Skill，`load_skill` 返回原文并在未知名称时列出可用项，成功后 `/skills` 显示「已激活」，压缩后也能带回该 Skill。按 Task Mode，本次停在这里。下一步等继续实现任务 3.0。
