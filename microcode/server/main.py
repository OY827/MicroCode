"""Start the local web server on 127.0.0.1."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from microcode.model.config import load_dotenv
from microcode.server.app import create_app


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MicroCode local web UI")
    parser.add_argument("--cwd", default=".", help="Workspace root (default: current directory)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address. Only 127.0.0.1 is accepted.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--mock", action="store_true", help="Use the offline mock model for later turns")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.host not in {"127.0.0.1", "localhost"}:
        print("microcode-web listens on 127.0.0.1 only", file=sys.stderr)
        return 2
    load_dotenv()
    from microcode.memory.vector import configure_hf_proxy

    configure_hf_proxy()
    import uvicorn

    uvicorn.run(
        create_app(str(Path(args.cwd).resolve()), mock=args.mock),
        host="127.0.0.1",
        port=args.port,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
