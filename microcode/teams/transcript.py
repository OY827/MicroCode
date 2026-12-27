from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from microcode.teams.models import TeamError


def transcripts_dir(team_path: Path) -> Path:
    return team_path / "transcripts"


def ensure_transcripts(team_path: Path) -> Path:
    path = transcripts_dir(team_path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def transcript_path(team_path: Path, agent_id: str) -> Path:
    safe = str(agent_id or "").strip()
    if not safe:
        raise TeamError("transcript agent id is required")
    return transcripts_dir(team_path) / f"{safe}.json"


def write_transcript(team_path: Path, agent_id: str, messages: list[dict[str, Any]]) -> Path:
    ensure_transcripts(team_path)
    path = transcript_path(team_path, agent_id)
    payload = {"agent_id": agent_id, "messages": list(messages)}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def read_transcript(team_path: Path, agent_id: str) -> list[dict[str, Any]]:
    path = transcript_path(team_path, agent_id)
    if not path.is_file():
        raise TeamError(f"transcript not found for teammate: {agent_id}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TeamError(f"transcript is unreadable for teammate: {agent_id}") from exc
    if isinstance(payload, list):
        messages = payload
    elif isinstance(payload, dict):
        messages = payload.get("messages")
    else:
        messages = None
    if not isinstance(messages, list):
        raise TeamError(f"transcript is invalid for teammate: {agent_id}")
    return [item for item in messages if isinstance(item, dict)]
