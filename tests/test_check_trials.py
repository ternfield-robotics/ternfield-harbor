"""check_trials.py against the records of a real attempt: a sealed reference run laid out as Harbor lays out a
trial. A changed reward, a changed log, another key, another task or another time fails the check."""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import REPO, SEAL_KEY, cell

SCRIPT = REPO / "check_trials.py"


@pytest.fixture(scope="module")
def trial(tmp_path_factory) -> Path:
    """jobs/job/<trial>/ with result.json and artifacts/cell/, as after `harbor run` with the oracle."""
    started = datetime.now(timezone.utc)
    records = tmp_path_factory.mktemp("cell")
    with cell(records, reference=True, seal_key=SEAL_KEY) as server:
        assert server.request("POST", "/reference", {})[0] == 200
        assert server.judge()["reward"] == 1
    folder = tmp_path_factory.mktemp("jobs") / "job" / "shop_press_start-l0__abc"
    shutil.copytree(records, folder / "artifacts/cell")
    result = {
        "trial_name": folder.name, "task_name": "ternfield/shop_press_start-l0",
        "verifier_result": {"rewards": {"reward": 1.0}},
        "started_at": started.isoformat().replace("+00:00", "Z"),
        "finished_at": (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"),
    }  # fmt: skip
    (folder / "result.json").write_text(json.dumps(result))
    (folder.parent / "result.json").write_text(json.dumps({"n_total_trials": 1}))  # the job's own result.json
    return folder


def check(jobs: Path, key: str | None = SEAL_KEY) -> tuple[int, str]:
    env = {name: value for name, value in os.environ.items() if name != "TERNFIELD_SEAL_KEY"}
    if key is not None:
        env["TERNFIELD_SEAL_KEY"] = key
    ran = subprocess.run([sys.executable, str(SCRIPT), str(jobs)], env=env, capture_output=True, text=True, cwd=jobs)
    assert not ran.stderr, ran.stderr
    return ran.returncode, ran.stdout


def changed(trial: Path, tmp_path: Path, change) -> tuple[int, str]:
    copy = tmp_path / "jobs" / "job" / trial.name
    shutil.copytree(trial, copy)
    change(copy)
    return check(tmp_path / "jobs")


def edit(path: Path, change) -> None:
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data, indent=1))


def test_untouched_trial_is_valid_and_is_a_reference_run(trial):
    code, out = check(trial.parent.parent)
    assert code == 0, out
    assert "seal valid" in out and "reward harbor 1.0 sealed 1 equal" in out and "reference yes" in out
    assert "1 trials: 1 valid; 1 ok, 0 not ok" in out


def test_without_the_key_or_with_another_key_nothing_passes(trial):
    code, out = check(trial.parent.parent, key=None)
    assert code == 1 and "TERNFIELD_SEAL_KEY is not set" in out and "seal unchecked" in out
    code, out = check(trial.parent.parent, key="another key")
    assert code == 1 and "seal INVALID" in out and "does not fit the key" in out


def test_changed_reward_fails(trial, tmp_path):
    # The agent's forgery: a verdict that says 1 where the simulator said something else (here 1 -> 0 -> any change).
    code, out = changed(trial, tmp_path, lambda t: edit(t / "artifacts/cell/verdict.json", lambda v: v["seal"].update(reward=0)))
    assert code == 1 and "seal INVALID" in out and "does not fit the key" in out
    # Harbor's record changed, the seal left alone: the seal is valid and the rewards differ.
    shutil.rmtree(tmp_path / "jobs")
    code, out = changed(trial, tmp_path, lambda t: edit(t / "result.json", lambda r: r["verifier_result"]["rewards"].update(reward=0.0)))
    assert code == 1 and "seal valid" in out and "NOT EQUAL" in out


def test_changed_log_fails(trial, tmp_path):
    def drop_reference(copy: Path) -> None:
        log = copy / "artifacts/cell/calls.jsonl"
        log.write_text(log.read_text().replace('"source": "reference"', '"source": "http"'))

    code, out = changed(trial, tmp_path, drop_reference)
    assert code == 1 and "seal INVALID" in out and "the call log is not the one that was sealed" in out


def test_seal_of_another_task_or_another_time_fails(trial, tmp_path):
    code, out = changed(trial, tmp_path, lambda t: edit(t / "result.json", lambda r: r.update(task_name="ternfield/pick_one-l0")))
    assert code == 1 and "sealed for shop_press_start-l0, not for this task" in out
    shutil.rmtree(tmp_path / "jobs")

    def later(result: dict) -> None:
        result.update(started_at="2030-01-01T00:00:00Z", finished_at="2030-01-01T00:10:00Z")

    code, out = changed(trial, tmp_path, lambda t: edit(t / "result.json", later))
    assert code == 1 and "sealed outside this trial's time" in out


def test_unsealed_and_missing_verdicts_are_named(trial, tmp_path):
    code, out = changed(trial, tmp_path, lambda t: edit(t / "artifacts/cell/verdict.json", lambda v: v["seal"].update(mac=None)))
    assert code == 1 and "seal not sealed" in out
    shutil.rmtree(tmp_path / "jobs")
    code, out = changed(trial, tmp_path, lambda t: (t / "artifacts/cell/verdict.json").unlink())
    assert code == 1 and "seal missing" in out and "no readable verdict" in out
