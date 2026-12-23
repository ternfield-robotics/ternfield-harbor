"""The generated task folders: what they say, that Harbor's own models accept them, and that their verifier and
oracle scripts work against a server (without docker: the scripts are run here, against a local cellserver)."""

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import REPO, SEAL_KEY, cell, harbor_python

from cellserver.attempt import job_texts
from make_tasks import FORBIDDEN
from ternfield.tasks import TASKS

HARBOR_PYTHON = harbor_python()
GENERATED = [("shop_press_start", 0), ("pick_one", 3), ("lab_load_one", 4), ("fry_two_batches", 2)]


CLOSING = """
The clock starts with your first request to the robot's server. From then on it runs in real time whenever no call is being carried out, so the time you spend thinking or running other commands is cell time.

Each robot call (get_state, get_image, move_pose, move_joints, set_gripper, reset_protective_stop, wait, finish) counts as one tool call, whichever of the three ways it is made.

The job ends with `finish`, with the call that uses up the budget, or when the time limit has passed. After that every call returns `{"status": "episode_over"}`. The result is judged from the state of the workplace, not from what you report.
"""


def suite_texts(job: str, layout: int) -> tuple[str, str]:
    """The system text and the opening message as the suite's own harness gives them."""
    from types import SimpleNamespace

    from ternfield.controllers import llm_agent
    from ternfield.general import modes
    from ternfield.perturb import Perturbation
    from ternfield.seeds import PUBLIC_MASTER, episode_seed
    from ternfield.tasks import sample_scene

    spec = TASKS[job]
    scene = sample_scene(job, episode_seed(PUBLIC_MASTER, "public", layout), Perturbation().spawn_scale)
    session = SimpleNamespace(scene=scene, budget=spec.tool_budget, time_limit_s=spec.time_limit_s, think_time_scale=1.0)
    system = llm_agent.system_prompt("state", None, job, modes.named("manual"))
    return system, llm_agent.opening_message(session, None, None)


@pytest.fixture(scope="module")
def tasks(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("tasks")
    for job in sorted({job for job, _ in GENERATED}):
        layouts = [str(layout) for name, layout in GENERATED if name == job]
        command = [sys.executable, str(REPO / "make_tasks.py"), "--out", str(out), "--jobs", job, "--layouts", *layouts]
        subprocess.run(command, check=True, capture_output=True, cwd=out)
    return out


@pytest.mark.parametrize("job,layout", GENERATED)
def test_task_says_what_the_suite_says(tasks, job, layout):
    task = tasks / f"{job}-l{layout}"
    texts = job_texts(job, layout, "manual")
    instruction = (task / "instruction.md").read_text()
    assert instruction.startswith(texts["system_text"] + "\n\n" + texts["job_text"] + "\n\n## How to reach the robot")
    assert instruction.endswith(CLOSING)
    suite_system, suite_job = suite_texts(job, layout)
    kept = [part for part in suite_system.split("\n\n") if not part.startswith("What you keep:")]
    assert texts["system_text"] == "\n\n".join(kept) and len(kept) == suite_system.count("\n\n")
    own = TASKS[job].tool_budget
    assert texts["job_text"] == suite_job.replace(f"budget: {own}.", f"budget: {10 * own}.").replace("\nThink time scale: 1.", "")
    assert "What you keep" not in instruction and "Think time scale" not in instruction
    config = tomllib.loads((task / "task.toml").read_text())
    assert config["task"]["name"] == f"ternfield/{job}-l{layout}"
    assert config["task"]["authors"] == [{"name": "Ternfield Robotics"}]
    assert config["metadata"]["tool_call_budget"] == texts["limits"]["tool_calls"] == 10 * own
    assert config["metadata"]["call_budget_factor"] == 10 and config["metadata"]["job_tool_call_budget"] == own
    assert config["metadata"]["time_limit_s"] == texts["limits"]["time_limit_s"]
    assert config["agent"]["timeout_sec"] == texts["limits"]["time_limit_s"] + 300
    assert config["environment"]["mcp_servers"] == [
        {"name": "ternfield-robot", "transport": "streamable-http", "url": "http://sim:8000/mcp"}
    ]
    assert sorted(p.name for p in (task / "environment").iterdir()) == ["Dockerfile", "docker-compose.yaml", "ternfield_robot.py"]
    assert sorted(p.name for p in (task / "tests").iterdir()) == ["Dockerfile", "test.sh"]
    assert (task / "environment/ternfield_robot.py").read_bytes() == (REPO / "client/ternfield_robot.py").read_bytes()


def test_a_task_holds_no_credential_and_the_two_switches_reach_the_simulator_only(tasks):
    task = tasks / "shop_press_start-l0"
    for path in (p for p in tasks.rglob("*") if p.is_file()):
        text = path.read_text()
        assert not re.search(r"[0-9a-fA-F]{24,}|TOKEN|Bearer|Authorization", text), path  # no value, no credential in use
    config = tomllib.loads((task / "task.toml").read_text())
    assert "env" not in config["environment"]  # Harbor puts [environment.env] into the agent's container
    assert "env" not in config["verifier"] and config["solution"]["env"] == {"TERNFIELD_ROBOT_URL": "http://sim:8000"}
    assert "TERNFIELD_SEAL_KEY" not in (task / "task.toml").read_text()
    assert "TERNFIELD_ALLOW_REFERENCE" not in (task / "task.toml").read_text()
    compose = (task / "environment/docker-compose.yaml").read_text()
    main, sim = compose.split("\n  sim:\n")
    assert "CELL_ALLOW_REFERENCE: ${TERNFIELD_ALLOW_REFERENCE:-0}\n" in sim and "CELL_SEAL_KEY: ${TERNFIELD_SEAL_KEY:-}\n" in sim
    assert "TERNFIELD_SEAL_KEY}" not in main and "TERNFIELD_ALLOW_REFERENCE:" not in main.split("services:")[1]
    # Nothing the Dockerfiles of the agent's and the verifier's images copy holds anything of the simulator.
    assert re.findall(r"^COPY (\S+) ", (task / "environment/Dockerfile").read_text(), re.M) == ["ternfield_robot.py"]
    assert re.findall(r"^COPY (\S+) ", (task / "tests/Dockerfile").read_text(), re.M) == ["test.sh"]


def test_no_internal_names_in_what_a_task_publishes(tasks):
    for path in (p for p in tasks.rglob("*") if p.is_file()):
        text = path.read_text().lower()
        assert not any(word in text for word in FORBIDDEN), path


@pytest.mark.skipif(not HARBOR_PYTHON.exists(), reason="needs Harbor's interpreter ($HARBOR_PYTHON)")
def test_harbor_reads_the_task_as_meant(tasks):
    check = Path(__file__).with_name("harbor_config_check.py")
    ran = subprocess.run([str(HARBOR_PYTHON), str(check), str(tasks / "pick_one-l3")], capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr[-3000:]
    read = json.loads(ran.stdout.strip().splitlines()[-1])
    assert read["name"] == "ternfield/pick_one-l3" and read["schema_version"] == "1.4"
    assert read["agent"] == [1200.0, "agent"]
    assert read["verifier"] == [300.0, "verifier", "separate"]
    assert read["verifier_env"] == [] and read["solution_env"] == ["TERNFIELD_ROBOT_URL"]
    assert read["collect"] == [["python -m cellserver.close", "sim", 300.0, None]]
    # Harbor builds the verifier's container from tests/ and does not upload tests/ into it.
    assert read["verifier_definition"] == ["tests", True, None]
    assert read["environment_env"] == {}
    assert read["mcp"] == [["ternfield-robot", "streamable-http", "http://sim:8000/mcp"]]
    assert read["artifacts"] == [["/logs/cell", "cell", "sim"]]
    assert read["services"] == ["main", "sim"]
    assert read["sim_environment"]["CELL_TASK"] == "pick_one" and read["sim_environment"]["CELL_LAYOUT"] == "3"
    assert read["main"]["environment"] == {"TERNFIELD_ROBOT_URL": "http://sim:8000"}
    assert read["main"]["depends_on"] == {"sim": {"condition": "service_healthy"}}


def _run(script: Path, url: str, records: Path, logs: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "TERNFIELD_ROBOT_URL": url, "TERNFIELD_CELL_RECORDS": str(records), "TERNFIELD_VERIFIER_LOGS": str(logs)}
    return subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True, timeout=600)


def _close(url: str) -> subprocess.CompletedProcess:
    """What Harbor runs in the simulator's container after the agent has stopped."""
    env = {**os.environ, "CELL_PORT": url.rsplit(":", 1)[1]}
    return subprocess.run([sys.executable, "-m", "cellserver.close"], env=env, capture_output=True, text=True, timeout=600)


def test_oracle_then_judge_then_verifier_gives_reward_1(tasks, tmp_path):
    task, records, logs = tasks / "shop_press_start-l0", tmp_path / "cell", tmp_path / "verifier"
    with cell(records, reference=True, seal_key=SEAL_KEY) as server:
        solved = _run(task / "solution/solve.sh", server.url, records, logs)
        assert solved.returncode == 0, solved.stderr[-2000:]
        closed = _close(server.url)
        assert closed.returncode == 0 and "passed: True" in closed.stdout and closed.stdout.rstrip().endswith("  sealed"), closed
    verified = _run(task / "tests/test.sh", "http://127.0.0.1:9", records, logs)  # the verifier talks to nobody
    assert verified.returncode == 0, verified.stderr[-2000:]
    assert (logs / "reward.txt").read_text() == "1"
    details = json.loads((logs / "details.json").read_text())
    assert details["passed"] is True and details["reason"] is None and details["metrics"]["cycle"] != "idle"
    assert details == json.loads((records / "verdict.json").read_text()) and details["seal"]["mac"]
    assert sorted(p.name for p in (records / "run").iterdir()) == ["call_budget.json", "report.json", "trajectories.jsonl"]


def test_without_the_switch_the_oracle_fails_and_without_a_verdict_there_is_no_reward(tasks, tmp_path):
    task, records = tasks / "shop_press_start-l0", tmp_path / "cell"
    with cell(records) as server:
        oracle = _run(task / "solution/solve.sh", server.url, records, tmp_path / "none")
        assert oracle.returncode != 0 and "refused the reference (403)" in oracle.stderr
        early = _run(task / "tests/test.sh", server.url, records, tmp_path / "early")  # the judge has not run
        assert early.returncode != 0 and not (tmp_path / "early/reward.txt").exists()
        closed = _close(server.url)
        assert closed.returncode == 0 and "passed: False" in closed.stdout and "not sealed" in closed.stdout
        url = server.url
    verified = _run(task / "tests/test.sh", url, records, tmp_path / "verifier")
    assert verified.returncode == 0, verified.stderr[-2000:]
    assert (tmp_path / "verifier/reward.txt").read_text() == "0"
    details = json.loads((tmp_path / "verifier/details.json").read_text())
    assert details["reason"] == "cycle_not_running" and details["closed_by"] == "judge" and details["seal"]["reference"] is False
    assert _close(url).returncode != 0  # the server has stopped
