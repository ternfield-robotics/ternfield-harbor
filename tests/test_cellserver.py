"""The server against the suite, without docker: shop_press_start on public layout 0, one server at a time."""

import http.client
import json
import socket
import subprocess
import sys
import time

import pytest
from conftest import SEAL_KEY, cell
from ternfield_robot import Robot

from cellserver import seal
from cellserver.http import is_local

CONTROL_DT = 0.02  # s, the suite's control period: thinking time is charged in whole periods


def test_idle_attempt_fails_with_reward_0(tmp_path):
    with cell(tmp_path) as server:
        verdict = server.judge()
        assert verdict["passed"] is False and verdict["reward"] == 0
        assert verdict["reason"] == "cycle_not_running"
        assert verdict["closed_by"] == "judge" and verdict["end_reason"] == "finish"
        assert isinstance(verdict["metrics"], dict) and verdict["metrics"]
        assert verdict["seal"]["mac"] is None and verdict["seal"]["reward"] == 0  # no key: not sealed
        assert server.judge() == verdict  # asking again changes nothing
        assert (tmp_path / "reward.txt").read_text() == "0"
        assert json.loads((tmp_path / "verdict.json").read_text()) == verdict
        assert server.call("get_state") == {"status": "episode_over"}


def test_reference_passes_with_reward_1_and_replays(tmp_path):
    with cell(tmp_path, reference=True, seal_key=SEAL_KEY) as server:
        status, body = server.request("POST", "/reference", {})
        assert status == 200 and body["done"] and body["end_reason"] == "finish"
        verdict = server.judge()
        assert verdict["passed"] is True and verdict["reward"] == 1 and verdict["reason"] is None
        assert verdict["closed_by"] == "agent"
        assert SEAL_KEY not in json.dumps(verdict) and SEAL_KEY not in json.dumps(server.request("GET", "/job")[1])
    stamp = verdict["seal"]
    assert seal.valid(SEAL_KEY.encode(), stamp) and not seal.valid(b"another key", stamp)
    assert stamp["reference"] is True and stamp["reward"] == 1 and (stamp["task"], stamp["layout"]) == ("shop_press_start", 0)
    assert stamp["calls_sha256"] == seal.file_sha256(tmp_path / "calls.jsonl")
    assert '"source": "reference"' in (tmp_path / "calls.jsonl").read_text()
    assert (tmp_path / "reward.txt").read_text() == "1"
    # The run directory the server wrote is the suite's own: its replay re-simulates the attempt to the same hash.
    replay = subprocess.run(
        [sys.executable, "-m", "ternfield.replay", str(tmp_path / "run"), "--slots", "0"],
        capture_output=True, text=True, cwd=tmp_path,
    )  # fmt: skip
    assert replay.returncode == 0, replay.stderr[-2000:]
    assert "slot 0: verified (success)" in replay.stdout


def test_idle_wall_time_is_charged_and_the_attempt_replays(tmp_path):
    with cell(tmp_path) as server:
        first = server.call("get_state")
        time.sleep(4.0)
        second = server.call("get_state")
        assert second["time_s"] - first["time_s"] == pytest.approx(4.0, abs=0.25)
        third = server.call("wait", {"seconds": 2.0})  # at once: the wait is charged, and next to no thinking
        assert third["time_s"] - second["time_s"] == pytest.approx(2.0, abs=0.1)
        server.judge()
    lines = [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]
    thinks = [line["entry"] for line in lines if line["entry"]["tool"] == "_think"]
    # One think entry before each of the three agent calls, in the suite's own form; the second holds the sleep.
    assert len(thinks) == 3
    assert thinks[1]["args"]["seconds"] == pytest.approx(4.0, abs=0.25)
    assert thinks[1]["result"]["steps"] == round(thinks[1]["args"]["seconds"] / CONTROL_DT)
    assert [line["entry"]["tool"] for line in lines if line["source"] != "clock"] == ["get_state", "get_state", "wait", "finish"]
    replay = subprocess.run(
        [sys.executable, "-m", "ternfield.replay", str(tmp_path / "run"), "--slots", "0"],
        capture_output=True, text=True, cwd=tmp_path,
    )  # fmt: skip
    assert "slot 0: verified" in replay.stdout, replay.stderr[-2000:]


def test_think_time_scale_0_stops_the_clock(tmp_path):
    with cell(tmp_path, scale=0.0) as server:
        first = server.call("get_state")
        time.sleep(1.5)
        assert server.call("get_state")["time_s"] == first["time_s"]


def test_call_budget_is_ten_times_the_jobs_by_default(tmp_path):
    from ternfield.tasks import TASKS

    with cell(tmp_path) as server:
        limits = server.request("GET", "/job")[1]["limits"]
        own = TASKS["shop_press_start"].tool_budget
        assert limits["tool_calls"] == 10 * own and limits["job_tool_calls"] == own
        assert server.call("get_state")["calls_allowed"] == 10 * own
        assert server.request("GET", "/status")[1]["calls_allowed"] == 10 * own
        assert f"Tool call budget: {10 * own}." in server.request("GET", "/job")[1]["job_text"]


def test_call_limit_ends_the_attempt_as_in_the_suite(tmp_path):
    with cell(tmp_path, factor=1) as server:
        allowed = server.request("GET", "/job")[1]["limits"]["tool_calls"]
        results = [server.call("get_state") for _ in range(allowed - 1)]
        assert all("episode_over" not in result for result in results)
        assert results[-1]["calls_used"] == allowed - 1 and results[-1]["calls_allowed"] == allowed
        invalid = server.call("move_pose", {"position": [0.5, 0.0, 0.4]})  # an invalid call counts too
        assert invalid["status"] == "invalid" and "path" in invalid["error"] and invalid["episode_over"] is True
        assert server.call("get_state") == {"status": "episode_over"}
        status = server.request("GET", "/status")[1]
        assert status["done"] and status["end_reason"] == "budget" and status["calls_used"] == allowed
        verdict = server.judge()
        assert verdict["reward"] == 0 and verdict["failure_category"] == "budget_exhausted"
        assert verdict["end_reason"] == "budget" and verdict["closed_by"] == "agent" and verdict["tool_calls"] == allowed


def test_attempt_beyond_the_jobs_own_budget_replays_with_the_attempts_budget(tmp_path):
    with cell(tmp_path, factor=2) as server:
        allowed = server.request("GET", "/job")[1]["limits"]["job_tool_calls"]
        for _ in range(allowed + 1):
            assert "episode_over" not in server.call("get_state")
        assert server.judge()["tool_calls"] == allowed + 2  # the judge's finish
    for module, line in (("ternfield.replay", "slot 0: MISMATCH"), ("cellserver.replay", "slot 0: verified")):
        replay = subprocess.run(
            [sys.executable, "-m", module, str(tmp_path / "run"), "--slots", "0"],
            capture_output=True, text=True, cwd=tmp_path,
        )  # fmt: skip
        assert line in replay.stdout, replay.stdout + replay.stderr[-2000:]


def test_reference_is_refused_without_the_switch_and_the_judge_answers_local_callers_only(tmp_path):
    address = socket.gethostbyname(socket.gethostname())
    with cell(tmp_path, seal_key=SEAL_KEY, host="0.0.0.0") as server:
        for headers in ({}, {"Authorization": "Bearer anything"}):
            status, body = server.request("POST", "/reference", {}, headers)
            assert status == 403 and "switched off" in body["error"]
        for path in ("/judge", "/reference"):
            assert server.request("GET", path)[0] == 404
        assert server.request("POST", "/record", {})[0] == 404  # gone: the records are files of the simulator
        if not is_local(address):  # a caller that is not on the loopback interface, as an agent's container is
            assert _status_from(address, server.url, "GET", "/health") == 200
            assert _status_from(address, server.url, "POST", "/judge") == 403
            assert _status_from(address, server.url, "POST", "/reference") == 403
        # Neither is a tool: asked for as one, it is an invalid call like any unknown tool, and nothing is judged.
        assert server.call("judge")["status"] == "invalid"
        assert server.request("GET", "/status")[1] == {
            "done": False, "end_reason": None, "calls_used": 1, "calls_allowed": 600, "judged": False,
        }  # fmt: skip
        # The refused reference left no trace that would let the attempt count as a reference run.
        assert server.judge()["seal"]["reference"] is False
    assert not is_local("172.18.0.3") and is_local("127.0.0.1") and is_local("::1") and is_local("::ffff:127.0.0.1")


def _status_from(address: str, url: str, method: str, path: str) -> int:
    """The status of a request made to the server over this machine's own network address (no proxy)."""
    connection = http.client.HTTPConnection(address, int(url.rsplit(":", 1)[1]), timeout=60)
    try:
        connection.request(method, path, body=b"{}" if method == "POST" else None)
        return connection.getresponse().status
    finally:
        connection.close()


SHAPES = """import json
state = robot.get_state()
move = robot.move_pose(position=[0.5, 0.0, 0.45], rotation_vector=[0.0, 3.1415, 0.0], path="linear", speed=0.5)
refused = robot.move_pose([0.5, 0.0, 0.45])
image = robot.get_image("wrist")
print(json.dumps({"state": state, "move": move, "refused": refused, "image": [list(image.shape), str(image.dtype)]}))
"""


def _shape(value):
    """The shape of a result: its keys, and for each value its type and, for a list, its length."""
    if isinstance(value, dict):
        return {key: _shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return [type(value[0]).__name__ if value else None, len(value)]
    return type(value).__name__


def test_client_returns_what_the_suites_code_mode_robot_returns(tmp_path):
    """The same calls through the suite's own code-mode namespace (run_code on a server in mode `code`) and
    through the client on a server in mode `manual`."""
    (tmp_path / "code").mkdir()
    (tmp_path / "manual").mkdir()
    with cell(tmp_path / "code", mode="code") as server:
        ran = server.call("run_code", {"code": SHAPES})
        assert ran["status"] == "ok", ran
        suite = json.loads(ran["stdout"])
    with cell(tmp_path / "manual") as server:
        robot = Robot(server.url)
        state = robot.get_state()
        move = robot.move_pose(position=[0.5, 0.0, 0.45], rotation_vector=[0.0, 3.1415, 0.0], path="linear", speed=0.5)
        refused = robot.move_pose([0.5, 0.0, 0.45])
        image = robot.get_image("wrist", save=str(tmp_path / "wrist.png"))
    assert _shape(state) == _shape(suite["state"])
    assert _shape(move) == _shape(suite["move"])
    assert move["status"] == suite["move"]["status"] == "ok"
    assert move["joints"] == suite["move"]["joints"] and move["tcp"] == suite["move"]["tcp"]  # same robot, same move
    assert _shape(refused) == _shape(suite["refused"]) and refused["error"] == suite["refused"]["error"]
    assert [list(image.shape), str(image.dtype)] == suite["image"] == [[480, 640, 3], "uint8"]
    assert (tmp_path / "wrist.png").read_bytes().startswith(b"\x89PNG")
