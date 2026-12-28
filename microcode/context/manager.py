from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from microcode.model.config import auto_compact_threshold, context_window
from microcode.model.usage import CHARS_PER_TOKEN, TokenAnchor, estimate_context_tokens
from microcode.types import ChatMessage

SINGLE_RESULT_CHAR_LIMIT = 50_000
AGGREGATE_CHAR_LIMIT = 200_000
DEFAULT_MAX_CHARS = 80_000
KEEP_RECENT_TURNS = 1
PREVIEW_CHARS = 400
HEAD_CHARS = 200
TAIL_CHARS = 200
COMPACT_PREFIX = "[compacted]"
RESULTS_DIR = Path(".microcode") / "tool-results"
SESSIONS_RESULTS_DIR = Path(".microcode") / "sessions"
_SAFE_NAME = re.compile(r"[^a-zA-Z0-9._-]+")
_SAVED_PATH = re.compile(
    r"saved\s+(\.microcode/(?:sessions/[^/\s]+/)?tool-results/[^\s|]+)"
)
_SPILL_PATH_RE = re.compile(
    r"\.microcode/(?:sessions/[^/\s]+/)?tool-results/[^\s|]+"
)
COMPACT_HINT = (
    "If you see a tool result starting with [compacted] that includes "
    "'saved .microcode/.../tool-results/...', call read_file on that saved path "
    "to recover the full text. The stub is only a pointer, not the original output."
)


def results_dir(*, session_id: str = "") -> Path:
    """Session-scoped spill directory during a turn, legacy path in unit calls."""

    if not session_id:
        try:
            from microcode.agents.runtime import current_turn

            session_id = str(current_turn().get("session_id") or "")
        except Exception:  # noqa: BLE001
            session_id = ""
    if session_id and "/" not in session_id and "\\" not in session_id and ".." not in session_id:
        return SESSIONS_RESULTS_DIR / session_id / "tool-results"
    return RESULTS_DIR
KEEP_RECENT_TOKENS = 10_000
MIN_KEEP_MESSAGES = 5
KEEP_MAX_TOKENS = 40_000
MIN_SUMMARIZE_PREFIX_TOKENS = 2_000
FILE_RECOVERY_TOKENS = 5_000
SKILL_RECOVERY_TOKENS = 25_000
MAX_RECOVERY_FILES = 5
BREAKER_LIMIT = 3
BREAKER_HINT = "自动压缩已熔断（连续失败 3 次），请手动处理或使用 /compact"
SUMMARY_HEADINGS = (
    "Primary Request and Intent",
    "Key Technical Concepts",
    "Files and Code Sections",
    "Errors and fixes",
    "Problem Solving",
    "All user messages",
    "Pending Tasks",
    "Current Work",
    "Optional Next Step",
)
SUMMARY_PROMPT = """CRITICAL: Respond with TEXT ONLY. Do NOT call any tools.

You are summarizing a coding-agent conversation. First write a short <analysis> draft, then write the <summary> body.
The summary MUST contain these 9 sections:
1. Primary Request and Intent
2. Key Technical Concepts
3. Files and Code Sections
4. Errors and fixes
5. Problem Solving
6. All user messages
7. Pending Tasks
8. Current Work
9. Optional Next Step

In All user messages, keep the user's own words as much as possible, including numbers, paths, and constraints.
Do NOT call any tools. Respond with plain text only."""


@dataclass
class ContentReplacementState:
    """Freeze replacement decisions so later turns replay the same preview."""

    seen: set[str] = field(default_factory=set)
    replacements: dict[str, str] = field(default_factory=dict)

    def clone(self) -> ContentReplacementState:
        return ContentReplacementState(seen=set(self.seen), replacements=dict(self.replacements))


@dataclass(frozen=True)
class CompactReport:
    before: int
    after: int
    compacted: int
    spilled: int = 0
    cleaned: int = 0
    forced: bool = False
    notice: str = ""
    layer: str = "layer1"

    def summary(self) -> str:
        if self.notice and self.compacted == 0 and self.cleaned == 0:
            return self.notice
        if self.compacted == 0 and self.cleaned == 0:
            return "Nothing to compact."
        parts = []
        if self.layer == "layer2":
            parts.append(
                f"context: summarized conversation ({self.before} → {self.after} chars)"
            )
        elif self.compacted:
            extra = f", saved {self.spilled} tool result(s) " if self.spilled else " "
            parts.append(
                f"context: compacted {self.compacted} messages{extra}"
                f"({self.before} → {self.after} chars)"
            )
        if self.cleaned:
            parts.append(f"removed {self.cleaned} old tool-result file(s)")
        if self.notice:
            parts.append(self.notice)
        return ". ".join(parts)


@dataclass(frozen=True)
class CompactBoundary:
    """Session-facing snapshot of one compact pass. The manager does not write session files."""

    before: int
    after: int
    compacted: int
    spilled: int = 0
    cleaned: int = 0
    forced: bool = False
    layer: str = "layer1"
    spilled_paths: tuple[str, ...] = ()
    summary: str = ""
    keep_tail: tuple[ChatMessage, ...] = ()


@dataclass(frozen=True)
class CompactEvent:
    messages: list[ChatMessage]
    report: CompactReport
    boundary: CompactBoundary


def compact_limit() -> int:
    """Kept for status compatibility. Layer 1 no longer uses this as a trigger."""

    raw = (os.environ.get("MICROCODE_COMPACT_CHARS") or "").strip()
    if not raw:
        return DEFAULT_MAX_CHARS
    try:
        return int(raw)
    except ValueError:
        return DEFAULT_MAX_CHARS


def message_chars(message: ChatMessage) -> int:
    total = len(str(message.get("content", "")))
    payload = message.get("input")
    if payload is not None:
        total += len(_dump(payload))
    return total


def context_chars(messages: list[ChatMessage]) -> int:
    return sum(message_chars(message) for message in messages)


def clone_replacement_state(state: ContentReplacementState | None) -> ContentReplacementState:
    if state is None:
        return ContentReplacementState()
    return state.clone()


def resolve_compact_runtime(
    usage: object | None = None,
    *,
    replacement_state: ContentReplacementState | None = None,
    recovery_state: RecoveryState | None = None,
    breaker: CompactBreaker | None = None,
) -> tuple[ContentReplacementState, RecoveryState, CompactBreaker]:
    """Reuse parent-session compact state, or keep an explicit isolated copy."""

    if replacement_state is None:
        attached = getattr(usage, "_replacement_state", None) if usage is not None else None
        if isinstance(attached, ContentReplacementState):
            replacement_state = attached
        else:
            replacement_state = ContentReplacementState()
            if usage is not None:
                usage._replacement_state = replacement_state
    if recovery_state is None:
        attached_recovery = getattr(usage, "_recovery_state", None) if usage is not None else None
        if isinstance(attached_recovery, RecoveryState):
            recovery_state = attached_recovery
        else:
            recovery_state = RecoveryState()
            if usage is not None:
                usage._recovery_state = recovery_state
    if breaker is None:
        attached_breaker = getattr(usage, "_compact_breaker", None) if usage is not None else None
        if isinstance(attached_breaker, CompactBreaker):
            breaker = attached_breaker
        else:
            failures = int(getattr(usage, "compact_failures", 0) or 0) if usage is not None else 0
            breaker = CompactBreaker(failures=failures)
            if usage is not None:
                usage._compact_breaker = breaker
    return replacement_state, recovery_state, breaker


def compact_turn_messages(
    messages: list[ChatMessage],
    *,
    cwd: str | None = None,
    model: object | None = None,
    usage: object | None = None,
    tools: object | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    force: bool = False,
    replacement_state: ContentReplacementState | None = None,
    recovery_state: RecoveryState | None = None,
    breaker: CompactBreaker | None = None,
    transcript_path: str = "",
) -> tuple[list[ChatMessage], CompactReport]:
    """Graph/loop entry: Layer 1 every step, Layer 2 when the auto line is reached."""

    state, recovery, compact_breaker = resolve_compact_runtime(
        usage,
        replacement_state=replacement_state,
        recovery_state=recovery_state,
        breaker=breaker,
    )
    updated, report = compact_messages(
        messages,
        max_chars=max_chars,
        force=force,
        cwd=cwd,
        state=state,
        model=model,
        usage=usage,
        tools=tools,
        recovery=recovery,
        breaker=compact_breaker,
        transcript_path=transcript_path,
    )
    if usage is not None:
        usage.compact_failures = compact_breaker.failures
    return updated, report


def compact_messages(
    messages: list[ChatMessage],
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    keep_recent_turns: int = KEEP_RECENT_TURNS,
    force: bool = False,
    cwd: str | None = None,
    state: ContentReplacementState | None = None,
    model: object | None = None,
    usage: object | None = None,
    tools: object | None = None,
    recovery: RecoveryState | None = None,
    breaker: CompactBreaker | None = None,
    transcript_path: str = "",
    manual: bool = False,
) -> tuple[list[ChatMessage], CompactReport]:
    event = compact_context(
        messages,
        max_chars=max_chars,
        keep_recent_turns=keep_recent_turns,
        force=force,
        cwd=cwd,
        state=state,
        model=model,
        usage=usage,
        tools=tools,
        recovery=recovery,
        breaker=breaker,
        transcript_path=transcript_path,
        manual=manual,
    )
    return event.messages, event.report


def compact_context(
    messages: list[ChatMessage],
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    keep_recent_turns: int = KEEP_RECENT_TURNS,
    force: bool = False,
    cwd: str | None = None,
    state: ContentReplacementState | None = None,
    model: object | None = None,
    usage: object | None = None,
    tools: object | None = None,
    recovery: RecoveryState | None = None,
    breaker: CompactBreaker | None = None,
    transcript_path: str = "",
    manual: bool = False,
) -> CompactEvent:
    """Run Layer 1 every turn, then Layer 2 when tokens reach the auto line."""

    del max_chars  # 80000 is no longer a compact trigger.
    current = [dict(message) for message in messages]
    before = context_chars(current)
    replacement_state = state if state is not None else ContentReplacementState()
    recovery_state = recovery if recovery is not None else RecoveryState()
    compact_breaker = breaker if breaker is not None else CompactBreaker()
    _seed_state_from_messages(current, replacement_state)
    recovery_state.observe_messages(current)
    if cwd:
        recovery_state.merge_activated(cwd)

    compacted, spilled, spilled_paths = apply_tool_result_budget(
        current,
        cwd=cwd,
        state=replacement_state,
    )
    protect_from = _recent_start_index(current, keep_recent_turns)
    compacted += _trim_oversized_tool_calls(current, protect_from=protect_from)

    layer = "layer1"
    notice = ""
    summary_text = ""
    keep_tail: list[ChatMessage] = []
    layer2 = _maybe_layer2(
        current,
        model=model,
        usage=usage,
        tools=tools,
        recovery=recovery_state,
        breaker=compact_breaker,
        transcript_path=transcript_path or ".microcode/turns.jsonl",
        manual=manual or force,
        cwd=cwd,
    )
    fallback = False
    if layer2 is not None:
        current, layer2_compacted, notice, summary_text, keep_tail, layer = layer2
        compacted += layer2_compacted
        if layer == "layer2" and usage is not None and hasattr(usage, "clear_anchor"):
            usage.clear_anchor()
        elif layer != "layer2":
            fallback = True
    elif force:
        fallback = True
    if fallback and layer != "layer2":
        trimmed = _force_local_trim(current, keep_recent_turns=keep_recent_turns, cwd=cwd)
        compacted += trimmed
        if not notice:
            notice = "summary unavailable; used local trim" if (force or model is not None) else ""
        layer = "fallback" if trimmed or force else layer

    extra_texts = [summary_text, recovery_state.attachment_text(tools)]
    cleaned = cleanup_tool_results(cwd, messages=current, extra_texts=extra_texts)
    after = context_chars(current)
    report = CompactReport(
        before=before,
        after=after,
        compacted=compacted,
        spilled=spilled,
        cleaned=cleaned,
        forced=force,
        notice=notice,
        layer=layer,
    )
    boundary = CompactBoundary(
        before=before,
        after=after,
        compacted=compacted,
        spilled=spilled,
        cleaned=cleaned,
        forced=force,
        layer=layer,
        spilled_paths=tuple(spilled_paths),
        summary=summary_text,
        keep_tail=tuple(keep_tail),
    )
    return CompactEvent(messages=current, report=report, boundary=boundary)


def apply_tool_result_budget(
    messages: list[ChatMessage],
    *,
    cwd: str | None,
    state: ContentReplacementState,
) -> tuple[int, int, list[str]]:
    """Replace oversized tool results in place. Returns compacted, spilled, paths."""

    compacted = 0
    spilled = 0
    spilled_paths: list[str] = []
    fresh: list[int] = []

    for index, message in enumerate(messages):
        if message.get("role") != "tool_result":
            continue
        tool_id = _tool_use_id(message, index)
        content = str(message.get("content", ""))
        if tool_id in state.replacements:
            preview = state.replacements[tool_id]
            if content != preview:
                messages[index] = {**message, "content": preview}
                compacted += 1
            state.seen.add(tool_id)
            continue
        if _is_compacted_content(content):
            state.seen.add(tool_id)
            state.replacements[tool_id] = content
            continue
        fresh.append(index)

    remaining: list[int] = []
    for index in fresh:
        message = messages[index]
        content = str(message.get("content", ""))
        tool_id = _tool_use_id(message, index)
        if len(content) > SINGLE_RESULT_CHAR_LIMIT:
            preview, wrote, path = _replace_tool_result(message, cwd=cwd)
            messages[index] = {**message, "content": preview}
            state.seen.add(tool_id)
            state.replacements[tool_id] = preview
            compacted += 1
            if wrote:
                spilled += 1
                if path:
                    spilled_paths.append(path)
        else:
            remaining.append(index)

    total = sum(len(str(messages[index].get("content", ""))) for index in remaining)
    if total > AGGREGATE_CHAR_LIMIT:
        ranked = sorted(
            remaining,
            key=lambda index: len(str(messages[index].get("content", ""))),
            reverse=True,
        )
        for index in ranked:
            if total <= AGGREGATE_CHAR_LIMIT:
                break
            message = messages[index]
            content = str(message.get("content", ""))
            tool_id = _tool_use_id(message, index)
            preview, wrote, path = _replace_tool_result(message, cwd=cwd)
            messages[index] = {**message, "content": preview}
            state.seen.add(tool_id)
            state.replacements[tool_id] = preview
            compacted += 1
            if wrote:
                spilled += 1
                if path:
                    spilled_paths.append(path)
            total -= len(content) - len(preview)

    for index in remaining:
        message = messages[index]
        if _is_compacted_content(str(message.get("content", ""))):
            continue
        state.seen.add(_tool_use_id(message, index))

    return compacted, spilled, spilled_paths


def persist_tool_result(tool_use_id: str, content: str, cwd: str | None) -> str | None:
    """Write `{toolUseId}.txt` with exclusive create. Existing files are reused."""

    if not cwd:
        return None
    relative = results_dir() / f"{_safe_tool_id(tool_use_id)}.txt"
    target = Path(cwd) / relative
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        fd = os.open(str(target), flags)
        try:
            os.write(fd, content.encode("utf-8"))
        finally:
            os.close(fd)
    except FileExistsError:
        return relative.as_posix()
    except OSError:
        return None
    return relative.as_posix()


def cleanup_tool_results(
    cwd: str | None,
    *,
    messages: list[ChatMessage] | None = None,
    extra_texts: list[str] | None = None,
    keep_days: int | None = None,
    keep_latest: int | None = None,
) -> int:
    """Delete spill files that current context no longer references."""

    del keep_days, keep_latest
    if not cwd or messages is None:
        return 0
    relative_dir = results_dir()
    folder = Path(cwd) / relative_dir
    if not folder.is_dir():
        return 0
    referenced = _referenced_spill_names(messages, extra_texts or [])
    removed = 0
    try:
        files = [path for path in folder.iterdir() if path.is_file()]
    except OSError:
        return 0
    for path in files:
        relative = (relative_dir / path.name).as_posix()
        if path.name in referenced or relative in referenced:
            continue
        try:
            path.unlink()
        except OSError:
            continue
        removed += 1
    return removed


def _seed_state_from_messages(messages: list[ChatMessage], state: ContentReplacementState) -> None:
    for index, message in enumerate(messages):
        if message.get("role") != "tool_result":
            continue
        content = str(message.get("content", ""))
        if not _is_compacted_content(content):
            continue
        tool_id = _tool_use_id(message, index)
        state.seen.add(tool_id)
        state.replacements.setdefault(tool_id, content)


def _replace_tool_result(message: ChatMessage, *, cwd: str | None) -> tuple[str, bool, str | None]:
    content = str(message.get("content", ""))
    name = str(message.get("toolName") or "tool")
    flag = " error" if message.get("isError") else ""
    tool_id = str(message.get("toolUseId") or name)
    saved = persist_tool_result(tool_id, content, cwd)
    preview = _preview_ends(content)
    prefix = f"{COMPACT_PREFIX} {name}{flag} ({len(content)} chars)"
    if saved:
        return f"{prefix}: saved {saved} | {preview}", True, saved
    return f"{prefix}: {preview}", False, None


def _trim_oversized_tool_calls(
    messages: list[ChatMessage],
    *,
    protect_from: int | None = None,
) -> int:
    compacted = 0
    protected = len(messages) if protect_from is None else max(0, protect_from)
    for index, message in enumerate(messages):
        if index >= protected:
            break
        if message.get("role") != "assistant_tool_call":
            continue
        next_message = _compact_tool_call(message)
        if next_message is not message:
            messages[index] = next_message
            compacted += 1
    return compacted


def _force_local_trim(
    messages: list[ChatMessage],
    *,
    keep_recent_turns: int,
    cwd: str | None,
) -> int:
    """Local fallback for /compact until Layer 2 is wired. Not used as the auto trigger."""

    protect_from = _recent_start_index(messages, keep_recent_turns)
    compacted = 0
    for index, message in enumerate(messages):
        if index >= protect_from:
            break
        if message.get("role") == "tool_result" and not _is_compacted(message):
            if message_chars(message) <= PREVIEW_CHARS:
                continue
            preview, _, _ = _replace_tool_result(message, cwd=cwd)
            messages[index] = {**message, "content": preview}
            compacted += 1
            continue
        next_message = _compact_text_message(message)
        if next_message is not message:
            messages[index] = next_message
            compacted += 1
    return compacted


def _compact_tool_call(message: ChatMessage) -> ChatMessage:
    payload = message.get("input")
    raw = _dump(payload) if payload is not None else ""
    if len(raw) <= PREVIEW_CHARS:
        return message
    if not raw:
        return message
    path = ""
    if isinstance(payload, dict):
        if payload.get("_compacted"):
            return message
        path = str(payload.get("path") or "")
    return {
        **message,
        "input": {
            "_compacted": True,
            "path": path,
            "original_chars": len(raw),
            "preview": _preview_ends(raw),
        },
    }


def _compact_text_message(message: ChatMessage) -> ChatMessage:
    role = message.get("role")
    if role not in {"user", "assistant"} or _is_compacted(message):
        return message
    content = str(message.get("content", ""))
    if len(content) <= HEAD_CHARS + TAIL_CHARS:
        return message
    preview = _preview_ends(content, head=HEAD_CHARS, tail=TAIL_CHARS)
    return {
        **message,
        "content": f"{COMPACT_PREFIX} {role} ({len(content)} chars): {preview}",
    }


def _recent_start_index(messages: list[ChatMessage], keep_recent_turns: int) -> int:
    if keep_recent_turns <= 0:
        return len(messages)
    seen = 0
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].get("role") == "user":
            seen += 1
            if seen >= keep_recent_turns:
                return index
    return 0


def _referenced_spill_names(messages: list[ChatMessage], extra_texts: list[str]) -> set[str]:
    blobs = [str(message.get("content", "")) for message in messages]
    blobs.extend(extra_texts)
    referenced: set[str] = set()
    for blob in blobs:
        for match in _SAVED_PATH.finditer(blob):
            relative = match.group(1).replace("\\", "/")
            referenced.add(relative)
            referenced.add(Path(relative).name)
        normalized = blob.replace("\\", "/")
        if "tool-results/" in normalized and ".microcode/" in normalized:
            for token in _SPILL_PATH_RE.findall(normalized):
                referenced.add(token)
                referenced.add(Path(token).name)
    return referenced


def _tool_use_id(message: ChatMessage, index: int) -> str:
    raw = str(message.get("toolUseId") or "").strip()
    if raw:
        return raw
    return f"anon-{index}"


def _safe_tool_id(tool_use_id: str) -> str:
    safe = _SAFE_NAME.sub("-", tool_use_id).strip("-")
    return safe or "tool"


def _is_compacted_content(content: str) -> bool:
    return content.startswith(COMPACT_PREFIX)


def _is_compacted(message: ChatMessage) -> bool:
    if _is_compacted_content(str(message.get("content", ""))):
        return True
    payload = message.get("input")
    return isinstance(payload, dict) and bool(payload.get("_compacted"))


def _preview_ends(text: str, *, head: int = HEAD_CHARS, tail: int = TAIL_CHARS) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= head + tail + 3:
        return collapsed
    return f"{collapsed[:head]} … {collapsed[-tail:]}"


def _dump(value: object) -> str:
    try:
        return json.dumps(value, ensure_ascii=False)
    except TypeError:
        return str(value)


@dataclass
class RecoveryState:
    """Latest file and skill snapshots used to rebuild context after Layer 2."""

    files: dict[str, str] = field(default_factory=dict)
    skills: dict[str, str] = field(default_factory=dict)

    def clone(self) -> RecoveryState:
        return RecoveryState(files=dict(self.files), skills=dict(self.skills))

    def observe_messages(self, messages: list[ChatMessage]) -> None:
        pending_path = ""
        pending_skill = ""
        for message in messages:
            role = message.get("role")
            if role == "assistant_tool_call":
                name = str(message.get("toolName") or "")
                payload = message.get("input") if isinstance(message.get("input"), dict) else {}
                pending_path = str(payload.get("path") or "") if name == "read_file" else ""
                pending_skill = str(payload.get("name") or "") if name == "load_skill" else ""
                continue
            if role != "tool_result":
                pending_path = ""
                pending_skill = ""
                continue
            content = str(message.get("content") or "")
            tool_name = str(message.get("toolName") or "")
            if tool_name == "read_file" or pending_path:
                path = pending_path or _path_from_read_stub(content)
                if path:
                    self.files.pop(path, None)
                    self.files[path] = content
                    self.files = _keep_latest(self.files, MAX_RECOVERY_FILES)
            if tool_name == "load_skill" or pending_skill:
                skill_name = pending_skill or _skill_name_from_result(content)
                if skill_name:
                    self.skills.pop(skill_name, None)
                    self.skills[skill_name] = content
            pending_path = ""
            pending_skill = ""

    def merge_activated(self, cwd: str) -> None:
        from microcode.skills.activation import activated_skills

        for name, content in activated_skills(cwd).items():
            if not content:
                continue
            self.skills.pop(name, None)
            self.skills[name] = content

    def attachment_text(self, tools: object | None = None) -> str:
        return build_recovery_attachment(self, _tool_names(tools))


@dataclass
class CompactBreaker:
    failures: int = 0

    def is_open(self) -> bool:
        return self.failures >= BREAKER_LIMIT

    def record_failure(self) -> None:
        self.failures += 1

    def record_success(self) -> None:
        self.failures = 0


def clone_recovery_state(state: RecoveryState | None) -> RecoveryState:
    if state is None:
        return RecoveryState()
    return state.clone()


def message_tokens(message: ChatMessage) -> int:
    chars = message_chars(message)
    return chars // CHARS_PER_TOKEN if chars else 0


def compute_keep_start_index(messages: list[ChatMessage]) -> int:
    kept_tokens = 0
    kept_count = 0
    keep_start = len(messages)
    for index in range(len(messages) - 1, -1, -1):
        tokens = message_tokens(messages[index])
        if kept_count > 0 and kept_tokens + tokens > KEEP_MAX_TOKENS:
            break
        kept_tokens += tokens
        kept_count += 1
        keep_start = index
        if kept_count >= MIN_KEEP_MESSAGES and kept_tokens >= KEEP_RECENT_TOKENS:
            break
        if kept_tokens >= KEEP_MAX_TOKENS:
            break
    return _align_keep_start_to_tool_pair(messages, keep_start)


def extract_summary(llm_output: str) -> str:
    start = llm_output.find("<summary>")
    end = llm_output.find("</summary>")
    if start == -1 or end == -1 or end <= start:
        return llm_output.strip()
    return llm_output[start + len("<summary>") : end].strip()


def build_recovery_attachment(state: RecoveryState | None, tool_names: list[str] | None = None) -> str:
    recovery = state if state is not None else RecoveryState()
    lines: list[str] = []
    if recovery.files:
        lines.append("最近读过的文件")
        for path, content in list(recovery.files.items())[-MAX_RECOVERY_FILES:]:
            clipped, truncated = _clip_tokens(content, FILE_RECOVERY_TOKENS)
            lines.append(f"{path}")
            lines.append(clipped)
            if truncated:
                lines.append("内容已截断")
    if recovery.skills:
        lines.append("已激活的技能")
        remaining = SKILL_RECOVERY_TOKENS
        for name, content in recovery.skills.items():
            if remaining <= 0:
                lines.append("内容已截断")
                break
            clipped, truncated = _clip_tokens(content, remaining)
            used = max(1, len(clipped) // CHARS_PER_TOKEN) if clipped else 0
            remaining -= used
            lines.append(f"{name}")
            lines.append(clipped)
            if truncated:
                lines.append("内容已截断")
    lines.append("可用工具")
    names = tool_names or []
    lines.append(", ".join(names) if names else "(none)")
    lines.append("不要根据摘要猜测代码细节；需要时重新读取文件。")
    return "\n".join(lines)


def _maybe_layer2(
    messages: list[ChatMessage],
    *,
    model: object | None,
    usage: object | None,
    tools: object | None,
    recovery: RecoveryState,
    breaker: CompactBreaker,
    transcript_path: str,
    manual: bool,
    cwd: str | None,
) -> tuple[list[ChatMessage], int, str, str, list[ChatMessage], str] | None:
    del cwd
    if model is None:
        return None
    anchor = getattr(usage, "anchor", None) if usage is not None else None
    estimated = estimate_context_tokens(messages, anchor if isinstance(anchor, TokenAnchor) else None)
    threshold = auto_compact_threshold(context_window())
    if not manual and estimated < threshold:
        return None
    if not manual and breaker.is_open():
        return messages, 0, BREAKER_HINT, "", [], "fallback"

    system, body = _split_system(messages)
    keep_start = compute_keep_start_index(body)
    prefix = body[:keep_start]
    keep_tail = body[keep_start:]
    prefix_tokens = sum(message_tokens(message) for message in prefix)
    if prefix_tokens < MIN_SUMMARIZE_PREFIX_TOKENS:
        if manual:
            return messages, 0, "summary unavailable; used local trim", "", [], "fallback"
        return None

    try:
        summary = _summarize_prefix(model, prefix, require_tags=manual)
    except Exception:
        if not manual:
            breaker.record_failure()
        return messages, 0, "summary unavailable; used local trim", "", [], "fallback"

    if not summary.strip():
        if not manual:
            breaker.record_failure()
        return messages, 0, "summary unavailable; used local trim", "", [], "fallback"

    breaker.record_success()
    recovery_text = build_recovery_attachment(recovery, _tool_names(tools))
    rebuilt_user = {
        "role": "user",
        "content": _build_compact_user_content(
            summary,
            recovery_text=recovery_text,
            transcript_path=transcript_path,
            has_keep_tail=bool(keep_tail),
        ),
    }
    rebuilt = [*system, rebuilt_user, *keep_tail]
    compacted = max(1, len(messages) - len(rebuilt))
    return rebuilt, compacted, "", summary, keep_tail, "layer2"


def _summarize_prefix(model: object, prefix: list[ChatMessage], *, require_tags: bool = False) -> str:
    groups = _group_messages_by_turn(prefix)
    last_error: Exception | None = None
    for attempt in range(4):
        request = _summary_request(prefix if attempt == 0 else _flatten_groups(groups))
        try:
            output = _call_summary_model(model, request)
        except Exception as exc:
            last_error = exc
            if attempt >= 3 or not is_context_overflow_error(exc) or len(groups) <= 1:
                raise
            drop = max(1, len(groups) // 5)
            groups = groups[drop:]
            continue
        if output.strip():
            if require_tags and not _has_summary_tags(output):
                raise RuntimeError("missing summary tags")
            return extract_summary(output)
        last_error = RuntimeError("empty summary")
        break
    if last_error is not None:
        raise last_error
    return ""


def _call_summary_model(model: object, messages: list[ChatMessage]) -> str:
    caller = getattr(model, "next_without_tools", None)
    if not callable(caller):
        caller = getattr(model, "next")
    step = caller(messages)
    if getattr(step, "type", "") == "tool_calls" or getattr(step, "calls", None):
        raise RuntimeError("summary model tried to call tools")
    return str(getattr(step, "content", "") or "")


def _summary_request(prefix: list[ChatMessage]) -> list[ChatMessage]:
    return [
        {"role": "system", "content": SUMMARY_PROMPT},
        {"role": "user", "content": _serialize_messages(prefix)},
        {
            "role": "user",
            "content": (
                "Please provide your summary of the conversation above now. "
                "REMINDER: Do NOT call any tools — respond with plain text only."
            ),
        },
    ]


def _serialize_messages(messages: list[ChatMessage]) -> str:
    lines: list[str] = []
    for message in messages:
        role = str(message.get("role") or "")
        if role == "assistant_tool_call":
            lines.append(
                f"assistant_tool_call {message.get('toolName')} "
                f"{message.get('toolUseId')}: {_dump(message.get('input'))}"
            )
            continue
        if role == "tool_result":
            lines.append(
                f"tool_result {message.get('toolName')} "
                f"{message.get('toolUseId')}: {message.get('content', '')}"
            )
            continue
        lines.append(f"{role}: {message.get('content', '')}")
    return "\n".join(lines)


def _group_messages_by_turn(messages: list[ChatMessage]) -> list[list[ChatMessage]]:
    groups: list[list[ChatMessage]] = []
    current: list[ChatMessage] = []
    for message in messages:
        if message.get("role") == "user" and current:
            groups.append(current)
            current = [message]
        else:
            current.append(message)
    if current:
        groups.append(current)
    return groups


def _flatten_groups(groups: list[list[ChatMessage]]) -> list[ChatMessage]:
    flat: list[ChatMessage] = []
    for group in groups:
        flat.extend(group)
    return flat


def _split_system(messages: list[ChatMessage]) -> tuple[list[ChatMessage], list[ChatMessage]]:
    if messages and messages[0].get("role") == "system":
        return [dict(messages[0])], [dict(message) for message in messages[1:]]
    return [], [dict(message) for message in messages]


def _align_keep_start_to_tool_pair(messages: list[ChatMessage], keep_start: int) -> int:
    while 0 < keep_start < len(messages):
        role = messages[keep_start].get("role")
        if role == "tool_result":
            keep_start -= 1
            continue
        if (
            role == "assistant_tool_call"
            and keep_start > 0
            and messages[keep_start - 1].get("role") == "assistant_tool_call"
        ):
            keep_start -= 1
            continue
        break
    return keep_start


def _build_compact_user_content(
    summary: str,
    *,
    recovery_text: str,
    transcript_path: str,
    has_keep_tail: bool,
) -> str:
    parts = [
        "This conversation was compacted. Continue from the summary and the recent messages.",
        "",
        summary.strip(),
    ]
    if has_keep_tail:
        parts.extend(["", "Recent messages are preserved below."])
    if transcript_path:
        parts.extend(["", f"Session transcript: {transcript_path}"])
    if recovery_text:
        parts.extend(["", recovery_text])
    return "\n".join(parts)


def _tool_names(tools: object | None) -> list[str]:
    if tools is None:
        return []
    listed = getattr(tools, "list", None)
    if not callable(listed):
        return []
    names: list[str] = []
    for tool in listed():
        name = getattr(tool, "name", None)
        if name:
            names.append(str(name))
    return names


def _clip_tokens(text: str, budget: int) -> tuple[str, bool]:
    limit = max(0, budget) * CHARS_PER_TOKEN
    if len(text) <= limit:
        return text, False
    return text[:limit], True


def _keep_latest(items: dict[str, str], limit: int) -> dict[str, str]:
    if len(items) <= limit:
        return items
    keys = list(items.keys())[-limit:]
    return {key: items[key] for key in keys}


def _path_from_read_stub(content: str) -> str:
    marker = "saved "
    if marker not in content:
        return ""
    rest = content.split(marker, 1)[1]
    return rest.split(" | ", 1)[0].strip()


def _skill_name_from_result(content: str) -> str:
    for line in content.splitlines():
        if line.startswith("SKILL:"):
            return line.split(":", 1)[1].strip()
    return ""


def is_context_overflow_error(error: object) -> bool:
    text = str(error).lower()
    needles = (
        "prompt too long",
        "prompt is too long",
        "context length",
        "context window",
        "context_length",
        "maximum context",
        "too many tokens",
        "token limit",
        "tokens exceed",
        "overflow",
    )
    return any(needle in text for needle in needles)


def _has_summary_tags(text: str) -> bool:
    return "<summary>" in text and "</summary>" in text


