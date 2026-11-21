from __future__ import annotations

import argparse
import uvicorn

from backend.api.server import create_app
from backend.config import load_config


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Race Engineer for RaceRoom")
    parser.add_argument("--config", type=str, default=None, help="Path to config.toml")
    parser.add_argument("--replay", action="store_true", help="Run built-in synthetic RaceRoom simulator")
    parser.add_argument("--host", type=str, default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.replay:
        cfg.telemetry.source = "replay"
    if args.host:
        cfg.server.host = args.host
    if args.port:
        cfg.server.port = args.port

    app = create_app(cfg)
    uvicorn.run(app, host=cfg.server.host, port=cfg.server.port)


if __name__ == "__main__":
    main()
