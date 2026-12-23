"""Exit 1 unless every trial under a Harbor jobs folder has the expected reward.

    python3 .github/count_rewards.py jobs --expect 1 --trials 20
"""

import argparse
import sys
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("jobs", type=Path)
parser.add_argument("--expect", type=float, required=True)
parser.add_argument("--trials", type=int, required=True)
args = parser.parse_args()

rewards = {p.parent.parent.name: float(p.read_text()) for p in args.jobs.rglob("verifier/reward.txt")}
wrong = sorted(name for name, reward in rewards.items() if reward != args.expect)
print(f"{len(rewards)} trials, {len(rewards) - len(wrong)} with reward {args.expect:g}")
if wrong or len(rewards) != args.trials:
    print(f"expected {args.trials} trials with reward {args.expect:g}; other reward: {wrong}")
    sys.exit(1)
