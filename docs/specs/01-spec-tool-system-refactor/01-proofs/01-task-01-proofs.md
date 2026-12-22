# Task 01 Proofs - Unified Tool contract and registry gate

## Task Summary

This task adds a single Tool contract and makes `ToolRegistry` reject objects that do not satisfy it. Existing LangChain built-in tools still register through a temporary adapter so later conversion work can proceed without breaking the current suite.

## What This Task Proves

- A tool can expose `name`, description, input schema, and `run()` that returns `ToolResult`.
- `ToolResult` still has only `ok` and `output`.
- The registry can register, find, and list tools by name.
- Objects that do not implement the contract are rejected and do not appear in lookup results.
- An unregistered tool name still returns `Unknown tool: <name>`.

## Evidence Summary

- `pytest tests/test_tool_contract.py` passed 5 tests.
- `pytest tests/test_tool_contract.py -k registry` passed 2 tests.
- The unknown-tool proof command passed 3 tests.
- Full `pytest` passed 483 tests.

## Artifact: Tool contract tests

**What it proves:** The new contract tests cover fields, registration, rejection, and unknown names.

**Why it matters:** This is the direct automated check for parent task 1.0.

**Command:**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py -q
```

**Result summary:** All 5 contract tests passed.

```text
.....                                                                    [100%]
5 passed in 0.92s
```

## Artifact: Registry contract tests

**What it proves:** Registry registration, lookup, listing, and rejection of invalid objects.

**Why it matters:** Parent task 1.0 requires the registry to accept only Tool-contract objects.

**Command:**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_tool_contract.py -k registry -q
```

**Result summary:** Both registry tests passed.

```text
..                                                                       [100%]
2 passed, 3 deselected in 0.93s
```

## Artifact: Unknown tool name

**What it proves:** Unregistered tool names still produce an `Unknown tool:` result on the existing loop/graph paths and in the new contract test.

**Why it matters:** Callers must keep the current unknown-tool behavior.

**Command:**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_loop.py tests/test_lc_graph.py tests/test_tool_contract.py -k unknown -q
```

**Result summary:** All 3 selected unknown-tool tests passed.

```text
...                                                                      [100%]
3 passed, 21 deselected in 0.99s
```

## Artifact: Full regression suite

**What it proves:** Adding the contract and registry gate did not break the existing suite.

**Why it matters:** Parent task completion requires the repository test command to pass.

**Command:**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

**Result summary:** The full suite passed.

```text
483 passed in 112.70s (0:01:52)
```

## Reviewer Conclusion

Task 1.0 now has a Tool contract, a registry gate, and passing proof tests. Built-in LangChain tools still register through a temporary adapter until task 2.0 converts them.
