"""model_agent.py against a real local cellserver and a fake model: a local stub of the chat completions endpoint
that answers with a scripted sequence of replies. No model is called."""

import base64
import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import cell

AGENT = Path(__file__).with_name("model_agent.py")
API_KEY = "fake-key-that-must-not-be-logged"
USAGE = {"prompt_tokens": 1200, "completion_tokens": 34, "total_tokens": 1234}


def _calls(*calls: tuple[str, dict]) -> dict:
    """A reply of the model that makes these tool calls."""
    tool_calls = [
        {"id": f"call_{name}_{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
        for i, (name, arguments) in enumerate(calls)
    ]
    return {"role": "assistant", "content": None, "tool_calls": tool_calls}


@contextlib.contextmanager
def fake_model(replies: list[dict], delay_s: float = 0.0):
    """Serve `replies` in order at /v1/chat/completions, each after `delay_s`; yields the base URL and the list
    of requests received (path, Authorization header, body)."""
    received, script = [], iter(replies)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args) -> None:
            pass

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, self.headers.get("Authorization"), body))
            time.sleep(delay_s)
            answer = json.dumps({"choices": [{"index": 0, "message": next(script)}], "usage": USAGE}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", received
    finally:
        server.shutdown()
        server.server_close()


def _run_agent(server, base_url: str, tmp_path: Path) -> tuple[str, list[dict], str]:
    """Run the agent as the check script does; returns its last line, its log's entries and the log's text."""
    instruction = tmp_path / "instruction.md"
    instruction.write_text("The instruction of the test.")
    command = [
        sys.executable, str(AGENT), "--mcp", server.url + "/mcp", "--instruction", str(instruction),
        "--model", "fake/model", "--base-url", base_url, "--log", str(tmp_path / "agent.jsonl"),
    ]  # fmt: skip
    ran = subprocess.run(command, env={**os.environ, "TT1_API_KEY": API_KEY}, capture_output=True, text=True, timeout=120)
    assert ran.returncode == 0, ran.stderr[-3000:]
    log = (tmp_path / "agent.jsonl").read_text()
    assert API_KEY not in log + ran.stdout + ran.stderr
    return ran.stdout.strip().splitlines()[-1], [json.loads(line) for line in log.splitlines()], log


def test_loop_passes_images_logs_each_reply_and_ends_with_finish(tmp_path):
    replies = [
        _calls(("get_state", {}), ("get_image", {"camera": "cam_left"})),
        _calls(("wait", {"seconds": 1.0})),
        _calls(("finish", {"message": "done"})),
        _calls(("get_state", {})),  # must not be asked for: the attempt is over
    ]
    with cell(tmp_path) as server, fake_model(replies) as (base_url, received):
        end, entries, log = _run_agent(server, base_url, tmp_path)
        status = server.request("GET", "/status")[1]
        job = server.request("GET", "/job")[1]
    assert end == "the attempt ended with the call finish"
    assert status["done"] and status["end_reason"] == "finish" and status["calls_used"] == 4
    assert len(received) == 3
    assert all(path == "/v1/chat/completions" and key == f"Bearer {API_KEY}" for path, key, _ in received)
    first, second, third = (body for _, _, body in received)
    # The first request: the instruction and the server's eight tools as function specs.
    assert first["model"] == "fake/model"
    assert [message["role"] for message in first["messages"]] == ["system", "user"]
    assert first["messages"][1] == {"role": "user", "content": "The instruction of the test."}
    assert [tool["function"]["name"] for tool in first["tools"]] == [spec["name"] for spec in job["tools"]]
    assert len(first["tools"]) == 8 and first["tools"][0]["function"]["parameters"] == job["tools"][0]["parameters"]
    # The second: the reply, one `tool` message per call, then the image as image content of a user message.
    assert [message["role"] for message in second["messages"]] == ["system", "user", "assistant", "tool", "tool", "user"]
    state, image, pictures = second["messages"][3:]
    assert state["tool_call_id"] == "call_get_state_0" and json.loads(state["content"])["calls_used"] == 1
    assert image["tool_call_id"] == "call_get_image_1" and json.loads(image["content"])["status"] == "ok"
    assert [part["type"] for part in pictures["content"]] == ["text", "image_url"]
    scheme, data = pictures["content"][1]["image_url"]["url"].split(",", 1)
    assert scheme == "data:image/png;base64" and base64.b64decode(data).startswith(b"\x89PNG")
    # The third: the whole history, nothing cut.
    assert third["messages"][:6] == second["messages"] and len(third["messages"]) == 8
    # The log: one line per reply with the time and the usage, then the end; no image data.
    assert [entry.get("turn") for entry in entries] == [1, 2, 3, None]
    assert all(entry["wall_s"] >= 0 and entry["usage"] == USAGE for entry in entries[:3])
    assert [call["name"] for entry in entries[:3] for call in entry["calls"]] == ["get_state", "get_image", "wait", "finish"]
    assert entries[2]["calls"][0]["result"]["episode_over"] is True
    assert entries[3] == {"end": end, "turns": 3}
    assert data[:200] not in log
    # The server saw the same four calls, over MCP.
    lines = [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]
    assert [(line["source"], line["entry"]["tool"]) for line in lines if line["source"] != "clock"] == [
        ("mcp", "get_state"), ("mcp", "get_image"), ("mcp", "wait"), ("mcp", "finish"),
    ]  # fmt: skip


def test_slow_model_is_charged_and_a_reply_without_a_call_ends_the_loop(tmp_path):
    delay_s = 3.0
    replies = [_calls(("get_state", {})), _calls(("get_state", {})), {"role": "assistant", "content": "I stop here."}]
    with cell(tmp_path) as server, fake_model(replies, delay_s) as (base_url, received):
        end, entries, _ = _run_agent(server, base_url, tmp_path)
        status = server.request("GET", "/status")[1]
    assert end == "the model replied without a tool call"
    assert len(received) == 3 and entries[2]["content"] == "I stop here." and entries[2]["calls"] == []
    assert not status["done"] and status["calls_used"] == 2  # left unfinished: the judge closes it
    assert all(entry["wall_s"] == pytest.approx(delay_s, abs=0.3) for entry in entries[:3])
    first, second = (entry["calls"][0]["result"]["time_s"] for entry in entries[:2])
    assert second - first == pytest.approx(delay_s, abs=0.3)  # the cell's clock ran while the model thought
    assert first == pytest.approx(delay_s, abs=0.5)  # and from the agent's first request on
