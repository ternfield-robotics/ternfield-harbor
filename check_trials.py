#!/usr/bin/env python3
"""Check the trials of Harbor job folders against the simulator's sealed verdicts.

    TERNFIELD_SEAL_KEY=... python3 check_trials.py jobs

Run it on the machine `harbor` ran on, with the key the trials ran with. Standard library only. For each trial
(a folder with Harbor's result.json) it reads the simulator's records, which Harbor copied out of the simulator's
container into artifacts/cell/, and reports:

    seal        valid       the verdict was written by a simulator that had the key, and nothing sealed has changed
                INVALID     the seal does not fit the key, the verdict, the call log, the task or the trial's time
                not sealed  the simulator ran without a key
                unchecked   the verdict has a seal but TERNFIELD_SEAL_KEY is not set here
                missing     there is no verdict from the simulator
    reward      Harbor's reward and the sealed one, and whether they are equal
    reference   yes if the scripted reference did the job (an oracle run), no otherwise

Exit code 0 if every trial has a valid seal and equal rewards, 1 otherwise.
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cellserver import seal as sealing  # noqa: E402  (standard library only)

KEY_NAME = "TERNFIELD_SEAL_KEY"
CELL = Path("artifacts/cell")
CLOCK_SLACK = timedelta(seconds=5)  # the container's clock and the host's are the same clock; whole seconds are sealed


def trials(root: Path) -> list[Path]:
    found = []
    for result in sorted(root.rglob("result.json")):
        try:
            data = json.loads(result.read_text())
        except ValueError:
            continue
        if isinstance(data, dict) and "trial_name" in data and "task_name" in data:
            found.append(result.parent)
    return found


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def check(trial: Path, key: bytes) -> dict:
    result = json.loads((trial / "result.json").read_text())
    rewards = (result.get("verifier_result") or {}).get("rewards") or {}
    row = {
        "trial": result["trial_name"], "task": result["task_name"], "harbor_reward": rewards.get("reward"),
        "sealed_reward": None, "seal": "missing", "reference": None, "problems": [],
    }  # fmt: skip
    verdict_file, log_file = trial / CELL / "verdict.json", trial / CELL / "calls.jsonl"
    try:
        seal = json.loads(verdict_file.read_text())["seal"]
        fields = {name: seal[name] for name in sealing.FIELDS}
    except (OSError, ValueError, KeyError, TypeError):
        row["problems"].append(f"no readable verdict in {CELL}")
        return row
    row["sealed_reward"] = fields["reward"]
    logged = log_file.is_file() and any('"source": "reference"' in line for line in log_file.read_text().splitlines())
    row["reference"] = bool(fields["reference"] or logged)
    if not seal.get("mac"):
        row["seal"] = "not sealed"
        return row
    if not key:
        row["seal"] = "unchecked"
        return row
    problems = row["problems"]
    if not sealing.valid(key, seal):
        problems.append("the seal does not fit the key and the sealed fields")
    if not log_file.is_file() or sealing.file_sha256(log_file) != fields["calls_sha256"]:
        problems.append("the call log is not the one that was sealed")
    if result["task_name"].split("/")[-1] != f"{fields['task']}-l{fields['layout']}":
        problems.append(f"sealed for {fields['task']}-l{fields['layout']}, not for this task")
    try:
        sealed_at, started, finished = _time(fields["sealed_at"]), _time(result["started_at"]), _time(result["finished_at"])
        if not started - CLOCK_SLACK <= sealed_at <= finished + CLOCK_SLACK:
            problems.append("sealed outside this trial's time")
    except (TypeError, ValueError, KeyError):
        problems.append("the times of the trial or of the seal cannot be read")
    if fields["reference"] != logged:
        problems.append("the seal and the call log disagree on the reference")
    row["seal"] = "INVALID" if problems else "valid"
    return row


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    key = os.environ.get(KEY_NAME, "").encode()
    rows = [check(trial, key) for trial in trials(Path(sys.argv[1]))]
    if not rows:
        print(f"no trials under {sys.argv[1]}")
        return 1
    if not key:
        print(f"{KEY_NAME} is not set: seals cannot be checked.")
    width = max(len(row["trial"]) for row in rows)
    bad = 0
    for row in rows:
        equal = row["sealed_reward"] is not None and row["harbor_reward"] is not None and float(row["harbor_reward"]) == float(row["sealed_reward"])
        ok = row["seal"] == "valid" and equal
        bad += not ok
        reference = {True: "yes", False: "no", None: "?"}[row["reference"]]
        print(
            f"{row['trial']:<{width}}  seal {row['seal']:<10}  reward harbor {row['harbor_reward']} sealed {row['sealed_reward']} "
            f"{'equal' if equal else 'NOT EQUAL'}  reference {reference}  {'ok' if ok else 'NOT OK'}"
        )
        for problem in row["problems"]:
            print(f"{'':<{width}}  - {problem}")
    counts = {state: sum(row["seal"] == state for row in rows) for state in ("valid", "INVALID", "not sealed", "unchecked", "missing")}
    print(f"{len(rows)} trials: " + ", ".join(f"{count} {state}" for state, count in counts.items() if count) + f"; {len(rows) - bad} ok, {bad} not ok")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
