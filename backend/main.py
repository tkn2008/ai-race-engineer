from __future__ import annotations

import argparse
import ctypes
import sys
import uvicorn

from backend.api.server import create_app
from backend.config import load_config


def _lower_process_priority_on_windows() -> None:
    """Keep Python below RaceRoom (RRRE64.exe) in CPU scheduling so the sim never stutters."""
    if sys.platform != "win32":
        return
    try:
        BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetCurrentProcess()
        kernel32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass


def main() -> None:
    _lower_process_priority_on_windows()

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
