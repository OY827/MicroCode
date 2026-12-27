from __future__ import annotations

from microcode.teams.models import LEAD_ID, LEAD_NAME, TeamError, TeammateInfo, validate_team_name


class NameRegistry:
    """Map teammate names and agent ids for one active team."""

    def __init__(self) -> None:
        self._by_name: dict[str, TeammateInfo] = {}
        self._by_id: dict[str, TeammateInfo] = {}

    def clear(self) -> None:
        self._by_name.clear()
        self._by_id.clear()

    def register(self, member: TeammateInfo) -> None:
        error = validate_team_name(member.name)
        if error:
            raise TeamError(error)
        key = member.name.lower()
        if key in {LEAD_NAME, LEAD_ID}:
            raise TeamError("teammate name is reserved")
        if key in self._by_name or member.agent_id in self._by_id:
            raise TeamError(f"teammate name already exists: {member.name}")
        self._by_name[key] = member
        self._by_id[member.agent_id] = member

    def unregister(self, name_or_id: str) -> TeammateInfo | None:
        member = self.resolve(name_or_id)
        if member is None:
            return None
        self._by_name.pop(member.name.lower(), None)
        self._by_id.pop(member.agent_id, None)
        return member

    def resolve(self, name_or_id: str) -> TeammateInfo | None:
        key = str(name_or_id or "").strip()
        if not key:
            return None
        if key.lower() in {LEAD_NAME, LEAD_ID}:
            return None
        return self._by_name.get(key.lower()) or self._by_id.get(key)

    def members(self) -> list[TeammateInfo]:
        return list(self._by_id.values())
