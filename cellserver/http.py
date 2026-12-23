"""The HTTP interface of an attempt.

    GET  /health      is the server up (does not start the clock)
    GET  /job         the system text, the job text, the tool specs and the limits (cellserver.attempt.job_texts)
    GET  /status      whether the attempt is over, and the calls used
    POST /call        {"tool": name, "args": {...}}                 -> {"result": {...}}
    POST /calls       {"calls": [{"tool": ..., "args": ...}, ...]}  -> {"results": [...]}   one reply's calls
    POST /mcp         the same tools as an MCP server (streamable HTTP)
    POST /judge       from inside the simulator's own machine only (`python -m cellserver.close`): end the attempt,
                      write the verdict and return it
    POST /reference   only if the server was started with the reference switched on: let the suite's scripted
                      reference do the job

No endpoint takes a credential. What an agent must not reach is closed by where the caller is (/judge) or by a
switch set when the server starts (/reference); the verdict is sealed with a key the agent never sees (seal.py).

The clock: the first request other than /health starts it. From then on the wall time between the end of one
/call, /calls or MCP tool call and the arrival of the next is charged to the cell as thinking time.
"""

import ipaddress
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import mcp
from .attempt import Attempt, Refused

MAX_BODY = 4 << 20  # bytes; a run_code call carries source text, nothing larger


class Handler(BaseHTTPRequestHandler):
    server_version = "cellserver/0.1"
    protocol_version = "HTTP/1.1"
    attempt: Attempt

    def log_message(self, format, *args) -> None:
        pass

    # -- plumbing ------------------------------------------------------------------

    def _send(self, status: int, body: dict | None) -> None:
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise Refused(413, "request too large")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            raise Refused(400, "the body must be JSON") from None

    def _local_only(self) -> None:
        if not is_local(self.client_address[0]):
            raise Refused(403, "forbidden: the judge answers callers on the simulator's own machine only")

    def _answer(self, route) -> None:
        received = time.monotonic()
        try:
            status, body = route(received)
        except Refused as refused:
            status, body = refused.status, {"error": str(refused)}
        except Exception as error:  # a fault of the server or the simulator: say so and stay up
            status, body = 500, {"error": f"{type(error).__name__}: {error}"}
        self._send(status, body)

    # -- routes --------------------------------------------------------------------

    def do_GET(self) -> None:
        self._answer(self._get)

    def do_POST(self) -> None:
        self._answer(self._post)

    def _get(self, received: float):
        if self.path == "/health":
            return 200, {"ok": True}
        if self.path == "/job":
            self.attempt.touch(received)
            return 200, self.attempt.texts
        if self.path == "/status":
            self.attempt.touch(received)
            return 200, self.attempt.status()
        if self.path == "/mcp":
            return 405, {"error": "this server opens no event stream; POST to /mcp"}
        return 404, {"error": "not found"}

    def _post(self, received: float):
        body = self._body()
        if self.path == "/judge":
            self._local_only()
            return 200, self.attempt.judge()
        if self.path == "/reference":
            return 200, self.attempt.reference()
        if self.path == "/call":
            name, args = _tool_call(body)
            raw = isinstance(body, dict) and body.get("raw_images") is True
            return 200, {"result": self.attempt.call([(name, args)], received, "http", raw)[0]}
        if self.path == "/calls":
            calls = body.get("calls") if isinstance(body, dict) else None
            if not isinstance(calls, list) or not calls:
                raise Refused(400, 'the body must be {"calls": [{"tool": ..., "args": ...}, ...]}')
            return 200, {"results": self.attempt.call([_tool_call(call) for call in calls], received, "http")}
        if self.path == "/mcp":
            return self._mcp(body, received)
        return 404, {"error": "not found"}

    def _mcp(self, message, received: float):
        self.attempt.touch(received)

        def call_tool(name: str, arguments) -> dict:
            return self.attempt.call([(name, arguments)], received, "mcp")[0]

        answer = mcp.handle(message, self.attempt.texts["tools"], call_tool)
        return (202, None) if answer is None else (200, answer)


def _tool_call(body) -> tuple[str, object]:
    if not isinstance(body, dict) or not isinstance(body.get("tool"), str):
        raise Refused(400, 'a call must be {"tool": name, "args": {...}}')
    return body["tool"], body.get("args", {})


def is_local(address: str) -> bool:
    """Is the caller on this machine (the loopback interface)?"""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_loopback or (ip.version == 6 and ip.ipv4_mapped is not None and ip.ipv4_mapped.is_loopback)


def serve(attempt: Attempt, host: str, port: int) -> ThreadingHTTPServer:
    handler = type("CellHandler", (Handler,), {"attempt": attempt})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server
