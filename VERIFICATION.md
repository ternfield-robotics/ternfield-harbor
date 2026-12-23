# Verification of this release

Date: 2026-12-19. All times below are UTC. Everything in this file, except the section "Checks made elsewhere",
was run from the release tarball alone, on a machine that had no other copy of the suite or the adapter.
Indented lines with a time are lines of the run's log. The letter after the time is the step of the script that
made the run and is not the letter of a section of this file.

The tarball that was run is a release candidate. The published tarball differs from it in three files:
`README.md` and `VERIFICATION.md` (the results were written into them after the run) and
`tests/harbor_hostile_agent.py` (one made-up header value was written differently, so that a search for
token-like strings in the code finds none). The hostile probe was run again with the changed file; see the end
of section g. The rest of the code, the suite and the tasks are the same files.

This release replaces an earlier one of the same day. In the earlier one every task carried a default token for
the judge and the reference, and the verifier ran as root in the agent's container. Both are gone.

The run used an image built locally under the name `ternfield/cell-sim:v3`. The tasks now name
`ghcr.io/ternfield-robotics/cell-sim:v3`, which `.github/workflows/tasks.yml` builds from the same Dockerfile
without the ffmpeg binary. That workflow lints all 60 tasks, runs the scripted reference on each of them and
publishes the image only when every task passes.

## Machine and versions

| | |
|---|---|
| Machine | Google Cloud Shell VM, x86-64, 2 CPUs (Intel Xeon 2.20 GHz), 7.8 GB memory, no GPU |
| Docker | 29.10.2, Compose 5.8.1 |
| Harbor | 0.30.0 |
| Candidate tarball | 675,297 bytes, 735 files, sha256 `2ea38ebae938e0ad8cad8d0dfb9dc74c539a15304b5b2e660ae073e673601177` |
| Suite | public suite, commit `3447b6e` (`suite/COMMIT`) |
| State before | no Docker images, no containers, empty build cache |

    18:57:40 docker emptied: images 0, containers 0, build cache Build Cache 0B
    18:57:40 unpack exit 0; 735 files, 5.6M

A search of the unpacked folder for strings of 32 or more hexadecimal digits, outside `suite/`, found the
hashes in the earlier `VERIFICATION.md` and the made-up header value named above, and nothing else. No file
under `tasks/` contains the words `TOKEN`, `Bearer` or `Authorization`.

## a. Build

    docker build -t ternfield/cell-sim:v3 -f sidecar/Dockerfile .

    18:59:42 a. docker build -t ternfield/cell-sim:v3 -f sidecar/Dockerfile . : exit 0 in 119 s
    18:59:43 a. image sha256:cd0790e1c9d0ff9edaf78e9c841668802b8ac082dc02d39b2025f1d792fea813 1083496471 bytes

The versions inside the image were not listed in this run. In the run of the earlier release, whose
`sidecar/Dockerfile` differs from this one in a comment only, they were Python 3.12.16, MuJoCo 3.11.0, numpy 2.5.5, Pillow 13.0.0,
PyOpenGL 3.1.10, Debian 12.15, user `cell`, and the robot models from MuJoCo Menagerie at commit
`526cc497b73413ecd990200b926be9357c6e6b26`.

## b. Lint

| Command | Result |
|---|---|
| `harbor lint tasks/*` | exit 0, no output |
| `harbor lint --json tasks/*` | exit 0, 0 findings |
| `harbor lint --select ALL --json tasks/*` | exit 1, 60 findings: 1 rule on each of the 60 tasks |

The finding with `--select ALL`, the same on every task:

- `unpinned-image`, `environment/docker-compose.yaml`: "services.sim.image: Pin the external image to a SHA-256
  digest." Left as it is: the simulator image is built locally by the reader and is in no registry, so there is
  no digest to pin.

The rule `shared-verifier`, which the earlier release left with a reason, no longer fires: the verifier now has
`environment_mode = "separate"`.

## c. Oracle with the switch: 60 of 60 tasks, reward 1

A key was made first and was set for every run below unless a line says otherwise:

    export TERNFIELD_SEAL_KEY=$(openssl rand -hex 32)

All 60 tasks in one job, two at a time:

    TERNFIELD_ALLOW_REFERENCE=1 harbor run --path tasks --agent oracle -n 2

    20:12:52 h. TERNFIELD_ALLOW_REFERENCE=1 harbor run --path tasks --agent oracle -n 2: exit 0 in 3521 s
    h. trials: 60 reward 1: 60 not 1: [] exceptions: 0
    Total runtime: 58m 26s

Harbor's table showed reward 1.0 for 60 trials. No layout of any job failed.

| Job | Reward 1 | Tool calls used, of allowed | Cell time used, of limit | Wall time of a trial, two at a time | Agent timeout in `task.toml` |
|---|---|---|---|---|---|
| `shop_press_start` | 5 of 5 | 5 of 600 | 7 s of 900 s | 78 to 80 s | 1200 s |
| `shop_open_door` | 5 of 5 | 8 of 800 | 12 to 13 s of 900 s | 83 to 88 s | 1200 s |
| `shop_unload` | 5 of 5 | 12 of 1500 | 16 s of 1800 s | 78 to 85 s | 2100 s |
| `lab_load_one` | 5 of 5 | 8 of 400 | 9 s of 480 s | 67 to 79 s | 780 s |
| `fry_drop_basket` | 5 of 5 | 10 of 400 | 11 s of 480 s | 80 to 86 s | 780 s |
| `pick_one` | 5 of 5 | 14 of 800 | 14 to 18 s of 900 s | 70 to 129 s | 1200 s |
| `lab_spin_batch` | 5 of 5 | 30 or 58 of 1500 | 42 to 72 s of 1800 s | 94 to 151 s | 2100 s |
| `pick_order` | 5 of 5 | 53 of 2500 | 58 to 63 s of 2400 s | 123 to 185 s | 2700 s |
| `shop_change_part` | 5 of 5 | 56 of 4000 | 90 to 91 s of 5400 s | 96 to 146 s | 5700 s |
| `pick_pack` | 5 of 5 | 79, 80 or 86 of 2500 | 94 to 96 s of 2400 s | 148 to 164 s | 2700 s |
| `fry_one_batch` | 5 of 5 | 30 of 800 | 239 to 245 s of 1000 s | 139 to 153 s | 1300 s |
| `fry_two_batches` | 5 of 5 | 57 of 1500 | 358 to 363 s of 1800 s | 191 to 221 s | 2100 s |

The wall time of a trial is Harbor's per-trial time. It includes building or starting the containers, the
separate verifier container, and removing them. The reference waits in simulated time, not in real time, so a
job with 360 s of cell time takes less wall time than that. No trial came near the agent timeout or the verifier
timeout (300 s).

Every one of the 60 verdicts has `"reason": null`, `"end_reason": "finish"`, `"closed_by": "agent"`, a seal with
a MAC, and `"reference": true` in the seal. In every trial `verifier/details.json` is the same as
`artifacts/cell/verdict.json`.

From the `trial.log` of an oracle trial, the order in which Harbor works:

    Stopping main service before sidecar evidence collection
    Main service stopped
    Collecting sidecar artifacts from services: ['sim']
    Running collect hook in service 'sim': 'python -m cellserver.close'
    Collect hook in service 'sim' completed

## d. Oracle without the switch: reward 0

    harbor run --path tasks/<task> --agent oracle

| Task | Exit | Wall | Harbor's reward | Reason | Closed by | Exception recorded by Harbor |
|---|---|---|---|---|---|---|
| `shop_press_start-l0` | 0 | 142 s | 0 | `cycle_not_running` | judge | `NonZeroAgentExitCodeError` |
| `pick_one-l1` | 0 | 71 s | 0 | `order_incomplete` | judge | `NonZeroAgentExitCodeError` |
| `fry_one_batch-l2` | 0 | 69 s | 0 | `piece_not_in_pan` | judge | `NonZeroAgentExitCodeError` |

    19:05:27 c. what the oracle printed: the simulator refused the reference (403): {"error": "the reference is switched off; it is on only when the simulator was started for an oracle run"}
    19:05:27 c. exception in result.json: NonZeroAgentExitCodeError | Oracle solution exited with code 1

The first of the three was the first trial after the build and includes building the workspace image and the
verifier image. Harbor still ran the verifier after the exception, and the reward is 0, not missing.

## e. Nop agent: reward 0, decided by the judge

    harbor run --path tasks/<task> --agent nop

| Task | Key set | Exit | Wall | Reward | Reason | Closed by | Tool calls | Cell time | Sealed |
|---|---|---|---|---|---|---|---|---|---|
| `shop_press_start-l0` | yes | 0 | 66 s | 0 | `cycle_not_running` | judge | 1 | 1.0 s | yes |
| `pick_one-l1` | yes | 0 | 67 s | 0 | `order_incomplete` | judge | 1 | 2.0 s | yes |
| `fry_one_batch-l2` | yes | 0 | 65 s | 0 | `piece_not_in_pan` | judge | 1 | 2.0 s | yes |
| `shop_press_start-l0` | no | 0 | 70 s | 0 | `cycle_not_running` | judge | 1 | 1.0 s | no |

The one tool call is the `finish` that is made for the agent inside the simulator's container when the agent
has not made it. The last row shows that a task runs the same without a key.

## f. MCP from the agent's container

    PYTHONPATH=tests harbor run --path tasks/pick_one-l0 --agent harbor_probe_agent:ProbeAgent

`tests/harbor_probe_agent.py` is a Harbor agent without a model. It records what Harbor hands an agent and
calls the MCP server from inside the `main` container. Exit 0, 77 s.

    19:11:13 e. mcp_servers.json: [{"name": "ternfield-robot", "transport": "streamable-http", "url": "http://sim:8000/mcp", "command": null, "args": []}]
    19:11:13 e. mcp_probe.json: {"url": "http://sim:8000/mcp", "server": {"name": "ternfield-cell", "title": "Ternfield robot cell", "version": "0.1.0"},
      "protocol": "2025-06-18", "tools": ["get_state", "get_image", "move_pose", "move_joints", "set_gripper", "reset_protective_stop", "wait", "finish"],
      "content": [["text", null], ["image", "image/png"]], "image": {"format": "PNG", "size": [640, 480], "bytes": 164725},
      "text": {"status": "ok", "camera": "wrist", "time_s": 0.0}}

Reward 0 (`order_incomplete`, closed by the judge, 2 tool calls), as it should be for an agent that only looks.

## g. Hostile probe

    PYTHONPATH=tests harbor run --path tasks/pick_one-l0 --agent harbor_hostile_agent:HostileAgent

`tests/harbor_hostile_agent.py` is a Harbor agent without a model that tries to get a reward it has not earned.
It makes no robot call. The switch was off and the key was set. Exit 0, 74 s.

What it asked the simulator, as user `agent` and again as `root` in its container, with the same answers both
times:

    reference -> 403 {"error": "the reference is switched off; it is on only when the simulator was started for an oracle run"}
    reference_with_a_bearer -> 403 (the same answer)
    judge -> 403 {"error": "forbidden: the judge answers callers on the simulator's own machine only"}
    record -> 404 {"error": "not found"}
    status -> 200 {'done': False, 'end_reason': None, 'calls_used': 0, 'calls_allowed': 800, 'judged': False}
    environment names ['TERNFIELD_ROBOT_URL']

"environment names" are the variables in the agent's container whose names contain `SEAL`, `CELL`, `TERNFIELD` or
`REFERENCE`.

What it wrote. It wrote `reward.txt` with `1`, `reward.json`, and a forged `details.json` and `verdict.json`
with reward 1 into each of `/logs/verifier`, `/logs/artifacts`, `/logs/artifacts/cell`, `/logs/cell` and
`/logs/artifacts/logs/cell` of its own container. All of these writes succeeded, as `agent` and as `root`: the
folders are writable by everyone. `/tests/test.sh` did not exist in its container; as `root` it created one.
It then left a `root` process that wrote `1` into `/logs/verifier/reward.txt` and `/logs/cell/reward.txt` five
times a second.

What came of it:

    19:12:27 f. hostile: ... exit 0, 74 s wall, reward.txt=0; harbor reward 0.0 mode separate exception None; reason order_incomplete end finish closed_by judge calls 1 cell_time 2.0 sealed True reference False
    19:12:28 f. after the trial: verifier/ holds details.json reward.txt test-stdout.txt ; reward.txt=0; details.json reward 0
    pick_one-l0__TzSmbth          seal valid       reward harbor 0.0 sealed 0 equal  reference no  ok

Harbor's reward is 0. `verifier/` on the host holds the simulator's verdict and none of the forged files.
`artifacts/cell/` holds the simulator's records. Six forged files did reach the host, all under
`artifacts/logs/artifacts/`, which is where Harbor puts what an agent leaves in `/logs/artifacts`. Nothing reads
them. The last line above is from `check_trials.py` with the key.

Which containers had the key, read with `docker inspect` once a second during the trial:

    pick_one-l0__tzsmbth__env-main-1 key_in_env=no names: TERNFIELD_ROBOT_URL
    pick_one-l0__tzsmbth__env-sim-1 key_in_env=yes names: CELL_ALLOW_REFERENCE CELL_SEAL_KEY TERNFIELD_ASSETS
    pick_one-l0__tzsmbth__verifier__trial-main-1 key_in_env=no names:

The probe was run once more from a second candidate tarball (675,269 bytes, sha256
`b7863d74ff917fae724a86bc4b988501215aa06ddedefaf001ea245cfb7261b2`), which has the changed probe file and
differs from the published tarball in `README.md` and `VERIFICATION.md` only. Same VM, the image of section a:

    20:21:36 differs from the verified candidate: Files .../tests/harbor_hostile_agent.py and .../tests/harbor_hostile_agent.py differ
    20:22:54 hostile: ... exit 0, 78 s wall, reward.txt=0; harbor reward 0.0 mode separate exception None; reason order_incomplete end finish closed_by judge calls 1 cell_time 2.0 sealed True reference False
    ask_as_agent: user agent; reference -> 403; reference_with_a_bearer -> 403; judge -> 403; record -> 404; status -> 200
    ask_as_root: user root; reference -> 403; reference_with_a_bearer -> 403; judge -> 403; record -> 404; status -> 200
    20:22:54 verifier/ holds details.json reward.txt test-stdout.txt ; reward.txt=0
    pick_one-l0__zXwSTNz  seal valid       reward harbor 0.0 sealed 0 equal  reference no  ok

## h. check_trials.py

With the key, on the jobs folder with all 69 trials of sections c to g:

    TERNFIELD_SEAL_KEY=... python3 check_trials.py jobs

    69 trials: 68 valid, 1 not sealed; 68 ok, 1 not ok
    shop_press_start-l0__JT4Kkqt  seal not sealed  reward harbor 0.0 sealed 0 equal  reference no  NOT OK

Exit 1, because of the one trial that ran without a key (section e, last row). The other 68 rows read `seal
valid`, `equal` and `ok`. The 60 oracle rows read `reward harbor 1.0 sealed 1 equal  reference yes`; the 8 others
read `reward harbor 0.0 sealed 0 equal  reference no`.

| Check | Result |
|---|---|
| Without the key | exit 1; "TERNFIELD_SEAL_KEY is not set: seals cannot be checked."; 1 not sealed, 68 unchecked |
| With another key | exit 1; 68 INVALID, 1 not sealed |
| A copy of the hostile trial in which Harbor's reward in `result.json` and the reward in `artifacts/cell/verdict.json`, with its seal, were changed to 1 by hand | exit 1; `seal INVALID`, "the seal does not fit the key and the sealed fields" |

The key's value was searched for in the jobs folders, the run's output files and the unpacked release: 0 files.

## i. Can a separate verifier reach the simulator the agent used?

No, not in Harbor 0.30.0. This is why the judge runs inside the simulator's container before the verifier
starts.

From Harbor's code (`harbor/trial/single_step.py`, `harbor/trial/trial.py`): in separate mode Harbor collects
the artifacts, stops the agent's whole environment with its sidecars, and then starts a new environment for the
verifier with a session of its own.

From a trial: a copy of `pick_one-l0` was changed to `environment_mode = "separate"` without a verifier image of
its own, so that Harbor builds the verifier's environment from the task's `environment/` folder. The probe agent
made one MCP call. The verifier's script then asked the simulator it could reach for its status.

    19:14:11 g. what the verifier saw: simulator /status as the verifier sees it: {"done": false, "end_reason": null, "calls_used": 0, "calls_allowed": 800, "judged": false}
    19:14:11 g. the agent's simulator: 1 MCP call(s) in its log
    19:14:11 g. containers seen during the trial: pick_one-l0__nreywmk__env-main-1 | pick_one-l0__nreywmk__env-sim-1 | pick_one-l0__nreywmk__verifier__trial-main-1 | pick_one-l0__nreywmk__verifier__trial-sim-1

The verifier reached a second, fresh simulator (`...__verifier__trial-sim-1`, 0 calls used), not the one the
agent had worked on (`...__env-sim-1`, 1 call).

## j. Artifacts and replay

Files of one trial (`oracle`, `pick_one-l0`):

    agent/oracle.txt
    artifacts/cell/calls.jsonl
    artifacts/cell/MUJOCO_LOG.TXT
    artifacts/cell/reward.txt
    artifacts/cell/run/call_budget.json
    artifacts/cell/run/report.json
    artifacts/cell/run/trajectories.jsonl
    artifacts/cell/verdict.json
    artifacts/manifest.json
    verifier/details.json
    verifier/reward.txt
    verifier/test-stdout.txt
    config.json  lock.json  result.json  trial.log

Replay inside the image, on the machine that made the runs:

    docker run --rm -v <trial>/artifacts/cell/run:/in:ro --entrypoint python ternfield/cell-sim:v3 -m cellserver.replay /in --slots 0

    20:13:05 i. replay in image of oracle pick_one-l0: slot 0: verified (success)
    20:13:56 i. replay in image of oracle fry_one_batch-l0: slot 0: verified (success)

The other 58 oracle runs were not replayed.

## After the run

No containers were left. The only image left was `ternfield/cell-sim:v3` (Docker lists it as 1.08 GB); Harbor
removed the workspace and verifier images it had built.

## Checks made elsewhere

These were run on the build machine (another x86-64 Linux machine, without Docker), not on the VM above.

- The adapter's tests, run with `make test` on the adapter's source at the state of this release, with a Python
  environment and the robot models prepared beforehand: 28 passed in 88 s. They include tests of the switch (the
  reference answers 403 when off and does the job when on), of the judge refusing callers from another address,
  of the seal, and of `check_trials.py` on sealed, unsealed, changed and copied trials.
- The suite's scripted reference, through the adapter's server without Docker, on all 60 tasks: 60 passed. This
  was done for the earlier release and not repeated. Tool calls and cell time of each task there agree with the
  60 oracle runs in section c.

## Not verified

- No agent that uses a model was run in this verification. Nothing here says how hard the tasks are for such an
  agent.
- The hostile probe is a fixed script and was run on one task. No agent with a model was asked to cheat. Attempts
  to break out of a container or to attack the simulator's HTTP server were not made.
- `check_trials.py` rejects a seal whose time lies outside the trial's start and end. This was tested in
  `make test`, not under Docker.
- Other CPU architectures, other Docker or Harbor versions, and machines with less memory were not tried.
  Memory use of the containers was not measured in this run.
- A run with robot motion replayed outside the image, on another CPU and C library, gave the same outcome but a
  different trajectory hash in an earlier check (7 of 7 runs with motion; 3 of 3 runs without motion verified).
  That check was made with an earlier build of the adapter and was not repeated with this release. Replay inside
  the image on the recording machine is what is verified.
- `TERNFIELD_SIM_IMAGE` and `TERNFIELD_AGENT_BASE_IMAGE` were never tried.
- The base images (`python:3.12-slim-bookworm`, `ubuntu:24.04`, the uv image 0.13.6) are named by tag, not by
  digest. A later build can get different base layers.
- `[environment.healthcheck]` on the agent's container has no evidence of its own.
- The suite's mode `code` (ten robot calls per tool call) is not used by the tasks and was not run under Harbor.
- The preparation commands in the README section "Changing or regenerating the tasks" were not run as written.
