# 任务 01 证明 - Skill 模块、定义格式和两级加载

## 任务摘要

本任务把 Skill 收进独立模块 `microcode/skills/`。`SkillDef` 保存名称、说明、正文、模式、模型、上下文、来源路径和目录标记。加载器扫描项目 `.microcode/skills/` 和用户级 `$MICROCODE_HOME/skills/` 或 `~/.microcode/skills/`，同名时保留项目级。支持 `skill.yaml` + `prompt.md`、带 frontmatter 的 `SKILL.md`，以及 Skill 目录下带 frontmatter 的单个 `.md`。缺少 frontmatter、非法名称或解析失败的 Skill 会被跳过并提示。非法 `mode` 回退 `inline`，非法 `context` 回退 `full`。正文超过 32,000 字符会截断。按名称获取时重读磁盘；重读失败时返回上一次成功版本。`microcode/workspace/skills.py` 留作兼容入口。

## 本任务证明了什么

- 项目级同名 Skill 覆盖用户级。设置 `MICROCODE_HOME` 时，用户目录走 `$MICROCODE_HOME/skills/`。
- `skill.yaml` + `prompt.md`、带 frontmatter 的 `SKILL.md`、带 frontmatter 的单个 `.md` 都能加载。缺少 frontmatter 的 `SKILL.md` 或单个 `.md` 被跳过。
- 工作区根目录的 `README.md` 不会被当成 Skill。仓库根目录扫描结果里也没有 `readme`。
- 非法名称被跳过。非法 `mode` 回退为 `inline`。`model` 会被解析并保存。
- 一个坏 Skill 不影响其他 Skill 加载。正文超过 32,000 字符会被截断。
- 修改 Skill 正文后再次按名称获取，得到新内容。随后把文件改坏，仍返回上一次成功版本。
- 目录型 Skill 标记 `is_directory`，`references/` 不会拼进 SOP。

## 证据摘要

- `pytest tests/test_skills.py -q`：14 passed。
- 相关回归 `pytest tests/test_skills.py tests/test_command_skills.py tests/test_web_commands.py tests/test_context_alignment.py tests/test_permission_alignment.py -q`：81 passed。
- 全量 `pytest -q`：702 passed。

## 证据：两级加载、三种格式、跳过规则和热重载

**证明内容：** 更新 `tests/test_skills.py`，覆盖任务 1.0 的全部证明项。现有会加载 Skill 的测试样例补上 frontmatter。权限禁写样例仍使用原来的 `# demo\n`，因为它只验证目录禁写，不走加载。

**为何重要：** 这是任务 1.0 的主证明。新模块必须按规格加载，旧入口也要继续给 `load_skill`、系统提示词和 `/skills` 用。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_skills.py -q
```

**结果摘要：** 14 个测试全部通过。

```text
..............                                                           [100%]
14 passed in 1.30s
```

## 证据：相关回归

**证明内容：** 现有 Skill 命令、网页命令列表、压缩提示词注入和技能目录禁写测试继续通过。

**为何重要：** 任务 1.0 改了加载入口，并给会加载 Skill 的测试补了 frontmatter。需要确认这些旧路径没有被打断。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_skills.py tests/test_command_skills.py tests/test_web_commands.py tests/test_context_alignment.py tests/test_permission_alignment.py -q
```

**结果摘要：** 81 个测试全部通过。

```text
........................................................................ [ 88%]
.........                                                                [100%]
81 passed in 7.52s
```

## 证据：全量回归

**证明内容：** 全量 pytest 确认加载入口改动没有打断现有回归。

**为何重要：** `load_skill`、系统提示词、`/skills` 和 Skill 命令仍走兼容入口。全量测试能核对旧路径还在。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**结果摘要：** 702 个测试全部通过。

```text
702 passed in 195.36s (0:03:15)
```

## 未纳入本任务的部分

- 系统提示词两级目录、`load_skill` 未知名称列表、激活状态和 `/skills`「已激活」留给任务 2.0。
- `inline` 分发、`$ARGUMENTS` 和配对工具结果留给任务 3.0。
- `fork`、plan-only 只读、三端和双引擎接入留给任务 4.0。
- `/<name>` 目前仍按规格 08 注册为 `PROMPT` 命令。任务 3.0 再改分发。

任务 1.0 已经可演示：可以按两级目录和三种格式加载 Skill，坏文件会被跳过，改完文件后按名称能拿到新内容，文件改坏时仍能回到上一次成功版本。按 Task Mode，本次停在这里。下一步等继续实现任务 2.0。
