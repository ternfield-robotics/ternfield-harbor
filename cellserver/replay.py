"""Replay a run directory this server wrote, with the call budget the attempt had.

    python -m cellserver.replay /logs/cell/run --slots 0

The suite's `python -m ternfield.replay` gives a replayed session the job's own budget. An attempt that made no
more calls than that replays there as it is; one that made more needs this module, which is the suite's replay
with the session's budget set to the attempt's.
"""

import json
import sys
from pathlib import Path

import ternfield.replay as suite_replay

from .attempt import BUDGET_FILE


def main() -> None:
    run_dir = next((arg for arg in sys.argv[1:] if not arg.startswith("-")), None)
    marker = Path(run_dir or ".") / BUDGET_FILE
    factor = json.loads(marker.read_text())["call_budget_factor"] if marker.exists() else 1
    session_class = suite_replay.AgentSession

    def session(*args, **kwargs):
        made = session_class(*args, **kwargs)
        made.budget *= factor
        return made

    suite_replay.AgentSession = session
    suite_replay.main()


if __name__ == "__main__":
    main()
