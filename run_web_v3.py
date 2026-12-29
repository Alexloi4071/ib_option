"""Launch the Stage 7 read-only Option Trading System Web UI (web_v3).

Binds strictly to loopback (127.0.0.1) by default. Zero order placement.
"""

from __future__ import annotations

import argparse
import os
import sys

import uvicorn


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument(
        "--allow-local",
        action="store_true",
        help="Explicitly allow launching local loopback Web UI without setting OPTION_WEB_ENABLE=1.",
    )
    args = parser.parse_args()
    web_enabled = os.environ.get("OPTION_WEB_ENABLE", "").strip() == "1"
    is_loopback = str(args.host or "").strip() in {"127.0.0.1", "localhost", "::1"}
    if not web_enabled and not (args.allow_local and is_loopback):
        print(
            "Web UI is disabled by default (S-04). Set OPTION_WEB_ENABLE=1 or pass --allow-local on 127.0.0.1.",
            file=sys.stderr,
        )
        return 2
    if args.allow_local and is_loopback and not web_enabled:
        os.environ["OPTION_WEB_ENABLE"] = "1"
    uvicorn.run("web_v3.app:app", host=args.host, port=args.port, reload=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
