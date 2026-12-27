"""CLI entrypoint for Pingling v2."""
from __future__ import annotations

import argparse
import signal
import sys
from pathlib import Path

from pingling.engine import DEFAULT_DB_PATH, DEFAULT_PACK_DIR


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="pingling", description="Pingling v2 — emergent Russian chat app.")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--pack", type=Path, default=DEFAULT_PACK_DIR)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    def _stop(sig: int, _frame: object) -> None:
        print(f"\n[PINGLING] Caught signal {sig}, shutting down cleanly.")
        sys.exit(0)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    args = parse_args(argv)
    import uvicorn
    from pingling.api import create_app

    app = create_app(db_path=args.db_path, pack_dir=args.pack)
    print(f"[PINGLING v2] Serving on http://{args.host}:{args.port} (DB: {args.db_path})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
