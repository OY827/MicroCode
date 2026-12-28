from __future__ import annotations

import hashlib
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from microcode.types import ChatMessage

LOGGER = logging.getLogger(__name__)

MEMORY_TYPES = (
    "user_preference",
    "correction_feedback",
    "project_knowledge",
    "reference_material",
)
LEVELS = ("project", "user")
INDEX_NAME = "MEMORY.md"
INDEX_LINE_LIMIT = 200
INDEX_BYTE_LIMIT = 25 * 1024
INDEX_TRUNCATED_SUFFIX = "(index truncated)"
INDEX_LINE_RE = re.compile(r"^- \[(?P<type>[^\]]+)\]\s+(?P<title>.+?)\s+—\s+(?P<description>.*)$")
_SLUG_RE = re.compile(r"[a-z0-9]+")
_SAFE_FILENAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]*\.md$")
NOTE_MAX_CHARS = 120


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _default_home() -> Path:
    override = (os.environ.get("MICROCODE_HOME") or "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".microcode"


def _atomic_write(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_path = tempfile.mkstemp(
        dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as writer:
            writer.write(content)
        os.replace(tmp_path, target)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


@dataclass
class MemoryNote:
    level: str
    type: str
    title: str
    description: str
    content: str
    filename: str
    created: str = ""
    updated: str = ""
    path: Path | None = None


@dataclass
class IndexEntry:
    type: str
    title: str
    description: str

    def line(self) -> str:
        return f"- [{self.type}] {self.title} — {self.description}"


def slugify(title: str, *, limit: int = 48) -> str:
    words = _SLUG_RE.findall(str(title or "").lower())
    slug = "_".join(words)[:limit].strip("_")
    if not slug:
        digest = hashlib.sha1(str(title or "").encode("utf-8")).hexdigest()[:8]
        return f"note_{digest}"
    return slug


def _safe_filename(filename: str) -> bool:
    return bool(_SAFE_FILENAME_RE.match(filename)) and ".." not in filename


def _frontmatter_text(meta: dict, content: str) -> str:
    dumped = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip()
    return f"---\n{dumped}\n---\n\n{content.strip()}\n"


def _parse_note_text(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text.strip()
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text.strip()
    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    return meta, parts[2].strip()


class ProjectMemory:
    """Two-level Markdown memory notes plus MEMORY.md index injection."""

    def __init__(
        self,
        workspace: str | Path,
        max_chars: int | None = None,
        *,
        home: str | Path | None = None,
    ) -> None:
        del max_chars  # Kept for old keyword call sites; index limit is fixed.
        self.workspace = Path(workspace)
        self.home = Path(home).expanduser() if home is not None else _default_home()
        self.project_dir = self.workspace / ".microcode" / "memory"
        self.user_dir = self.home / "memory"

    # ------------------------------------------------------------------ paths
    def dir_for(self, level: str) -> Path:
        if level == "project":
            return self.project_dir
        if level == "user":
            return self.user_dir
        raise ValueError(f"unknown memory level: {level}")

    def index_path(self, level: str) -> Path:
        return self.dir_for(level) / INDEX_NAME

    def note_path(self, level: str, filename: str) -> Path:
        if not _safe_filename(filename):
            raise ValueError(f"unsafe memory filename: {filename}")
        directory = self.dir_for(level)
        target = (directory / filename).resolve()
        target.relative_to(directory.resolve())
        return target

    # ------------------------------------------------------------------ index
    def read_index(self, level: str) -> str:
        path = self.index_path(level)
        if not path.is_file():
            return ""
        try:
            return path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def index_entries(self, level: str) -> list[IndexEntry]:
        entries: list[IndexEntry] = []
        for line in self.read_index(level).splitlines():
            match = INDEX_LINE_RE.match(line.strip())
            if not match:
                continue
            entries.append(
                IndexEntry(
                    type=match.group("type").strip(),
                    title=match.group("title").strip(),
                    description=match.group("description").strip(),
                )
            )
        return entries

    def write_index(self, level: str, entries: list[IndexEntry]) -> None:
        lines = [entry.line() for entry in entries]
        body = "\n".join(lines).rstrip()
        text = f"{body}\n" if body else ""
        _atomic_write(self.index_path(level), text)

    def index_text(
        self,
        *,
        max_bytes: int = INDEX_BYTE_LIMIT,
    ) -> str:
        """Project index first, user index second; truncate by UTF-8 byte limit."""

        parts = [text for level in LEVELS if (text := self.read_index(level))]
        combined = "\n\n".join(parts).strip()
        if not combined:
            return ""
        encoded = combined.encode("utf-8")
        if max_bytes > 0 and len(encoded) > max_bytes:
            suffix = INDEX_TRUNCATED_SUFFIX
            budget = max(0, max_bytes - len(suffix.encode("utf-8")) - 1)
            cut = encoded[:budget].decode("utf-8", errors="ignore").rstrip()
            combined = f"{cut}\n{suffix}" if cut else suffix
        return combined

    def index_over_limit(self, level: str) -> bool:
        text = self.read_index(level)
        lines = [line for line in text.splitlines() if line.strip()]
        return len(lines) > INDEX_LINE_LIMIT or len(text.encode("utf-8")) > INDEX_BYTE_LIMIT

    def overflow_levels(self) -> list[str]:
        return [level for level in LEVELS if self.index_over_limit(level)]

    def truncate_index(self, level: str) -> bool:
        """Hard-enforce 200 lines / 25KB on this level's MEMORY.md without deleting notes."""

        text = self.read_index(level)
        if not text:
            return False
        lines = [line for line in text.splitlines() if line.strip()][:INDEX_LINE_LIMIT]
        trimmed: list[str] = []
        used = 0
        for line in lines:
            size = len(line.encode("utf-8")) + 1
            if used + size > INDEX_BYTE_LIMIT:
                break
            trimmed.append(line)
            used += size
        changed = "\n".join(trimmed).strip() != text.strip()
        if changed:
            LOGGER.warning("memory index %s exceeded limits and was truncated", level)
            self.write_index(
                level,
                [
                    IndexEntry(
                        type=match.group("type").strip(),
                        title=match.group("title").strip(),
                        description=match.group("description").strip(),
                    )
                    for line in trimmed
                    if (match := INDEX_LINE_RE.match(line))
                ],
            )
        return changed

    # ------------------------------------------------------------------ notes
    def list_notes(self, level: str) -> list[MemoryNote]:
        directory = self.dir_for(level)
        if not directory.is_dir():
            return []
        notes: list[MemoryNote] = []
        for path in sorted(directory.glob("*.md")):
            if path.name == INDEX_NAME:
                continue
            try:
                meta, content = _parse_note_text(path.read_text(encoding="utf-8"))
            except OSError:
                continue
            if not meta.get("type") or not meta.get("title"):
                continue
            notes.append(
                MemoryNote(
                    level=level,
                    type=str(meta.get("type")),
                    title=str(meta.get("title")),
                    description=str(meta.get("description") or ""),
                    content=content,
                    filename=path.name,
                    created=str(meta.get("created") or ""),
                    updated=str(meta.get("updated") or ""),
                    path=path,
                )
            )
        return notes

    def all_notes(self) -> list[MemoryNote]:
        return [*self.list_notes("project"), *self.list_notes("user")]

    def note_count(self) -> int:
        return len(self.all_notes())

    def find_note(
        self,
        level: str,
        *,
        filename: str | None = None,
        note_type: str | None = None,
        title: str | None = None,
    ) -> MemoryNote | None:
        notes = self.list_notes(level)
        if filename:
            for note in notes:
                if note.filename == filename:
                    return note
        if title:
            for note in notes:
                if note.title == title and (note_type is None or note.type == note_type):
                    return note
        return None

    def _upsert_index(self, level: str, *, old: IndexEntry | None, new: IndexEntry | None) -> None:
        entries = self.index_entries(level)
        if old is not None:
            for index, entry in enumerate(entries):
                if (
                    entry.type == old.type
                    and entry.title == old.title
                    and entry.description == old.description
                ):
                    if new is not None:
                        entries[index] = new
                    else:
                        entries.pop(index)
                    break
            else:
                if new is not None:
                    self._append_entry(entries, new)
        elif new is not None:
            self._append_entry(entries, new)
        self.write_index(level, entries)

    @staticmethod
    def _append_entry(entries: list[IndexEntry], new: IndexEntry) -> None:
        for index, entry in enumerate(entries):
            if entry.type == new.type and entry.title == new.title:
                entries[index] = new
                return
        entries.append(new)

    def create_note(
        self,
        level: str,
        note_type: str,
        title: str,
        description: str,
        content: str,
        *,
        filename: str | None = None,
    ) -> MemoryNote:
        if level not in LEVELS:
            raise ValueError(f"unknown memory level: {level}")
        if note_type not in MEMORY_TYPES:
            raise ValueError(f"unknown memory type: {note_type}")
        cleaned_title = str(title or "").strip()
        if not cleaned_title:
            raise ValueError("title is required")
        name = str(filename or "").strip().lower()
        if not name:
            name = f"{note_type}_{slugify(cleaned_title)}.md"
        if not name.endswith(".md"):
            name = f"{name}.md"
        if not _safe_filename(name):
            raise ValueError(f"unsafe memory filename: {filename}")
        existing = self.find_note(level, filename=name)
        if existing is not None:
            return self.update_note(
                level,
                filename=name,
                note_type=note_type,
                title=cleaned_title,
                description=description,
                content=content,
            )
        created = _now_iso()
        note = MemoryNote(
            level=level,
            type=note_type,
            title=cleaned_title,
            description=str(description or "").strip(),
            content=str(content or "").strip(),
            filename=name,
            created=created,
            updated=created,
        )
        target = self.note_path(level, name)
        meta = {
            "type": note.type,
            "title": note.title,
            "description": note.description,
            "created": note.created,
            "updated": note.updated,
        }
        _atomic_write(target, _frontmatter_text(meta, note.content))
        note.path = target
        self._upsert_index(
            level,
            old=None,
            new=IndexEntry(note.type, note.title, note.description),
        )
        return note

    def update_note(
        self,
        level: str,
        *,
        filename: str | None = None,
        note_type: str | None = None,
        title: str | None = None,
        description: str | None = None,
        content: str | None = None,
    ) -> MemoryNote:
        if level not in LEVELS:
            raise ValueError(f"unknown memory level: {level}")
        existing = self.find_note(
            level,
            filename=filename,
            note_type=note_type,
            title=title,
        )
        if existing is None:
            raise FileNotFoundError(f"Memory note not found: {filename or title}")
        if note_type is not None and note_type not in MEMORY_TYPES:
            raise ValueError(f"unknown memory type: {note_type}")
        old_entry = IndexEntry(existing.type, existing.title, existing.description)
        updated = MemoryNote(
            level=level,
            type=note_type or existing.type,
            title=str(title if title is not None else existing.title).strip(),
            description=str(description if description is not None else existing.description).strip(),
            content=str(content if content is not None else existing.content).strip(),
            filename=existing.filename,
            created=existing.created or _now_iso(),
            updated=_now_iso(),
            path=existing.path,
        )
        meta = {
            "type": updated.type,
            "title": updated.title,
            "description": updated.description,
            "created": updated.created,
            "updated": updated.updated,
        }
        target = self.note_path(level, existing.filename)
        _atomic_write(target, _frontmatter_text(meta, updated.content))
        updated.path = target
        new_entry = IndexEntry(updated.type, updated.title, updated.description)
        if old_entry != new_entry:
            self._upsert_index(level, old=old_entry, new=new_entry)
        return updated

    def delete_note(
        self,
        level: str,
        *,
        filename: str | None = None,
        note_type: str | None = None,
        title: str | None = None,
    ) -> bool:
        if level not in LEVELS:
            raise ValueError(f"unknown memory level: {level}")
        existing = self.find_note(
            level,
            filename=filename,
            note_type=note_type,
            title=title,
        )
        if existing is None:
            return False
        target = self.note_path(level, existing.filename)
        try:
            target.unlink()
        except FileNotFoundError:
            pass
        self._upsert_index(
            level,
            old=IndexEntry(existing.type, existing.title, existing.description),
            new=None,
        )
        return True

    # ---------------------------------------------------------------- actions
    def apply_operations(self, operations: object) -> list[dict]:
        """Apply an LLM JSON operation array. Invalid items are ignored."""

        if not isinstance(operations, list):
            LOGGER.warning("memory update ignored: response is not a JSON array")
            return []
        applied: list[dict] = []
        for item in operations:
            if not isinstance(item, dict):
                continue
            action = str(item.get("action") or "").strip().lower()
            level = str(item.get("level") or "").strip().lower()
            if level not in LEVELS or action not in {"create", "update", "delete"}:
                LOGGER.warning("memory operation ignored: %r", item)
                continue
            note_type = str(item.get("type") or "").strip()
            title = str(item.get("title") or "").strip()
            description = str(item.get("description") or "").strip()
            content = str(item.get("content") or "")
            filename = str(item.get("filename") or "").strip().lower() or None
            try:
                if action == "create":
                    if note_type not in MEMORY_TYPES or not title:
                        LOGGER.warning("memory create ignored: missing type or title")
                        continue
                    note = self.create_note(
                        level,
                        note_type,
                        title,
                        description,
                        content,
                        filename=filename,
                    )
                    applied.append({"action": action, "level": level, "filename": note.filename})
                elif action == "update":
                    if filename is None:
                        existing = self.find_note(
                            level, note_type=note_type or None, title=title or None
                        )
                        if existing is None:
                            LOGGER.warning("memory update ignored: note not found")
                            continue
                        filename = existing.filename
                    note = self.update_note(
                        level,
                        filename=filename,
                        note_type=note_type or None,
                        title=title or None,
                        description=description or None,
                        content=content if content else None,
                    )
                    applied.append({"action": action, "level": level, "filename": note.filename})
                else:
                    deleted = self.delete_note(
                        level,
                        filename=filename,
                        note_type=note_type or None,
                        title=title or None,
                    )
                    if deleted:
                        applied.append({"action": action, "level": level, "filename": filename or ""})
            except (OSError, ValueError, FileNotFoundError) as error:
                LOGGER.warning("memory %s ignored: %s", action, error)
        return applied

    def display(self) -> str:
        lines: list[str] = []
        for level in LEVELS:
            path = self.index_path(level)
            text = self.read_index(level)
            header = f"{level}: {path}"
            if text:
                lines.extend([header, text, ""])
            else:
                lines.append(f"{level}: (empty) — {path}")
        total = self.note_count()
        lines.append(f"total: {total} note(s)")
        if total == 0:
            lines.insert(0, "No memory notes yet.")
        return "\n".join(lines).strip()


def apply_system_message(messages: list[ChatMessage], content: str) -> list[ChatMessage]:
    """Replace or insert the leading system message. Leaves other rows unchanged."""

    system = {"role": "system", "content": content}
    next_messages = list(messages)
    if next_messages and next_messages[0].get("role") == "system":
        next_messages[0] = system
        return next_messages
    return [system, *next_messages]


def parse_memory_command(text: str) -> tuple[str, str]:
    """Return ('show', '') for `/memory`; retired subcommands return ('help', '')."""

    rest = text.strip()[len("/memory") :].strip()
    if not rest:
        return "show", ""
    return "help", ""
