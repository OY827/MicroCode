"""End-to-end latency of one user turn, including the model and its tools.

A sample is the wall time of ``run_user_turn`` on a fresh message list. The
first call is warmup and is not part of the percentiles. P99 uses the
nearest-rank method: sort ascending, then take the smallest value that covers
at least that fraction of the samples.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESULTS_DIR = ROOT / "results"

LATENCY_SYSTEM = (
    "You are MicroCode. Read note.txt with the read_file tool, "
    "then reply with only the first line of that file. Do not edit anything."
)
LATENCY_PROMPT = "Read note.txt and reply with its first line."
NOTE_TEXT = "latency-token\n"


@dataclass(frozen=True)
class LatencyReport:
    samples: int
    warmup_ms: int
    min_ms: int
    p50_ms: int
    p95_ms: int
    p99_ms: int
    max_ms: int
    errors: int
    mock: bool
    durations_ms: tuple[int, ...]

    def to_dict(self) -> dict:
        return {
            "samples": self.samples,
            "warmup_ms": self.warmup_ms,
            "min_ms": self.min_ms,
            "p50_ms": self.p50_ms,
            "p95_ms": self.p95_ms,
            "p99_ms": self.p99_ms,
            "max_ms": self.max_ms,
            "errors": self.errors,
            "mock": self.mock,
            "prompt": LATENCY_PROMPT,
            "durations_ms": list(self.durations_ms),
        }

    def format(self) -> str:
        mode = "mock" if self.mock else "live"
        return (
            f"e2e latency ({mode}, n={self.samples}, errors={self.errors}): "
            f"p50={self.p50_ms}ms p95={self.p95_ms}ms p99={self.p99_ms}ms "
            f"min={self.min_ms}ms max={self.max_ms}ms warmup={self.warmup_ms}ms"
        )


def percentile_ms(samples: list[int], percent: float) -> int:
    """Nearest-rank percentile. ``percent`` is in (0, 100]."""

    if not samples:
        raise ValueError("samples are empty")
    if not 0 < percent <= 100:
        raise ValueError("percent must be in (0, 100]")
    ordered = sorted(int(sample) for sample in samples)
    rank = math.ceil(percent / 100 * len(ordered))
    return ordered[rank - 1]


def summarize_latency(durations_ms: list[int], *, warmup_ms: int, errors: int, mock: bool) -> LatencyReport:
    if not durations_ms:
        raise ValueError("no successful samples")
    return LatencyReport(
        samples=len(durations_ms),
        warmup_ms=warmup_ms,
        min_ms=min(durations_ms),
        p50_ms=percentile_ms(durations_ms, 50),
        p95_ms=percentile_ms(durations_ms, 95),
        p99_ms=percentile_ms(durations_ms, 99),
        max_ms=max(durations_ms),
        errors=errors,
        mock=mock,
        durations_ms=tuple(durations_ms),
    )


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.perf_counter() - started) * 1000))


def run_latency(*, samples: int, warmup: int = 1, mock: bool = False) -> LatencyReport:
    """Time ``samples`` turns after ``warmup`` discarded calls."""

    if samples < 1:
        raise ValueError("samples must be >= 1")
    if warmup < 0:
        raise ValueError("warmup must be >= 0")
    from microcode.app.repl import run_user_turn
    from microcode.model.config import load_dotenv, load_model_config
    from microcode.model.factory import create_model_adapter
    from microcode.model.mock import MockModelAdapter
    from microcode.session.store import SessionStore
    from microcode.tools import create_default_tool_registry

    load_dotenv()
    tools = create_default_tool_registry()
    if mock:
        model = MockModelAdapter()
    else:
        config = load_model_config()
        if not config.is_configured:
            raise RuntimeError("no API key; pass --mock or fill .env")
        model = create_model_adapter(config, tools, stream=False)

    durations: list[int] = []
    errors = 0
    warmup_ms = 0
    with tempfile.TemporaryDirectory(prefix="microcode-latency-") as temporary:
        workspace = Path(temporary)
        (workspace / "note.txt").write_text(NOTE_TEXT, encoding="utf-8")
        store = SessionStore(str(workspace))
        calls = warmup + samples
        for index in range(calls):
            # A shared session thread appends the next prompt onto the checkpoint.
            # Each sample is the first turn of its own session.
            session = store.create(str(workspace), [{"role": "system", "content": LATENCY_SYSTEM}])
            session.permission_mode = "yes"
            store.save(session)
            started = time.perf_counter()
            try:
                run_user_turn(
                    model=model,
                    tools=tools,
                    messages=[{"role": "system", "content": LATENCY_SYSTEM}],
                    user_text=LATENCY_PROMPT,
                    cwd=str(workspace),
                    session=session,
                    store=store,
                    system_prompt=None,
                    max_steps=4,
                )
            except Exception:
                errors += 1
                if index < warmup:
                    warmup_ms = _elapsed_ms(started)
                continue
            elapsed = _elapsed_ms(started)
            if index < warmup:
                warmup_ms = elapsed
            else:
                durations.append(elapsed)
    if not durations:
        raise RuntimeError(f"every latency sample failed ({errors} errors)")
    return summarize_latency(durations, warmup_ms=warmup_ms, errors=errors, mock=mock)


def write_latency(report: LatencyReport, path: Path | None = None) -> Path:
    destination = Path(path) if path is not None else RESULTS_DIR / "latency.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return destination


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure end-to-end turn latency and print P99.")
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--mock", action="store_true", help="Use the offline mock model.")
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)
    try:
        report = run_latency(samples=args.samples, warmup=args.warmup, mock=args.mock)
    except (RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    destination = write_latency(report, Path(args.output) if args.output else None)
    print(report.format())
    print(f"wrote {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
