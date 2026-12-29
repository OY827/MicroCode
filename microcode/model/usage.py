from __future__ import annotations

from dataclasses import dataclass, field

from microcode.types import AgentStep, ChatMessage, TokenUsage

CHARS_PER_TOKEN = 4

# USD per 1M tokens: (input, output). First matching substring wins.
_PRICES: tuple[tuple[str, float, float], ...] = (
    ("gpt-4o-mini", 0.15, 0.60),
    ("gpt-4.1-mini", 0.40, 1.60),
    ("gpt-4.1", 2.00, 8.00),
    ("gpt-4o", 2.50, 10.0),
    ("gpt-4", 10.0, 30.0),
    ("o3-mini", 1.10, 4.40),
    ("o1-mini", 3.0, 12.0),
    ("o3", 2.00, 8.00),
    ("o1", 15.0, 60.0),
    ("claude-haiku", 0.80, 4.0),
    ("claude-sonnet", 3.0, 15.0),
    ("claude-opus", 15.0, 75.0),
    ("deepseek", 0.14, 0.28),
    ("qwen", 0.22, 0.88),
)
_DEFAULT_PRICE = (3.0, 15.0)


def _as_int(value: object) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def usage_from_openai(data: dict) -> TokenUsage | None:
    raw = data.get("usage")
    if not isinstance(raw, dict):
        return None
    inp = _as_int(raw.get("prompt_tokens") if raw.get("prompt_tokens") is not None else raw.get("input_tokens"))
    out = _as_int(
        raw.get("completion_tokens") if raw.get("completion_tokens") is not None else raw.get("output_tokens")
    )
    if inp == 0 and out == 0:
        return None
    return TokenUsage(input_tokens=inp, output_tokens=out)


def usage_from_anthropic(data: dict) -> TokenUsage | None:
    raw = data.get("usage")
    if not isinstance(raw, dict):
        return None
    inp = _as_int(raw.get("input_tokens"))
    out = _as_int(raw.get("output_tokens"))
    if inp == 0 and out == 0:
        return None
    return TokenUsage(input_tokens=inp, output_tokens=out)


def read_anthropic_stream_usage(event: dict) -> tuple[int | None, int | None]:
    """Return (input, output) updates from one Anthropic SSE event. Missing side is None."""

    event_type = event.get("type")
    if event_type == "message_start":
        raw = (event.get("message") or {}).get("usage")
        if isinstance(raw, dict) and "input_tokens" in raw:
            return _as_int(raw.get("input_tokens")), None
        return None, None
    if event_type == "message_delta":
        raw = event.get("usage")
        if isinstance(raw, dict) and "output_tokens" in raw:
            return None, _as_int(raw.get("output_tokens"))
        return None, None
    if event_type == "message":
        raw = event.get("usage")
        if isinstance(raw, dict):
            inp = _as_int(raw.get("input_tokens"))
            out = _as_int(raw.get("output_tokens"))
            return inp if inp else None, out if out else None
    return None, None


def _context_chars(messages: list[ChatMessage]) -> int:
    from microcode.context.manager import context_chars

    return context_chars(messages)


def estimate_tokens(messages: list[ChatMessage], step: AgentStep) -> TokenUsage:
    incoming = _context_chars(messages)
    outgoing = len(step.content or "")
    for call in step.calls:
        outgoing += len(str(call.get("toolName") or "")) + len(str(call.get("input") or ""))
    return TokenUsage(
        input_tokens=max(1, incoming // CHARS_PER_TOKEN) if incoming else 0,
        output_tokens=max(1, outgoing // CHARS_PER_TOKEN) if outgoing else 0,
    )


@dataclass(slots=True)
class StepTokenCount:
    input_tokens: int
    output_tokens: int
    estimated: bool


def count_step_usage(
    usage: TokenUsage | None,
    messages: list[ChatMessage],
    step: AgentStep,
) -> StepTokenCount:
    """Per-call tokens: real API usage when present, else chars/4 estimate."""

    if usage is not None and (usage.input_tokens or usage.output_tokens):
        return StepTokenCount(int(usage.input_tokens), int(usage.output_tokens), False)
    guessed = estimate_tokens(messages, step)
    return StepTokenCount(guessed.input_tokens, guessed.output_tokens, True)


def usage_event_payload(
    *,
    model: str,
    usage: TokenUsage | None,
    messages: list[ChatMessage],
    step: AgentStep,
    ledger: "UsageLedger | None",
    turn_totals: dict[str, int],
) -> dict:
    """Build one `usage` AgentEvent, updating turn totals when no ledger exists."""

    count = count_step_usage(usage, messages, step)
    if ledger is not None:
        total_input = ledger.input_tokens
        total_output = ledger.output_tokens
        calls = ledger.calls
    else:
        turn_totals["input_tokens"] = turn_totals.get("input_tokens", 0) + count.input_tokens
        turn_totals["output_tokens"] = turn_totals.get("output_tokens", 0) + count.output_tokens
        turn_totals["calls"] = turn_totals.get("calls", 0) + 1
        total_input = turn_totals["input_tokens"]
        total_output = turn_totals["output_tokens"]
        calls = turn_totals["calls"]
    return {
        "type": "usage",
        "model": model,
        "input_tokens": count.input_tokens,
        "output_tokens": count.output_tokens,
        "total_input_tokens": total_input,
        "total_output_tokens": total_output,
        "calls": calls,
        "estimated": count.estimated,
    }


def price_for(model_name: str) -> tuple[float, float, str]:
    """Return (input_per_1m, output_per_1m, label)."""

    lowered = (model_name or "").strip().lower()
    if not lowered or lowered == "mock":
        return (0.0, 0.0, "mock")
    for needle, inp, out in _PRICES:
        if needle in lowered:
            return inp, out, needle
    return (*_DEFAULT_PRICE, "default")


def estimate_usd(model_name: str, input_tokens: int, output_tokens: int) -> float:
    inp_rate, out_rate, _label = price_for(model_name)
    return (input_tokens / 1_000_000) * inp_rate + (output_tokens / 1_000_000) * out_rate


@dataclass
class TokenAnchor:
    """Last real API input_tokens, plus how many messages that request covered."""

    last_input_tokens: int = 0
    anchor_count: int = 0

    def clear(self) -> None:
        self.last_input_tokens = 0
        self.anchor_count = 0

    def record(self, input_tokens: int, message_count: int) -> None:
        self.last_input_tokens = max(0, int(input_tokens))
        self.anchor_count = max(0, int(message_count))

    @property
    def active(self) -> bool:
        return self.last_input_tokens > 0 and self.anchor_count > 0


def estimate_context_tokens(
    messages: list[ChatMessage],
    anchor: TokenAnchor | None = None,
) -> int:
    """Anchor plus increment when a real input_tokens exists; otherwise chars/4."""

    if anchor is not None and anchor.active:
        extra = messages[anchor.anchor_count :] if anchor.anchor_count <= len(messages) else []
        added = _context_chars(extra) // CHARS_PER_TOKEN if extra else 0
        return anchor.last_input_tokens + added
    chars = _context_chars(messages)
    return chars // CHARS_PER_TOKEN if chars else 0


def context_status_snapshot(
    messages: list[ChatMessage],
    usage: UsageLedger | None = None,
) -> dict[str, int]:
    """Shared status numbers: chars, token estimate, window, and auto line."""

    from microcode.model.config import auto_compact_threshold, context_window

    window = context_window()
    tokens = (
        usage.estimate_context_tokens(messages)
        if usage is not None
        else estimate_context_tokens(messages)
    )
    return {
        "chars": _context_chars(messages),
        "tokens": tokens,
        "window": window,
        "auto_compact": auto_compact_threshold(window),
    }


def format_context_status(
    messages: list[ChatMessage],
    usage: UsageLedger | None = None,
) -> list[str]:
    snapshot = context_status_snapshot(messages, usage)
    return [
        f"conversation: {snapshot['chars']} characters",
        (
            f"tokens: {snapshot['tokens']} / {snapshot['window']} "
            f"(auto compact at {snapshot['auto_compact']})"
        ),
    ]


@dataclass
class UsageLedger:
    """Running tally for this chat. Survives /exit via the session file."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_calls: int = 0
    last_model: str = ""
    by_model: dict[str, dict[str, int]] = field(default_factory=dict)
    anchor: TokenAnchor = field(default_factory=TokenAnchor)
    compact_failures: int = 0

    def record(
        self,
        *,
        model: str,
        usage: TokenUsage | None,
        messages: list[ChatMessage],
        step: AgentStep,
    ) -> None:
        count = count_step_usage(usage, messages, step)
        inp, out, estimated = count.input_tokens, count.output_tokens, count.estimated
        if usage is not None and usage.input_tokens:
            self.anchor.record(usage.input_tokens, len(messages))
        self.calls += 1
        self.input_tokens += inp
        self.output_tokens += out
        if estimated:
            self.estimated_calls += 1
        self.last_model = model
        bucket = self.by_model.setdefault(
            model or "unknown",
            {"calls": 0, "input_tokens": 0, "output_tokens": 0, "estimated_calls": 0},
        )
        bucket["calls"] += 1
        bucket["input_tokens"] += inp
        bucket["output_tokens"] += out
        if estimated:
            bucket["estimated_calls"] += 1

    def clear_anchor(self) -> None:
        self.anchor.clear()

    def estimate_context_tokens(self, messages: list[ChatMessage]) -> int:
        return estimate_context_tokens(messages, self.anchor)

    def to_dict(self) -> dict:
        return {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "estimated_calls": self.estimated_calls,
            "last_model": self.last_model,
            "by_model": dict(self.by_model),
            "compact_failures": self.compact_failures,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> UsageLedger:
        raw = data if isinstance(data, dict) else {}
        by_model = raw.get("by_model") or {}
        cleaned: dict[str, dict[str, int]] = {}
        if isinstance(by_model, dict):
            for name, bucket in by_model.items():
                if isinstance(bucket, dict):
                    cleaned[str(name)] = {
                        "calls": _as_int(bucket.get("calls")),
                        "input_tokens": _as_int(bucket.get("input_tokens")),
                        "output_tokens": _as_int(bucket.get("output_tokens")),
                        "estimated_calls": _as_int(bucket.get("estimated_calls")),
                    }
        return cls(
            calls=_as_int(raw.get("calls")),
            input_tokens=_as_int(raw.get("input_tokens")),
            output_tokens=_as_int(raw.get("output_tokens")),
            estimated_calls=_as_int(raw.get("estimated_calls")),
            last_model=str(raw.get("last_model") or ""),
            by_model=cleaned,
            compact_failures=_as_int(raw.get("compact_failures")),
        )

    def format(self, *, model_name: str = "", messages: list[ChatMessage] | None = None) -> str:
        used_model = model_name or self.last_model or "unknown"
        inp_rate, out_rate, price_label = price_for(used_model)
        cost = estimate_usd(used_model, self.input_tokens, self.output_tokens)
        lines = [
            f"model calls: {self.calls}",
            f"input tokens: {self.input_tokens}",
            f"output tokens: {self.output_tokens}",
        ]
        if messages is not None:
            lines.extend(format_context_status(messages, self))
        if used_model == "mock" or price_label == "mock":
            lines.append("estimated cost: $0.0000 (offline mock, not a real bill)")
        elif price_label == "default":
            lines.append(
                f"estimated cost: ${cost:.4f} (no listed rate for {used_model}; "
                f"used default ${inp_rate:.2f}/${out_rate:.2f} per 1M tokens)"
            )
        else:
            lines.append(
                f"estimated cost: ${cost:.4f} ({price_label} list: "
                f"${inp_rate:.2f}/${out_rate:.2f} per 1M input/output tokens)"
            )
        if self.estimated_calls:
            lines.append(
                f"note: {self.estimated_calls} call(s) had no API usage field; "
                f"counted as characters/{CHARS_PER_TOKEN}"
            )
        if len(self.by_model) > 1:
            lines.append("by model:")
            for name, bucket in self.by_model.items():
                lines.append(
                    f"  {name}: {bucket['calls']} call(s), "
                    f"{bucket['input_tokens']} in / {bucket['output_tokens']} out"
                )
        return "\n".join(lines)

    def status_line(self, model_name: str = "") -> str:
        used_model = model_name or self.last_model or "unknown"
        cost = estimate_usd(used_model, self.input_tokens, self.output_tokens)
        if used_model == "mock" or price_for(used_model)[2] == "mock":
            return f"usage: {self.calls} call(s), {self.input_tokens + self.output_tokens} tokens (mock, $0)"
        return f"usage: {self.calls} call(s), {self.input_tokens + self.output_tokens} tokens, ~${cost:.4f}"
