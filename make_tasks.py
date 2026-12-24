"""Write Harbor task folders for jobs of the Ternfield Robotics suite, one per job and public layout.

    python make_tasks.py --out tasks
    python make_tasks.py --out tasks --jobs pick_one --layouts 0 1 --mode manual

Run it with the suite's interpreter: the system text, the job text and the limits are taken from the suite by
`cellserver.attempt.job_texts`, which starts no simulator. Everything else a task carries is a file of
`task_files/` or of `client/`, copied as it is.
"""

import argparse
import json
import math
import shutil
import subprocess
from pathlib import Path

from cellserver.attempt import CALL_BUDGET_FACTOR, PUBLIC_LAYOUTS, job_texts

REPO = Path(__file__).resolve().parent
SHORT_JOBS = ("shop_press_start", "shop_open_door", "shop_unload", "lab_load_one", "fry_drop_basket", "pick_one")
LONG_JOBS = ("lab_spin_batch", "pick_order", "shop_change_part", "pick_pack", "fry_one_batch", "fry_two_batches")
JOBS = SHORT_JOBS + LONG_JOBS  # single-arm jobs with a scripted reference
COMPANY = "Ternfield Robotics"
SIM_IMAGE = "ghcr.io/ternfield-robotics/cell-sim:v3"  # built from sidecar/Dockerfile by .github/workflows/tasks.yml
AGENT_BASE = "ubuntu:24.04"
SIM_SERVICE, PORT = "sim", 8000
URL = f"http://{SIM_SERVICE}:{PORT}"
# Words that must not appear in anything a task publishes, one per line in `internal_names.txt` next to this file.
# The file is not part of a release; without it nothing is refused.
_NAMES = REPO / "internal_names.txt"
FORBIDDEN = tuple(line.strip().lower() for line in _NAMES.read_text().splitlines() if line.strip()) if _NAMES.is_file() else ()
START_ALLOWANCE_S = 300  # wall seconds on top of the cell's time limit: agent start-up and the simulator's own work
VERIFIER_TIMEOUT_S = 300  # for the simulator's judge (the collect hook) and for the verifier's script, each
VERIFIER_MEMORY_MB = 256  # the verifier's container copies two small files
SIM_CPUS, SIM_MEMORY_MB = 2, 2048  # measured: about 600 MB resident, one busy core

REACH = """## How to reach the robot

This section is not part of the job; it says how the calls above are made from this workspace.

The robot's calls are served by a machine named `{service}`. Each of these counts as one tool call:

- **MCP.** The server `ternfield-robot` at `{url}/mcp` (streamable HTTP) offers the calls above as tools.
  `get_image` returns the picture as image content.
- **Python.** `from ternfield_robot import Robot; robot = Robot()` then `robot.get_state()`,
  `robot.move_pose(position=[...], rotation_vector=[...], path="linear")` and so on. `robot.get_image("wrist",
  save="wrist.png")` returns the pixels (a numpy array, 480 x 640 x 3) and writes the PNG file.
- **Shell.** `ternfield-robot call get_state`, `ternfield-robot call wait '{{"seconds": 2}}'`,
  `ternfield-robot image cam_left left.png`, `ternfield-robot finish "Done."`.

The clock starts with your first request to the robot's server. From then on it runs in real time whenever no call is being carried out, so the time you spend thinking or running other commands is cell time.

Each robot call (get_state, get_image, move_pose, move_joints, set_gripper, reset_protective_stop, wait, finish) counts as one tool call, whichever of the three ways it is made.

The job ends with `finish`, with the call that uses up the budget, or when the time limit has passed. After that every call returns `{{"status": "episode_over"}}`. The result is judged from the state of the workplace, not from what you report.
"""


def instruction(texts: dict) -> str:
    return f"{texts['system_text']}\n\n{texts['job_text']}\n\n{REACH.format(service=SIM_SERVICE, url=URL)}"


def agent_timeout_s(limits: dict) -> int:
    """Wall seconds an agent can need: the cell's clock runs in real time while the agent thinks and faster than
    real time while the robot moves, so an attempt is over after about the time limit."""
    return math.ceil(limits["time_limit_s"]) + START_ALLOWANCE_S


def task_toml(texts: dict, suite_commit: str) -> str:
    job, layout, limits = texts["task"], texts["layout"], texts["limits"]
    sentence = texts["job_text"].splitlines()[0].removeprefix("Instruction: ")
    description = f"{COMPANY} robot cell, job {job}, layout {layout}: {sentence}"
    return f"""schema_version = "1.4"

[task]
name = "ternfield/{job}-l{layout}"
description = {json.dumps(description)}
keywords = ["robotics", "manipulation", "simulation", "mujoco"]

[[task.authors]]
name = "{COMPANY}"

[metadata]
category = "robotics"
job = "{job}"
job_version = {texts["task_version"]}
layout = {layout}
split = "public"
mode = "{texts["mode"]}"
tool_call_budget = {limits["tool_calls"]}
job_tool_call_budget = {limits["job_tool_calls"]}
call_budget_factor = {limits["call_budget_factor"]}
time_limit_s = {limits["time_limit_s"]}
think_time_scale = {limits["think_time_scale"]}
suite_commit = "{suite_commit}"

[agent]
timeout_sec = {agent_timeout_s(limits)}.0
user = "agent"
# The job, the simulator and the layouts are public, so the agent works offline. Harbor still opens the model's endpoint.
# `sim` is the task's own simulator container: under local Docker, "no-network" would block it too.
network_mode = "allowlist"
allowed_hosts = ["sim"]

[verifier]
timeout_sec = {VERIFIER_TIMEOUT_S}.0
user = "verifier"
environment_mode = "separate"

# The verifier's own container, built from tests/Dockerfile. It has no simulator and needs none.
[verifier.environment]
build_timeout_sec = 600.0
cpus = 1
memory_mb = {VERIFIER_MEMORY_MB}

# Run by Harbor inside the simulator's container after the agent's container has been stopped: the judge ends the
# attempt and writes the verdict next to the call log. The [[artifacts]] entry below then copies /logs/cell out.
[[verifier.collect]]
command = "python -m cellserver.close"
service = "{SIM_SERVICE}"
timeout_sec = {VERIFIER_TIMEOUT_S}.0

[solution.env]
TERNFIELD_ROBOT_URL = "{URL}"

[environment]
build_timeout_sec = 1800.0
cpus = 1
memory_mb = 2048

[environment.healthcheck]
command = "curl -fsS {URL}/health"
interval_sec = 2.0
timeout_sec = 10.0
start_period_sec = 60.0
retries = 15

[[environment.mcp_servers]]
name = "ternfield-robot"
transport = "streamable-http"
url = "{URL}/mcp"

[[artifacts]]
source = "/logs/cell"
destination = "cell"
service = "{SIM_SERVICE}"
"""


def compose(texts: dict, sim_image: str, agent_base: str) -> str:
    limits = texts["limits"]
    health = f"import urllib.request; urllib.request.urlopen('http://127.0.0.1:{PORT}/health', timeout=5)"
    return f"""# Merged by Harbor over its own compose file, which defines `main`, the agent's workspace.
services:
  main:
    build:
      args:
        BASE_IMAGE: ${{TERNFIELD_AGENT_BASE_IMAGE:-{agent_base}}}
    environment:
      TERNFIELD_ROBOT_URL: {URL}
    depends_on:
      {SIM_SERVICE}:
        condition: service_healthy

  # The simulator and the server of the robot's calls. The agent reaches it over the network only.
  # The last two settings come from the environment `harbor` runs in and are empty or off unless set there:
  # TERNFIELD_ALLOW_REFERENCE=1 switches the scripted reference on (oracle runs only), and TERNFIELD_SEAL_KEY is
  # the key the simulator seals its verdict with. Neither is given to `main` or to the verifier.
  {SIM_SERVICE}:
    image: ${{TERNFIELD_SIM_IMAGE:-{sim_image}}}
    environment:
      CELL_TASK: {texts["task"]}
      CELL_LAYOUT: "{texts["layout"]}"
      CELL_MODE: {texts["mode"]}
      CELL_THINK_TIME_SCALE: "{limits["think_time_scale"]}"
      CELL_CALL_BUDGET_FACTOR: "{limits["call_budget_factor"]}"
      CELL_LOG_DIR: /logs/cell
      CELL_PORT: "{PORT}"
      CELL_ALLOW_REFERENCE: ${{TERNFIELD_ALLOW_REFERENCE:-0}}
      CELL_SEAL_KEY: ${{TERNFIELD_SEAL_KEY:-}}
    expose:
      - "{PORT}"
    # Under a restricted network Harbor resolves only the services that declare their own network.
    networks:
      - default
    healthcheck:
      test: ["CMD", "python", "-c", "{health}"]
      interval: 2s
      timeout: 10s
      start_period: 60s
      retries: 15
    deploy:
      resources:
        limits:
          cpus: "{SIM_CPUS}"
          memory: {SIM_MEMORY_MB}M
"""


def readme(texts: dict) -> str:
    job, layout, limits = texts["task"], texts["layout"], texts["limits"]
    return f"""# ternfield/{job}-l{layout}

One job of the {COMPANY} robot suite as a Harbor task: job `{job}` on public layout {layout}, with
{limits["tool_calls"]} tool calls and {limits["time_limit_s"]:g} s of cell time.

- `instruction.md`: the suite's system text and job text, and how to reach the robot. The tool call budget is
  {limits["call_budget_factor"]} times the job's own ({limits["job_tool_calls"]}): an agent here can run scripts.
- `environment/`: the agent's workspace (`main`: Python and the client `ternfield_robot.py`, nothing of the
  simulator) and the simulator (`{SIM_SERVICE}`: a prebuilt image, `$TERNFIELD_SIM_IMAGE`).
- The verdict: after the agent's container has been stopped, Harbor runs the judge inside the simulator's
  container (`[[verifier.collect]]` in `task.toml`) and copies the simulator's records out (`/logs/cell`).
- `tests/`: the verifier's own container (`Dockerfile`) and `test.sh`, which copies the simulator's reward (1 or
  0) to `/logs/verifier/reward.txt` and its verdict (reason code, metrics, seal) to `/logs/verifier/details.json`.
- `solution/solve.sh`: has the suite's scripted reference do the job. The simulator refuses it unless
  `TERNFIELD_ALLOW_REFERENCE=1` is set in the environment `harbor` runs in.

This task holds no credential. With `TERNFIELD_SEAL_KEY` set in the environment `harbor` runs in, the simulator
seals its verdict with that key; `check_trials.py` of the release checks the seals.
"""


def write_task(out: Path, texts: dict, sim_image: str, agent_base: str, suite_commit: str) -> Path:
    task = out / f"{texts['task']}-l{texts['layout']}"
    if task.exists():
        shutil.rmtree(task)
    for folder in ("environment", "tests", "solution"):
        (task / folder).mkdir(parents=True)
    (task / "task.toml").write_text(task_toml(texts, suite_commit))
    (task / "instruction.md").write_text(instruction(texts))
    (task / "README.md").write_text(readme(texts))
    (task / "environment/docker-compose.yaml").write_text(compose(texts, sim_image, agent_base))
    shutil.copy(REPO / "task_files/Dockerfile", task / "environment/Dockerfile")
    shutil.copy(REPO / "client/ternfield_robot.py", task / "environment/ternfield_robot.py")
    shutil.copy(REPO / "task_files/test.sh", task / "tests/test.sh")
    verifier_image = (REPO / "task_files/verifier.Dockerfile").read_text()
    assert "BASE_IMAGE=ubuntu:24.04" in verifier_image
    (task / "tests/Dockerfile").write_text(verifier_image.replace("BASE_IMAGE=ubuntu:24.04", f"BASE_IMAGE={agent_base}"))
    shutil.copy(REPO / "task_files/solve.sh", task / "solution/solve.sh")
    for script in ("tests/test.sh", "solution/solve.sh"):
        (task / script).chmod(0o755)
    check_public_text(task)
    return task


def check_public_text(task: Path) -> None:
    for path in sorted(p for p in task.rglob("*") if p.is_file()):
        text = path.read_text().lower()
        for word in FORBIDDEN:
            if word in text:
                raise SystemExit(f"{path}: contains {word!r}, which a published task must not")


def suite_commit() -> str:
    import ternfield

    tree = Path(ternfield.__file__).resolve().parent.parent
    if (tree / "COMMIT").is_file():  # a copy of the suite without its git history
        return (tree / "COMMIT").read_text().strip()[:7]
    ran = subprocess.run(["git", "-C", str(tree), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return ran.stdout.strip() or "unknown"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--jobs", nargs="+", default=list(JOBS))
    p.add_argument("--layouts", nargs="+", type=int, default=list(PUBLIC_LAYOUTS), choices=list(PUBLIC_LAYOUTS))
    p.add_argument("--mode", default="manual", choices=("manual", "code", "full"))
    p.add_argument(
        "--call-budget-factor", type=int, default=CALL_BUDGET_FACTOR,
        help="tool calls allowed per call of the job's own budget",
    )  # fmt: skip
    p.add_argument("--sim-image", default=SIM_IMAGE, help="the simulator image; pin it by digest for a release")
    p.add_argument("--agent-base", default=AGENT_BASE, help="base image of the agent's workspace; pin by digest")
    args = p.parse_args()
    commit = suite_commit()
    for job in args.jobs:
        for layout in args.layouts:
            texts = job_texts(job, layout, args.mode, 1.0, args.call_budget_factor)
            print(write_task(args.out, texts, args.sim_image, args.agent_base, commit))


if __name__ == "__main__":
    main()
