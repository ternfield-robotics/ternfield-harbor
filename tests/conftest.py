"""Helpers of the tests: a cellserver as a subprocess, and plain HTTP to it. One server runs at a time."""

import contextlib
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SEAL_KEY = "a key of the tests, not of any run"
sys.path.insert(0, str(REPO / "client"))


class Cell:
    def __init__(self, url: str, log_dir: Path):
        self.url, self.log_dir = url, log_dir

    def request(self, method: str, path: str, body=None, headers: dict | None = None) -> tuple[int, dict | None]:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data=data, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"null")

    def call(self, tool: str, args: dict | None = None) -> dict:
        status, body = self.request("POST", "/call", {"tool": tool, "args": args or {}})
        assert status == 200, body
        return body["result"]

    def judge(self) -> dict:
        status, body = self.request("POST", "/judge", {})
        assert status == 200, body
        return body


@contextlib.contextmanager
def cell(log_dir: Path, task: str = "shop_press_start", layout: int = 0, mode: str = "manual", scale: float = 1.0, factor: int = 10, reference: bool = False, seal_key: str = "", host: str = "127.0.0.1"):
    command = [
        sys.executable, "-m", "cellserver", "--task", task, "--layout", str(layout), "--mode", mode,
        "--think-time-scale", str(scale), "--call-budget-factor", str(factor), "--log-dir", str(log_dir), "--host", host, "--port", "0",
    ]  # fmt: skip
    switches = {"CELL_ALLOW_REFERENCE": "1" if reference else "0", "CELL_SEAL_KEY": seal_key}
    env = {**os.environ, **switches, "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO), os.environ.get("PYTHONPATH")])), "PYTHONDONTWRITEBYTECODE": "1"}
    log_dir.mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen(command, cwd=log_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        line = process.stdout.readline()
        assert line.startswith("cellserver:"), f"the server did not start: {line!r}"
        yield Cell(f"http://127.0.0.1:{line.split()[-1]}", log_dir)
    finally:
        process.terminate()
        process.wait(timeout=30)


def harbor_python() -> Path:
    """An interpreter that has Harbor: $HARBOR_PYTHON, or the one the `harbor` command on PATH runs with."""
    if os.environ.get("HARBOR_PYTHON"):
        return Path(os.environ["HARBOR_PYTHON"])
    command = shutil.which("harbor")
    if command:
        first = Path(command).read_bytes().splitlines()[0].decode(errors="replace")
        if first.startswith("#!") and "python" in first:
            return Path(first[2:].strip().split()[0])
    return Path("no-harbor")
