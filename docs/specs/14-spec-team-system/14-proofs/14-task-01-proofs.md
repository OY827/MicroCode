# 任务 01 证明 - 团队模块、目录和生命周期工具

## 任务摘要

本任务新增 `microcode/teams/`，把团队配置、空任务表、邮箱和 transcript 目录落到当前工作区 `.microcode/teams/<team>/`。主会话始终注册 `TeamCreate` 和 `TeamDelete`，这两个工具不走延迟加载。没有活动团队时，工具表不出现 `SendMessage`。同一会话不能再建第二个团队；磁盘上留下的同名目录会让新团队名追加数字后缀，并且不会被恢复成活动团队。

`TeamDelete` 在没有活动团队、名字不一致、队员仍活跃，或空闲队员 Worktree 仍有改动时失败。只有 `discard=true` 才删除这些 Worktree 和团队目录。非 Git 目录仍可建团队。

## 本任务证明了什么

- `TeamCreate` 后出现 `config.json`、`tasks.json`、`mailbox/`、`transcripts/`。
- 同一会话再次 `TeamCreate` 失败，并说明已有活动团队。
- 重置管理器后，旧目录仍在，再次同名创建得到 `crew2`，旧目录不会自动变成活动团队。
- 没有活动团队、名字不一致、队员仍活跃时，`TeamDelete` 失败。
- 空闲队员的 Worktree 有改动时，默认删除失败并返回保留路径；`discard=true` 后目录和 Worktree 都被删除。
- 非 Git 临时目录可以建团队；非法团队名失败，工作区外不出现新目录。
- 主会话工具表含 `TeamCreate` 和 `TeamDelete`，不含 `SendMessage`，也不把这两个工具放进延迟加载。

## 证据摘要

- `pytest tests/test_teams.py -q`：6 passed。
- `pytest tests/test_teams.py tests/test_tool_contract.py -q`：13 passed。
- 临时目录里直接调用 `TeamCreate`，返回 `team_name=crew`，目录下列出四个约定条目；工具表可见性符合规格。
- 本任务不提交。工作区里规格 13 的未提交改动保持原样。

## 证据：任务 1.0 测试套件

**证明内容：** 建团队目录、二次创建失败、同名后缀、删除保护、`discard`、非 Git 建团队、非法名字和工具表可见性。

**为何重要：** 这是任务 1.0 列出的全部自动化证明。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_teams.py -q --tb=short
```

**结果摘要：** 6 个测试全部通过。测试使用临时目录；涉及 Worktree 的用例使用临时 Git 仓库和本地 `user.name` / `user.email`。没有调用真实模型。

```text
......                                                                   [100%]
6 passed in 4.19s
```

## 证据：工具表回归

**证明内容：** 主会话工具表加入 `TeamCreate` 和 `TeamDelete` 后，内置工具名集合仍然完整。

**为何重要：** 生命周期工具必须始终可见，同时不能把现有内置工具挤掉。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_teams.py tests/test_tool_contract.py -q --tb=short
```

**结果摘要：** 13 个测试全部通过。

```text
.............                                                            [100%]
13 passed in 5.59s
```

## 证据：临时目录中的 `TeamCreate`

**证明内容：** 不经过 pytest 夹具时，一次真实工具调用也能写出约定目录，并且当前工具表含生命周期工具、不含 `SendMessage`。

**为何重要：** 审阅者可以独立看到目录条目和工具可见性，而不只依赖测试函数名。

**命令：**

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; from tempfile import TemporaryDirectory; from microcode.tools import create_default_tool_registry; from microcode.tools.registry import ToolContext; from microcode.teams.manager import reset_team_managers; reset_team_managers(); td=TemporaryDirectory(); p=Path(td.name); tools=create_default_tool_registry(str(p)); ctx=ToolContext(cwd=str(p), control_cwd=str(p)); r=tools.execute('TeamCreate', {'team_name':'crew'}, ctx); print(r.ok, r.output); root=p/'.microcode'/'teams'/'crew'; print(sorted(x.name for x in root.iterdir())); names=sorted(t.name for t in tools.list()); print('TeamCreate' in names, 'TeamDelete' in names, 'SendMessage' in names); td.cleanup()"
```

**结果摘要：** 调用成功。团队目录含 `config.json`、`mailbox`、`tasks.json`、`transcripts`。工具表含 `TeamCreate` 和 `TeamDelete`，不含 `SendMessage`。临时路径已脱敏为命令本身，输出里的路径是本机临时目录。

```text
True {"team_name": "crew", "lead_id": "lead", "config_path": "C:\\Users\\83596\\AppData\\Local\\Temp\\tmpzjijljrg\\.microcode\\teams\\crew\\config.json", "backend_type": "in-process"}
['config.json', 'mailbox', 'tasks.json', 'transcripts']
True True False
```

## Reviewer Conclusion

任务 1.0 已经能创建和删除团队，并把约定文件写到 `.microcode/teams/<team>/`。删除保护、`discard`、同名后缀和工具表可见性都有测试和一次直接调用作为证据。共享任务语义、`SendMessage` 和队员 spawn 留给后续父任务。
