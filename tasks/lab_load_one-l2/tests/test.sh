#!/bin/bash
# The verifier. It runs in a container of its own, as an unprivileged user, after the agent's container has been
# stopped. It talks to nobody: the simulator wrote the verdict into its own container, Harbor copied those files
# out and put them here under /logs/cell. This script copies the reward and the verdict to where Harbor reads them.
# Without a verdict it writes no reward and fails: an attempt that could not be judged must not read as a failed
# attempt.
set -u
cell=${TERNFIELD_CELL_RECORDS:-/logs/cell}
out=${TERNFIELD_VERIFIER_LOGS:-/logs/verifier}
if [ ! -s "$cell/verdict.json" ] || [ ! -s "$cell/reward.txt" ]; then
    echo "no verdict from the simulator in $cell" >&2
    exit 1
fi
mkdir -p "$out"
cp "$cell/verdict.json" "$out/details.json"
cp "$cell/reward.txt" "$out/reward.txt"
echo "reward: $(cat "$out/reward.txt")"
