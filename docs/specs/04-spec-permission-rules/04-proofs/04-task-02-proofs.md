# 任务 02 证明 - 分层 YAML 规则决定 allow 和 deny

## 任务摘要

本任务把记住的放行从精确 JSON 字符串改成四层规则：本地 YAML、会话 JSON、项目 YAML、用户 YAML。规则写成 `工具名(模式)`，支持 allow / deny 和 glob。某一层给出结论后不再看更低层；同一层 deny 盖过 allow。无效 YAML 失败关闭。旧 `permissions.json` 会迁入本地 YAML。`/permissions` 能列出四层。

## 本任务证明了什么

- 本地 allow 盖过会话、项目和用户 deny。
- 本地未命中时，会话 deny 盖过项目 allow。
- 同一层同时有匹配的 allow 和 deny 时，结果为 deny。
- 无效 YAML 和 Python 对象标签使该次写入失败，文件没有被创建。
- 旧 JSON 中的命令迁入本地 YAML 后，下一次相同命令不再询问。
- CLI `/permissions` 列出本地、会话、项目、用户四层路径。
- `*` 能匹配 `/`，`Bash(...)` 不被接受。

## 证据摘要

- `precedence` 通过 2 个测试。
- `same_layer_deny` 通过 1 个测试。
- `invalid_yaml` 通过 2 个测试。
- `migrate_json` 通过 1 个测试。
- 任务 2.9 规定套件 35 个测试通过。
- CLI `/permissions` 输出了四层路径和对应规则。

## 证据：本地级最高

**证明内容：** 本地 allow 盖过更低层 deny；本地未命中时会话 deny 盖过项目 allow。

**为何重要：** 这是任务 2.0 的优先级要求。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k precedence -q
```

**结果摘要：** 2 个优先级测试通过。

```text
..                                                                       [100%]
2 passed, 7 deselected in 0.96s
```

## 证据：同层 deny 盖过 allow

**证明内容：** 同一层里匹配的 deny 盖过 allow。

**为何重要：** 规格要求同层先看 deny。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k same_layer_deny -q
```

**结果摘要：** 该用例通过。

```text
.                                                                        [100%]
1 passed, 8 deselected in 0.91s
```

## 证据：无效 YAML 失败关闭

**证明内容：** 无效 YAML 和 Python 对象标签使该次工具调用失败，并且没有写入文件。

**为何重要：** 规则文件可能来自仓库，不能把坏文件当成没有拒绝。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k invalid_yaml -q
```

**结果摘要：** 2 个失败关闭测试通过。

```text
..                                                                       [100%]
2 passed, 7 deselected in 1.22s
```

## 证据：旧 JSON 迁移

**证明内容：** 旧 `permissions.json` 里的命令迁入本地 YAML 后，下一次相同命令不再询问。

**为何重要：** 已有工作区不能因为改成 YAML 就丢掉记住的放行。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py -k migrate_json -q
```

**结果摘要：** 迁移用例通过。

```text
.                                                                        [100%]
1 passed, 8 deselected in 0.96s
```

## 证据：CLI 列出四层规则

**证明内容：** `/permissions` 能列出本地、会话、项目、用户四层路径。

**为何重要：** 用户需要看见规则来自哪一层，以及项目级和用户级是手改文件。

**命令：**

```powershell
$env:MICROCODE_HOME = "<temp>\user-home"
.\.venv\Scripts\microcode.exe --cwd <temp> --mock --once --no-tui "/permissions"
```

**结果摘要：** 输出包含四层路径。本地有 `run_command(git *)`，项目层有 `deny: write_file(.env)`，用户层有 `run_command(pytest *)`，会话层打印“无规则”。

```text
local: C:\Users\83596\AppData\Local\Temp\microcode-perm-cli\.microcode\permissions.local.yaml
  run_command(git *)
session: C:\Users\83596\AppData\Local\Temp\microcode-perm-cli\.microcode\sessions\20261223-123753.json
  无规则
project (hand-edited): C:\Users\83596\AppData\Local\Temp\microcode-perm-cli\.microcode\permissions.yaml
  deny: write_file(.env)
user (hand-edited): C:\Users\83596\AppData\Local\Temp\microcode-perm-cli\user-home\permissions.yaml
  run_command(pytest *)
```

## 证据：任务 2.9 回归套件

**证明内容：** 新规则测试和现有权限、REPL 回归一起通过。

**为何重要：** 确认 YAML 分层没有带偏现有审批和本地命令。

**命令：**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_permission_rules.py tests/test_permissions.py tests/test_repl.py -q
```

**结果摘要：** 35 个测试全部通过。

```text
...................................                                      [100%]
35 passed in 2.78s
```

## 审阅结论

任务 2.0 的四层 YAML 规则已经生效。本地级最高，同层 deny 优先，坏文件失败关闭，旧 JSON 能迁移，CLI 能查看四层。
