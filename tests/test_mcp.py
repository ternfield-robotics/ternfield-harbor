"""The MCP facade: the same eight tools, a tool call is a call of the attempt, an image comes as image content."""

import base64
import json
import os
import subprocess
from pathlib import Path

import pytest
from conftest import cell, harbor_python

HARBOR_PYTHON = harbor_python()
TOOLS = ["get_state", "get_image", "move_pose", "move_joints", "set_gripper", "reset_protective_stop", "wait", "finish"]


def _rpc(server, method: str, params: dict | None = None, request_id: int | None = 1):
    message = {"jsonrpc": "2.0", "method": method, **({} if params is None else {"params": params})}
    if request_id is not None:
        message["id"] = request_id
    return server.request("POST", "/mcp", message)


def test_mcp_by_hand(tmp_path):
    with cell(tmp_path) as server:
        status, body = _rpc(server, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})  # fmt: skip
        assert status == 200 and body["result"]["protocolVersion"] == "2025-06-18"
        assert "tools" in body["result"]["capabilities"]
        assert _rpc(server, "notifications/initialized", request_id=None) == (202, None)
        listed = _rpc(server, "tools/list")[1]["result"]["tools"]
        job = server.request("GET", "/job")[1]
        assert [tool["name"] for tool in listed] == TOOLS
        for tool, spec in zip(listed, job["tools"]):  # the suite's own words and schemas
            assert tool["description"] == spec["description"] and tool["inputSchema"] == spec["parameters"]
        state = _rpc(server, "tools/call", {"name": "get_state", "arguments": {}})[1]["result"]
        assert state["isError"] is False and len(state["content"]) == 1
        assert json.loads(state["content"][0]["text"])["calls_used"] == 1
        image = _rpc(server, "tools/call", {"name": "get_image", "arguments": {"camera": "cam_left"}})[1]["result"]
        text, picture = image["content"]
        assert json.loads(text["text"])["status"] == "ok" and "images" not in json.loads(text["text"])
        assert picture["type"] == "image" and picture["mimeType"] == "image/png"
        assert base64.b64decode(picture["data"]).startswith(b"\x89PNG")
        finished = _rpc(server, "tools/call", {"name": "finish", "arguments": {"message": "done"}})[1]["result"]
        assert json.loads(finished["content"][0]["text"])["episode_over"] is True
        assert _rpc(server, "resources/list")[1]["error"]["code"] == -32601
        assert server.request("GET", "/mcp")[0] == 405
        # MCP calls are calls of the same attempt: counted, and no privileged tool among them.
        assert server.request("GET", "/status")[1]["calls_used"] == 3
        refused = _rpc(server, "tools/call", {"name": "judge", "arguments": {}})[1]["result"]
        assert json.loads(refused["content"][0]["text"]) == {"status": "episode_over"}


@pytest.mark.skipif(not HARBOR_PYTHON.exists(), reason="needs an interpreter with fastmcp ($HARBOR_PYTHON)")
def test_mcp_with_a_real_client(tmp_path):
    with cell(tmp_path) as server:
        check = Path(__file__).with_name("mcp_client_check.py")
        ran = subprocess.run([str(HARBOR_PYTHON), str(check), server.url + "/mcp"], capture_output=True, text=True, timeout=120)
        assert ran.returncode == 0, ran.stderr[-3000:]
        seen = json.loads(ran.stdout.strip().splitlines()[-1])
        assert seen["tools"] == TOOLS
        assert seen["state"]["status"] == "ok" and seen["state"]["calls_allowed"] == 600
        assert seen["image"] == [["text", None], ["image", "image/png"]] and seen["image_bytes"] > 10000
        assert seen["invalid"]["status"] == "invalid"
        assert server.request("GET", "/status")[1]["calls_used"] == 3
