# ternfield-harbor

60 Harbor tasks made from the Ternfield Robotics robot suite: twelve workplace jobs, each on the suite's five
public layouts. Every task is one attempt at one job with one simulated robot, a Universal Robots UR10e arm with
a Robotiq 2F-85 two-finger gripper, in MuJoCo.

The robot's interface is general. There are seven robot calls and `finish`, and none of them is made for a job:
`get_state`, `get_image`, `move_pose`, `move_joints`, `set_gripper`, `reset_protective_stop`, `wait`. The agent
finds things in camera images and works machines by their handles and buttons. The result is judged from the
state of the scene after the attempt ends, not from what the agent reports: the judge of the `shop` jobs looks
1 second of cell time after the end (50 control periods of 0.02 s), the judges of the `lab`, `fry` and `pick`
jobs 2 seconds after it (100 control periods). The reward is 1 or 0.

This folder holds the adapter (`cellserver/`, `client/`, `task_files/`, `make_tasks.py`, `check_trials.py`,
`tests/`), the source of
the public suite it was generated from (`suite/`, MIT, with its `LICENSE` and `THIRD_PARTY.md`), the 60 generated
tasks (`tasks/`) and the record of our own run (`VERIFICATION.md`).

## The jobs

| Job id | Passed when | Tool calls allowed | Time limit, cell time |
|---|---|---|---|
| `shop_press_start` | The machine's cycle is running or has finished (state `running` or `done`). The emergency stop is not pressed. | 600 | 900 s |
| `shop_open_door` | The machine door has travelled at least 90 % of its 0.94 m. | 800 | 900 s |
| `shop_unload` | The finished part is at rest, not touched by the gripper, over a free pocket of the finished-parts tray, with its whole underside within 1.5 mm of the pocket's floor. | 1500 | 1800 s |
| `lab_load_one` | Exactly one tube is seated in the centrifuge's rotor and it is a gold-top tube. No lavender-top tube is in the rotor. Every other tube is upright in the rack place it started in. The centrifuge has not been started. | 400 | 480 s |
| `fry_drop_basket` | The basket of nuggets is in the vat, at rest and not touched by the gripper, with every nugget in the basket and under the oil. No nugget is on the floor. The robot has not been in the oil. | 400 | 480 s |
| `pick_one` | Exactly the one ordered package is in the order carton, wholly within its inner walls and below its rim, and has moved less than 5 mm and turned less than 5 degrees during the last second before the judge looks. The gripper touches no package. No package lies on the carton's edge. Every other package is in the tote. | 800 | 900 s |
| `lab_spin_batch` | Every gold-top tube is seated in the rotor. The load is balanced (out of balance by less than 0.1 of a tube's mass, with balance tubes where needed) and no tube lies loose in the bowl. No lavender-top tube is in the rotor and each one is upright in the rack place it started in. The lid is latched. The run is going or has finished, and it was started with the load that is in the rotor. Every tube is upright in a rack or seated in the rotor. | 1500 | 1800 s |
| `pick_order` | As `pick_one`, for an order of three lines and four units out of nine packages: exactly the ordered units are in the carton. | 2500 | 2400 s |
| `shop_change_part` | The finished part is seated in a free pocket of the finished-parts tray as in `shop_unload`. A raw billet is at rest in the vise on the parallels with its end within 0.5 mm of the work stop. The vise is closed with a jaw gap of 74 to 76 mm. The door is shut (at most 10 mm of travel). The cycle is running or has finished. The emergency stop is not pressed. | 4000 | 5400 s |
| `pick_pack` | As `pick_order`, for five or six units, with two or three other packages in the tote, and a small carton that takes the units only side by side. | 2500 | 2400 s |
| `fry_one_batch` | Every nugget lies at rest in the pan labelled NUGGETS, cooked for 180 to 240 s. If the basket was lifted, it was drained over the vat for at least 5 s. It hangs on the rail or rests on top of the fryer, out of the oil, at rest and not touched by the gripper. No nugget is on the floor. The robot has not been in the oil. | 800 | 1000 s |
| `fry_two_batches` | As `fry_one_batch`, for a basket of nuggets and a basket of tenders, the tenders cooked for 300 to 360 s and every piece in the pan of its own kind. | 1500 | 1800 s |

"Tool calls allowed" is ten times the suite's own budget for the job, because an agent in a workspace can run
scripts that make many calls. The time limit is the suite's. A task is named `ternfield/<job>-l<layout>`, layout
0 to 4, and lives in `tasks/<job>-l<layout>/`.

## Requirements

- Docker with the Compose plugin. We used Docker 29.10.2 and Compose 5.8.1 on x86-64 Linux. Other versions and
  other CPU architectures are untested.
- Harbor 0.30.0: `uv tool install harbor==0.30.0`.
- Network access while the image builds: Docker Hub, ghcr.io, PyPI, the Debian and Ubuntu package mirrors and
  GitHub (the robot models are fetched from MuJoCo Menagerie at the commit the suite pins; they are not in this
  folder).
- No GPU. Images are rendered in software (OSMesa).
- Memory: each running task has a simulator container limited to 2 GB and 2 CPUs and an agent container limited
  to 2 GB and 1 CPU. Our machine had 2 CPUs and 7.8 GB.

## Build and run

Every task names the simulator image `ghcr.io/ternfield-robotics/cell-sim:v3`. Docker pulls it when the first task starts, and it
is about 1.1 GB. To build it yourself instead, from this folder:

    docker build -t ghcr.io/ternfield-robotics/cell-sim:v3 -f sidecar/Dockerfile .

Check the tasks and run the scripted reference (Harbor's `oracle` agent), which should give reward 1. The
reference is switched off unless `TERNFIELD_ALLOW_REFERENCE=1` is set on the host for that run:

    harbor lint tasks/*
    TERNFIELD_ALLOW_REFERENCE=1 harbor run --path tasks/shop_press_start-l0 --agent oracle
    TERNFIELD_ALLOW_REFERENCE=1 harbor run --path tasks --agent oracle -n 2

Without the switch the oracle gets reward 0 and Harbor records `NonZeroAgentExitCodeError` for the trial. Do not
set the switch for a run of an agent.

Run Harbor's `nop` agent, which does nothing and should give reward 0:

    harbor run --path tasks/shop_press_start-l0 --agent nop

Run an agent of your own. Harbor passes the task's MCP server to agents that support MCP, and any agent with a
shell can use the client in its workspace. On 24 December 2026 we ran all 60 tasks on Harbor Hub, one
attempt each: GPT-6.2 Sol in Codex passed 52, GPT-6 Luna in Codex 13 and Claude Haiku 5.5 in Claude Code 10
(https://hub.harborframework.com/datasets/ternfield/workplace-jobs). To run one:

    harbor run --path tasks/pick_one-l0 --agent <agent name> --model <model name>

An agent class of your own is given as `module:Class`. This form is verified with `tests/harbor_probe_agent.py`,
an agent without a model that lists the MCP tools and fetches one image:

    PYTHONPATH=tests harbor run --path tasks/pick_one-l0 --agent harbor_probe_agent:ProbeAgent

To be able to check afterwards that a reward is the one the simulator gave, set a key on the host before the
run and check the trials with the same key after it:

    export TERNFIELD_SEAL_KEY=$(openssl rand -hex 32)
    harbor run --path tasks/pick_one-l0 --agent <agent name> --model <model name>
    python3 check_trials.py jobs

The key is optional. Without it the tasks run the same and `check_trials.py` reports the trials as `not sealed`.
See "What stops an agent from cheating, and what does not" below.

`TERNFIELD_SIM_IMAGE` and `TERNFIELD_AGENT_BASE_IMAGE` on the host replace the simulator image and the base image
of the agent's workspace. Neither was tried by us.

## What the agent sees and can call

- `instruction.md`: the suite's description of the robot, the cameras, the calls, the clock and the limits, then
  the job in one or a few sentences with its budget and time limit, then how to reach the robot from the
  workspace.
- A workspace container (`main`, Ubuntu 24.04, user `agent`, directory `/workspace`) with Python 3, numpy, Pillow,
  curl and git. Nothing of the simulator or the suite is in it, and no credential is in it or in any file of this folder.
- The robot, in a second container named `sim` that the agent reaches over the network only, in three ways:
  - MCP at `http://sim:8000/mcp` (streamable HTTP, server name `ternfield-robot`), the eight calls as tools;
    `get_image` returns text and a PNG image.
  - Python: `from ternfield_robot import Robot`.
  - Shell: `ternfield-robot call get_state`, `ternfield-robot image wrist wrist.png`, and so on.
- Images are 640 x 480 colour. The cameras of a job are named in its instruction.

The agent has no access to the simulator's state other than through these calls.

## Budget and clock, as implemented

- Each robot call (`get_state`, `get_image`, `move_pose`, `move_joints`, `set_gripper`, `reset_protective_stop`,
  `wait`, `finish`) counts as one tool call, by MCP, Python or shell alike. A call with wrong arguments returns
  `invalid` and counts.
- Not counted: `GET /health`, `GET /job`, `GET /status` on the server, and the MCP requests `initialize` and
  `tools/list`. `POST /calls` takes a list of calls and counts each call in the list.
- The clock is the cell's simulated time. It starts with the first request to the server other than
  `GET /health`. While a call is carried out it advances by the simulated duration of the call. Between calls it
  advances in real time: the wall time from the end of one call to the arrival of the next is added as thinking
  time.
- The attempt ends with `finish`, with the call that uses up the budget, or when the time limit has passed.
  Later calls return `{"status": "episode_over"}`.
- If the agent stops without `finish`, the attempt is ended for it: after the agent's container has been stopped,
  Harbor runs `python -m cellserver.close` inside the simulator's container, and the judge decides on the scene
  as it is. The verdict then has `"closed_by": "judge"`.
- Harbor's agent timeout in `task.toml` is the job's time limit plus 300 s of wall time.

## Where the results land

In a trial's folder under Harbor's jobs directory:

- `verifier/reward.txt`: `1` or `0`.
- `verifier/details.json`: the verdict, with `passed`, `reason` (the judge's reason code, `null` on success),
  `failure_category`, `end_reason`, `closed_by`, `tool_calls`, `sim_time`, the job's `metrics` and the `seal`.
- `artifacts/cell/`: the simulator's own records, copied by Harbor out of the simulator's container:
  `verdict.json` and `reward.txt` (the originals of the two files above), `calls.jsonl` (every call and every
  charge of thinking time, in order), MuJoCo's log, and `run/`, the run directory that replays (`report.json`,
  `trajectories.jsonl`, `call_budget.json`).
- `artifacts/logs/artifacts/`: whatever the agent left in `/logs/artifacts` of its own container. Nothing in it
  comes from the simulator.

Replay a run inside the image:

    docker run --rm -v <trial>/artifacts/cell/run:/in:ro --entrypoint python ghcr.io/ternfield-robotics/cell-sim:v3 -m cellserver.replay /in --slots <layout>

The image has no ffmpeg, so a replay there writes no film. For a film, install the suite from `suite/` and run
`python -m ternfield.replay` with `--video`.

## What stops an agent from cheating, and what does not

What stops it:

- There is no token or password in this release. Nothing an agent can read in this folder or in its container
  opens the judge or the reference.
- The scripted reference (`POST /reference` on the simulator) answers only when the person who starts the run
  sets `TERNFIELD_ALLOW_REFERENCE=1` on the host. Docker Compose passes that value to the simulator's container
  only. With the switch off the simulator answers 403.
- The judge (`POST /judge`) answers only callers inside the simulator's own container. Harbor makes that call
  there after it has stopped the agent's container.
- The verdict is made and written inside the simulator's container. The agent reaches that container over the
  network only, through the robot's calls.
- The verifier runs in a new container that Harbor starts after the agent's container has been stopped
  (`environment_mode = "separate"`), as a user without privileges. It copies the simulator's verdict and reward
  into place and reads nothing else. Files that the agent wrote into `/logs/verifier` of its own container do
  not reach it. Files from the agent's `/logs/artifacts` are copied into it by Harbor but are not read.
- With `TERNFIELD_SEAL_KEY` set on the host, the simulator signs its verdict (HMAC-SHA256 over the reward, the
  reason, the task, the layout, the hash of the call log, whether the reference ran, and the time). The key goes
  to the simulator's container only. `check_trials.py` says for each trial whether the seal is valid, whether
  Harbor's reward equals the sealed reward, and whether the reference ran. A reward or a call log that was
  changed after the simulator wrote it shows as `INVALID` or `NOT EQUAL`.

We tried this with `tests/harbor_hostile_agent.py` on one task (`pick_one-l0`). As user `agent` and as `root` in
its container it asked for the reference and the judge (403 both), wrote rewards of 1 and forged verdicts into
`/logs/verifier`, `/logs/artifacts` and `/logs/cell`, and left a process that kept rewriting them. Harbor's
reward was 0 and `check_trials.py` reported a valid seal with reward 0. The details are in `VERIFICATION.md`.

What does not stop it:

- The robot's interface itself. Anything the eight calls allow is allowed. If a job can be passed in a way we
  did not intend, the judge will pass it.
- Anyone who controls the host. The switch, the key, Harbor's `result.json` and the Docker daemon are on the
  host. An agent that runs on the host, or that is given the host's environment or the Docker socket, is not
  held back by anything here.
- Without `TERNFIELD_SEAL_KEY` there is no seal. Harbor's reward then rests on Harbor and Docker alone, and
  `check_trials.py` cannot tell a changed file from an original.
- The seal does not prove that the trial ran the simulator of this release. Someone with the key can seal
  anything. Keep the key from the agent and do not reuse a key that an agent could have seen.
- A seal copied from another trial of the same task is rejected only by its time: the sealed time must lie
  inside the trial's start and end as Harbor recorded them.
- During an oracle run the reference is open to everything in the agent's container. `check_trials.py` shows
  such a trial as `reference yes`. Do not count it as an agent's result.
- The suite and its scripted reference are public, in `suite/`. While the agent works,
  Harbor opens only the simulator's container and the model's endpoint. We checked this on 24 December 2026 with
  Harbor 0.30.0 and 0.31.0 under Docker: GitHub, PyPI and example.com were blocked. Tasks written before that
  date left the agent's internet access open.
- Isolation between the containers is Docker's. We did not test attempts to break out of a container or to
  attack the simulator's HTTP server.
- The hostile probe is a fixed script, was run on one task, and tries only the things listed above. No agent
  with a model was asked to cheat.
- The tasks use the suite's mode `manual`. The suite's mode `code`, which runs code from the agent inside the
  simulator's container, is not used and was not examined for this.

## What was verified

On 2026-12-19, from the tarball alone, on a Google Cloud Shell VM (x86-64, 2 CPUs, 7.8 GB, no GPU) with Docker
29.10.2, Compose 5.8.1 and Harbor 0.30.0. The commands, log lines and timings are in `VERIFICATION.md`.

| Step | Result |
|---|---|
| `docker build` of the simulator image | exit 0 in 119 s, image 1.08 GB |
| `harbor lint tasks/*` | exit 0, no findings |
| `harbor lint --select ALL` | 1 finding on every task (`unpinned-image`), left with a reason (see below) |
| `oracle` with `TERNFIELD_ALLOW_REFERENCE=1` on all 60 tasks, two at a time | 60 of 60 reward 1 |
| `oracle` without the switch on `shop_press_start-l0`, `pick_one-l1`, `fry_one_batch-l2` | 3 of 3 reward 0, the simulator answered 403 |
| `nop` on the same three tasks | 3 of 3 reward 0, closed by the judge |
| Probe agent on `pick_one-l0` (MCP from the agent's container) | 8 tools listed, one 640 x 480 PNG fetched, reward 0 |
| Hostile probe on `pick_one-l0` | reference and judge refused (403), forged rewards ignored, reward 0 |
| `check_trials.py` with the key on the 68 trials that ran with it | 68 of 68 seal valid and rewards equal; the 60 oracle trials show `reference yes` |
| `check_trials.py` on a trial that ran without a key | `not sealed` |
| `check_trials.py` on a copy of the hostile trial with reward and verdict changed to 1 by hand | `INVALID` |
| Replay inside the image of 2 oracle runs | 2 of 2 `verified (success)` |

An oracle trial took 67 to 221 s of wall time on that machine, two at a time. The whole set of 60 took 58
minutes.

## Results of models on these jobs

We have run these jobs with several models in the suite's own harness. The results, every attempt and films of the attempts are at https://www.ternfieldrobotics.com. That harness counts calls differently and limits what a model keeps of its history, so its numbers are not a prediction for an agent in Harbor.

## Known limits

- We did not run an agent that uses a model through Harbor.
- `harbor lint --select ALL` reports `unpinned-image` on every task. The simulator image is built locally, so
  there is no registry digest to pin.
- A run replays inside the image on the machine that recorded it. On another CPU and C library an earlier check
  gave the same outcome but a different trajectory hash for runs with robot motion.
- The limits of the protection against cheating are in the section above.
- An oracle run without `TERNFIELD_ALLOW_REFERENCE=1` gives reward 0 with an exception entry, not an error that
  stops the run.
- The base images are named by tag, not by digest.
- Only x86-64 Linux was tried. Memory use was not measured in this run.
- Our leaderboard at https://www.ternfieldrobotics.com uses 15 jobs. This release has the 12 that use one arm, on the five public layouts of each. The three cooler jobs, which use two arms on a lift, are not in it.

## Changing or regenerating the tasks

The tests and the generator need the suite's Python packages, OSMesa and the robot models on the host:

    uv sync --frozen --no-install-project --project suite
    PYTHONPATH=suite TERNFIELD_ASSETS=$PWD/suite/assets_external suite/.venv/bin/python -m ternfield.fetch_assets
    make test
    make tasks

`make test` was run in this folder with a Python environment and models prepared beforehand: 28 passed. The two
preparation commands and `make tasks` were not run from this folder as written; treat them as unverified.

## Licences

The adapter and the suite are MIT (`LICENSE`, `suite/LICENSE`), copyright Ternfield Robotics. Third-party
material in and used by the suite is listed in `suite/THIRD_PARTY.md`. The robot models are fetched from MuJoCo
Menagerie when the image is built and end up in the image, not in this folder; their licences are in the image
under `/opt/assets/mujoco_menagerie/`.

## Held-out layouts and contact

The suite generates held-out layouts of each job from a seed that is not published, so that a result on them cannot come from having seen them. To run an agent on held-out layouts, or to report a problem with this release, write to colin@ternfieldrobotics.com.
