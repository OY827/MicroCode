from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from microcode.hooks.models import HookContext

_OPERATORS = ("==", "!=", "=~", "~=")


class ConditionParseError(ValueError):
    pass


@dataclass
class Condition:
    field: str
    operator: str
    value: str

    def evaluate(self, ctx: HookContext) -> bool:
        field_value = _normalize(ctx.get_field(self.field))
        expected = _normalize(self.value)
        if self.operator == "==":
            return field_value == expected
        if self.operator == "!=":
            return field_value != expected
        if self.operator == "=~":
            pattern = expected
            if pattern.startswith("/") and pattern.endswith("/") and len(pattern) >= 2:
                pattern = pattern[1:-1]
            try:
                return bool(re.search(pattern, field_value))
            except re.error:
                return False
        if self.operator == "~=":
            return _glob_match(expected, field_value)
        return False


@dataclass
class ConditionGroup:
    conditions: list[Condition] = field(default_factory=list)
    logic: str = "and"

    def evaluate(self, ctx: HookContext) -> bool:
        if not self.conditions:
            return True
        if self.logic == "and":
            return all(item.evaluate(ctx) for item in self.conditions)
        return any(item.evaluate(ctx) for item in self.conditions)


def parse_condition(expr: str) -> ConditionGroup | None:
    text = (expr or "").strip()
    if not text:
        return None
    has_and = "&&" in text
    has_or = "||" in text
    if has_and and has_or:
        raise ConditionParseError("Cannot mix '&&' and '||' in one condition")
    if has_and:
        parts, logic = text.split("&&"), "and"
    elif has_or:
        parts, logic = text.split("||"), "or"
    else:
        parts, logic = [text], "and"
    return ConditionGroup(conditions=[_parse_single(part) for part in parts], logic=logic)


def _parse_single(expr: str) -> Condition:
    text = expr.strip()
    for operator in _OPERATORS:
        index = text.find(operator)
        if index == -1:
            continue
        field = text[:index].strip()
        value = text[index + len(operator) :].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if not field:
            raise ConditionParseError(f"missing field in condition: {expr}")
        return Condition(field=field, operator=operator, value=value)
    raise ConditionParseError(f"invalid condition: {expr}")


def _normalize(value: str) -> str:
    return str(value).replace("\\", "/")


def _glob_match(pattern: str, value: str) -> bool:
    if "**" not in pattern:
        return fnmatch.fnmatch(value, pattern) or fnmatch.fnmatch(value.split("/")[-1], pattern)
    regex = _glob_to_regex(pattern)
    return bool(re.fullmatch(regex, value))


def _glob_to_regex(pattern: str) -> str:
    parts: list[str] = []
    index = 0
    while index < len(pattern):
        if pattern.startswith("**", index):
            parts.append(".*")
            index += 2
            if index < len(pattern) and pattern[index] == "/":
                index += 1
            continue
        char = pattern[index]
        if char == "*":
            parts.append("[^/]*")
        elif char == "?":
            parts.append("[^/]")
        else:
            parts.append(re.escape(char))
        index += 1
    return "".join(parts)
