from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Literal

from microcode.session.jobs import JobStore
from microcode.memory.store import ProjectMemory
from microcode.session.permissions import PermissionStore
from microcode.session.store import Session, SessionStore, SessionSummary
from microcode.session.todos import TodoStore
from microcode.tools.registry import ToolRegistry
from microcode.tui.types import TranscriptEntry
from microcode.types import ChatMessage, ModelAdapter
from microcode.model.usage import UsageLedger


class SessionState(str, Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    RESUMING = "RESUMING"


def filtered_resume_sessions(state: "ScreenState") -> list[SessionSummary]:
    query = str(state.resume_query or "").strip()
    if not query:
        return list(state.resume_sessions)
    return [session for session in state.resume_sessions if session.matches(query)]


@dataclass
class PendingPrompt:
    kind: Literal["approve", "ask", "edit"]
    summary: str
    answer: str = ""
    proposed: str = ""


@dataclass
class TuiContext:
    model: ModelAdapter
    tools: ToolRegistry
    messages: list[ChatMessage]
    cwd: str
    session: Session | None = None
    store: SessionStore | None = None
    memory: ProjectMemory | None = None
    system_prompt: str | None = None
    mcp_status: str | None = None
    permissions: PermissionStore | None = None
    todos: TodoStore | None = None
    jobs: JobStore | None = None
    usage: UsageLedger | None = None


@dataclass
class ScreenState:
    input: str = ""
    cursor_offset: int = 0
    transcript: list[TranscriptEntry] = field(default_factory=list)
    transcript_scroll_offset: int = 0
    selected_slash_index: int = 0
    status: str | None = None
    active_tool: str | None = None
    active_tool_name: str = ""
    active_tool_input: dict | None = None
    last_user_request: str = ""
    history: list[str] = field(default_factory=list)
    history_index: int = 0
    history_draft: str = ""
    next_entry_id: int = 1
    pending: PendingPrompt | None = None
    is_busy: bool = False
    session_state: SessionState = SessionState.IDLE
    resume_query: str = ""
    resume_sessions: list[SessionSummary] = field(default_factory=list)
    resume_selected: int = 0
    resume_loading: bool = False
    resume_notice: str = ""
    stream_entry_id: int | None = None
    agent_done: bool = False
    agent_error: str | None = None
    should_exit: bool = False
    resolve_approval: Callable[[str], None] | None = None
    resolve_ask: Callable[[str], None] | None = None
    cancel_turn: Callable[[], None] | None = None
    background_turn: Callable[[], None] | None = None

    def push(
        self,
        kind: str,
        body: str,
        *,
        tool_name: str | None = None,
        status: str | None = None,
        collapsed: bool = False,
        collapsed_summary: str | None = None,
    ) -> int:
        entry = TranscriptEntry(
            id=self.next_entry_id,
            kind=kind,  # type: ignore[arg-type]
            body=body,
            tool_name=tool_name,
            status=status,  # type: ignore[arg-type]
            collapsed=collapsed,
            collapsed_summary=collapsed_summary,
        )
        self.transcript.append(entry)
        self.next_entry_id += 1
        self.transcript_scroll_offset = 0
        return entry.id

    def find(self, entry_id: int) -> TranscriptEntry | None:
        for entry in self.transcript:
            if entry.id == entry_id:
                return entry
        return None
