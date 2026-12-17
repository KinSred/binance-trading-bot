"""CLI launcher for the Binance Algorithmic Trading Bot API & Web Control Dashboard."""

from __future__ import annotations

import argparse
import os

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the Binance Algorithmic Trading Bot API and Web Control Dashboard."
    )
    parser.add_argument("--host", default=os.getenv("APP_HOST", "127.0.0.1"), help="Bind host (default: 127.0.0.1)")
    parser.add_argument(
        "--port", type=int, default=int(os.getenv("APP_PORT", "8000")), help="Bind port (default: 8000)"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Explicitly enable zero-config Paper Simulation Mode (default when APP_DEMO_MODE is unset)",
    )
    parser.add_argument("--reload", action="store_true", help="Enable Uvicorn auto-reload for development")
    args = parser.parse_args()

    if args.demo:
        os.environ["APP_DEMO_MODE"] = "true"

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
