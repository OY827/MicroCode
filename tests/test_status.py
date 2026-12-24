from pathlib import Path

from microcode.memory.store import ProjectMemory
from microcode.model.mock import MockModelAdapter
from microcode.session.permissions import PermissionStore
from microcode.session.store import SessionStore
from microcode.app.status import format_status
from microcode.types import AgentStep
from microcode.model.usage import UsageLedger


def test_status_lists_live_chat_facts(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MICROCODE_HOME", str(tmp_path / "user-home"))
    monkeypatch.delenv("MICROCODE_CONTEXT_WINDOW", raising=False)
    store = SessionStore(tmp_path)
    session = store.create(str(tmp_path), [{"role": "system", "content": "sys"}])
    memory = ProjectMemory(tmp_path)
    memory.append("Use pytest")
    permissions = PermissionStore(tmp_path / "perm.json")
    permissions.allow("write", "notes.txt")
    text = format_status(
        cwd=str(tmp_path),
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hello"},
        ],
        session=session,
        memory=memory,
        permissions=permissions,
        model=MockModelAdapter(),
    )
    assert f"workspace: {tmp_path}" in text
    assert f"session: {session.id}" in text
    assert "offline mock" in text
    assert "you spoke: 1 time(s)" in text
    assert "conversation:" in text
    assert "characters" in text
    assert "tokens:" in text
    assert "200000" in text
    assert "auto compact at 167000" in text
    assert "80000" not in text
    assert "/ 80000" not in text
    assert "memory notes: 1" in text
    assert "1 write path(s)" in text
    assert "permission mode: ask" in text
    assert "can redo: 0 step(s)" in text
    assert "usage:" not in text
    usage = UsageLedger()
    usage.record(
        model="mock",
        usage=None,
        messages=[{"role": "user", "content": "hello"}],
        step=AgentStep(type="assistant", content="ok"),
    )
    with_usage = format_status(
        cwd=str(tmp_path),
        messages=[{"role": "user", "content": "hello"}],
        session=session,
        memory=memory,
        permissions=permissions,
        model=MockModelAdapter(),
        usage=usage,
    )
    assert "usage:" in with_usage
