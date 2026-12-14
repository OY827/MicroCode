"""Print the slowest steps and failed tools in a workspace turn tape."""

from __future__ import annotations

import sys
from pathlib import Path

from microcode.agent.tape import load_tape, trace_report


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cwd = Path(args[0]) if args else Path(".")
    print(trace_report(load_tape(cwd)), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
