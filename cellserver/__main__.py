"""Start the server for one attempt.

    python -m cellserver --task shop_press_start --layout 0 --log-dir /logs/cell

Two settings come from the environment only, never from the command line or a file of a task:
CELL_ALLOW_REFERENCE=1 switches the scripted reference on (POST /reference; off by default), and CELL_SEAL_KEY is
the key the verdict is sealed with (no key: the verdict is written unsealed).
"""

import argparse
import os
import sys
from pathlib import Path

from .attempt import CALL_BUDGET_FACTOR, LOG_NAME, PUBLIC_LAYOUTS, Attempt
from .http import serve


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--task", default=os.environ.get("CELL_TASK"), help="the job, e.g. shop_press_start")
    p.add_argument("--layout", type=int, default=os.environ.get("CELL_LAYOUT"), choices=list(PUBLIC_LAYOUTS))
    p.add_argument("--mode", default=os.environ.get("CELL_MODE", "manual"), choices=("manual", "code", "full"))
    p.add_argument(
        "--think-time-scale",
        type=float,
        default=float(os.environ.get("CELL_THINK_TIME_SCALE", "1.0")),
        help="cell seconds charged per second of wall time between calls; 0 stops the clock while the agent thinks",
    )
    p.add_argument(
        "--call-budget-factor",
        type=int,
        default=int(os.environ.get("CELL_CALL_BUDGET_FACTOR", CALL_BUDGET_FACTOR)),
        help="tool calls allowed per call of the job's own budget",
    )
    p.add_argument("--log-dir", default=os.environ.get("CELL_LOG_DIR"), required="CELL_LOG_DIR" not in os.environ)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=int(os.environ.get("CELL_PORT", "8000")))
    args = p.parse_args()
    if args.task is None or args.layout is None:
        p.error("--task and --layout are required (or CELL_TASK and CELL_LAYOUT)")
    allow_reference = os.environ.get("CELL_ALLOW_REFERENCE", "") == "1"
    # Taken out of the environment before anything else is started: no child process inherits the key.
    seal_key = os.environ.pop("CELL_SEAL_KEY", "").encode()
    log = Path(args.log_dir) / LOG_NAME
    if log.exists() and log.stat().st_size:
        p.error(f"{log} holds an earlier attempt; a server holds one attempt and needs a log directory of its own")
    try:
        attempt = Attempt(args.task, args.layout, args.mode, args.think_time_scale, args.log_dir, args.call_budget_factor, allow_reference, seal_key)
    except ValueError as error:
        p.error(str(error))
    server = serve(attempt, args.host, args.port)
    settings = f"reference {'on' if allow_reference else 'off'}, verdict {'sealed' if seal_key else 'not sealed'}"
    print(f"cellserver: {args.task} layout {args.layout} mode {args.mode}, {settings}, on port {server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
