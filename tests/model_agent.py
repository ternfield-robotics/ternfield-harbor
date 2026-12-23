"""A chat model drives one attempt through a running cellserver's MCP endpoint: a plain tool-calling loop.

    TT1_API_KEY=... python tests/model_agent.py --mcp http://127.0.0.1:8000/mcp \\
        --instruction tasks/shop_press_start-l0/instruction.md --model MODEL --base-url https://host/v1 --log agent.jsonl

The model is asked over the OpenAI-compatible chat completions API: the task's instruction.md as the one user
message, the MCP server's tools as function specs, a tool result as a `tool` message holding its JSON text, the
images of a reply's results in a `user` message after them. The whole history is sent every time. The loop ends
with `finish`, with a result that says the attempt is over, or with a reply without a tool call. The server keeps
the clock: the time a reply takes is charged because the next call arrives that much later.

Standard library only. One JSON line per reply goes to --log: the seconds the model took, the usage the API
reported, the reply's text and its calls with their results (no images). The API key is read from the environment
and is written nowhere.
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

ENDPOINT = "/chat/completions"
API_KEY_ENV = "TT1_API_KEY"
PROTOCOL_VERSION = "2025-06-18"
NOT_AN_OBJECT = "the arguments must be a JSON object"


def post(url: str, body: dict, timeout_s: float, api_key: str | None = None) -> dict | None:
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    if api_key is not None:
        request.add_header("Authorization", f"Bearer {api_key}")
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise SystemExit(f"{url} answered HTTP {error.code}: {error.read().decode(errors='replace')[:500]}")
    except OSError as error:
        raise SystemExit(f"no answer from {url}: {type(error).__name__}: {error}")
    return json.loads(raw) if raw else None


class Mcp:
    """The cellserver's MCP endpoint: one JSON-RPC request per POST, answered as plain JSON."""

    def __init__(self, url: str):
        self.url, self.requests = url, 0
        client = {"name": "model_agent", "version": "0"}
        self.rpc("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": client})
        post(self.url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, 60)

    def rpc(self, method: str, params: dict | None = None) -> dict:
        self.requests += 1
        message = {"jsonrpc": "2.0", "id": self.requests, "method": method, "params": params or {}}
        answer = post(self.url, message, 600)
        if "error" in answer:
            raise SystemExit(f"MCP {method}: {answer['error']}")
        return answer["result"]

    def function_specs(self) -> list[dict]:
        return [
            {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["inputSchema"]}}
            for t in self.rpc("tools/list")["tools"]
        ]  # fmt: skip

    def call(self, name: str, arguments: dict) -> tuple[str, list[dict]]:
        """One tool call: the result's JSON text and the image blocks that came with it."""
        content = self.rpc("tools/call", {"name": name, "arguments": arguments})["content"]
        return content[0]["text"], [block for block in content if block["type"] == "image"]


def image_message(name: str, arguments: dict, images: list[dict]) -> dict:
    content = [{"type": "text", "text": f"The image returned by {name}({json.dumps(arguments)}):"}]
    for image in images:
        content.append({"type": "image_url", "image_url": {"url": f"data:{image['mimeType']};base64,{image['data']}"}})
    return {"role": "user", "content": content}


def carry_out(mcp: Mcp, tool_call: dict) -> tuple[dict, dict | None, dict]:
    """One tool call of a reply: the `tool` message that answers it, the message with its images if it has any,
    and what goes into the log."""
    function = tool_call.get("function") or {}
    name = str(function.get("name"))
    try:
        arguments = json.loads(function.get("arguments") or "{}")
    except (TypeError, ValueError):
        arguments = None
    if isinstance(arguments, dict):
        text, images = mcp.call(name, arguments)
    else:  # MCP takes an object only, so this call never reaches the server and is not counted there
        text, images = json.dumps({"status": "invalid", "error": NOT_AN_OBJECT}), []
    answer = {"role": "tool", "tool_call_id": tool_call.get("id"), "content": text}
    pictures = image_message(name, arguments, images) if images else None
    return answer, pictures, {"name": name, "arguments": function.get("arguments"), "result": json.loads(text)}


SYSTEM_TEXT = (
    "You control the robot through the tools offered to you as functions. They are the tools of the robot's MCP server "
    "named in the instruction that follows. You have no shell and no Python client here."
)


def run(args: argparse.Namespace, api_key: str, log) -> str:
    """Drive the attempt until it ends or the model stops calling tools; returns why the loop ended."""
    url = args.base_url.rstrip("/")
    url = url if url.endswith(ENDPOINT) else url + ENDPOINT
    messages = [{"role": "system", "content": SYSTEM_TEXT}, {"role": "user", "content": args.instruction.read_text()}]
    mcp = Mcp(args.mcp)  # the cell's clock starts here
    tools = mcp.function_specs()
    turn = 0
    while True:
        turn += 1
        sent = time.perf_counter()
        body = post(url, {"model": args.model, "messages": messages, "tools": tools}, args.request_timeout, api_key)
        wall_s = time.perf_counter() - sent
        try:
            reply = body["choices"][0]["message"]
        except (LookupError, TypeError):
            raise SystemExit(f"no message in the model endpoint's answer: {json.dumps(body)[:500]}")
        messages.append(reply)
        end, calls, pictures = None, [], []
        for tool_call in reply.get("tool_calls") or []:
            answer, picture, logged = carry_out(mcp, tool_call)
            messages.append(answer)
            pictures += [] if picture is None else [picture]
            calls.append(logged)
            result = logged["result"]
            if result.get("episode_over") or result.get("status") == "episode_over":
                end = f"the attempt ended with the call {logged['name']}"
                break
        messages += pictures  # after the results of the reply: a `tool` message holds text only
        if not calls:
            end = "the model replied without a tool call"
        if not end and turn >= args.max_replies:
            end = f"the agent stopped at its cap of {args.max_replies} replies"
        entry = {"turn": turn, "wall_s": round(wall_s, 3), "usage": body.get("usage"), "content": reply.get("content"), "calls": calls}
        log.write(json.dumps(entry) + "\n")
        log.flush()
        if end:
            log.write(json.dumps({"end": end, "turns": turn}) + "\n")
            return end


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--mcp", required=True, help="the cellserver's MCP endpoint, http://HOST:PORT/mcp")
    p.add_argument("--instruction", required=True, type=Path, help="the task's instruction.md")
    p.add_argument("--model", required=True)
    p.add_argument("--base-url", required=True, help=f"API base, e.g. https://host/v1; {ENDPOINT} is appended if missing")
    p.add_argument("--api-key-env", default=API_KEY_ENV, help="environment variable holding the API key")
    p.add_argument("--request-timeout", type=float, default=300.0, help="seconds to wait for one reply of the model")
    p.add_argument("--max-replies", type=int, default=120, help="the agent stops after this many replies of the model")
    p.add_argument("--log", required=True, type=Path, help="JSONL file, one line per reply; appended to")
    args = p.parse_args()
    if args.api_key_env not in os.environ:
        raise SystemExit(f"the API key is read from ${args.api_key_env}, which is not set")
    with open(args.log, "a") as log:
        print(run(args, os.environ[args.api_key_env], log))


if __name__ == "__main__":
    main()
