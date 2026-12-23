# ternfield/shop_change_part-l4

One job of the Ternfield Robotics robot suite as a Harbor task: job `shop_change_part` on public layout 4, with
4000 tool calls and 5400 s of cell time.

- `instruction.md`: the suite's system text and job text, and how to reach the robot. The tool call budget is
  10 times the job's own (400): an agent here can run scripts.
- `environment/`: the agent's workspace (`main`: Python and the client `ternfield_robot.py`, nothing of the
  simulator) and the simulator (`sim`: a prebuilt image, `$TERNFIELD_SIM_IMAGE`).
- The verdict: after the agent's container has been stopped, Harbor runs the judge inside the simulator's
  container (`[[verifier.collect]]` in `task.toml`) and copies the simulator's records out (`/logs/cell`).
- `tests/`: the verifier's own container (`Dockerfile`) and `test.sh`, which copies the simulator's reward (1 or
  0) to `/logs/verifier/reward.txt` and its verdict (reason code, metrics, seal) to `/logs/verifier/details.json`.
- `solution/solve.sh`: has the suite's scripted reference do the job. The simulator refuses it unless
  `TERNFIELD_ALLOW_REFERENCE=1` is set in the environment `harbor` runs in.

This task holds no credential. With `TERNFIELD_SEAL_KEY` set in the environment `harbor` runs in, the simulator
seals its verdict with that key; `check_trials.py` of the release checks the seals.
