"""The MCP facade: the attempt's tools over MCP's streamable HTTP transport, answered as plain JSON.

Only what a tool server needs is here: initialize, ping, tools/list and tools/call. A request is one JSON-RPC
message; the answer is one JSON object (the transport allows a server to answer a POST with `application/json`
instead of an event stream), and the server keeps no MCP session. The tools, their descriptions and their argument
schemas are the suite's tool specs of the attempt's mode; a result is the tool's result as JSON text, followed by
each image it returned as image content.
"""

import json

from . import __doc__ as ABOUT

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "ternfield-cell", "title": "Ternfield robot cell", "version": "0.1.0"}
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602


def _error(request_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _tools(specs: list[dict]) -> list[dict]:
    return [
        {"name": spec["name"], "description": spec["description"], "inputSchema": spec["parameters"]} for spec in specs
    ]


def _content(result: dict) -> list[dict]:
    images = result.get("images", {})
    told = {key: value for key, value in result.items() if key != "images"}
    content = [{"type": "text", "text": json.dumps(told)}]
    content += [{"type": "image", "data": data, "mimeType": "image/png"} for data in images.values()]
    return content


def handle(message, specs: list[dict], call_tool) -> dict | None:
    """Answer one JSON-RPC message; None for a notification. `call_tool(name, arguments)` carries out a tool call
    and returns its result with images as base64 PNG."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _error(None, INVALID_REQUEST, "one JSON-RPC 2.0 request per POST")
    if "id" not in message:
        return None
    request_id, method, params = message["id"], message["method"], message.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {
            "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
            "instructions": ABOUT,
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": _tools(specs)}
    elif method == "tools/call":
        if not isinstance(params.get("name"), str):
            return _error(request_id, INVALID_PARAMS, "tools/call needs the tool's name")
        result = {"content": _content(call_tool(params["name"], params.get("arguments") or {})), "isError": False}
    else:
        return _error(request_id, METHOD_NOT_FOUND, f"no method {method!r}")
    return {"jsonrpc": "2.0", "id": request_id, "result": result}
