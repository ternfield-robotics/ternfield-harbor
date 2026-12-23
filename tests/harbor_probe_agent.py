"""A Harbor agent without a model, for checking a generated task under real docker:

    PYTHONPATH=tests harbor run --path tasks/pick_one-l0 --agent harbor_probe_agent:ProbeAgent

It writes the MCP servers Harbor handed it to `mcp_servers.json` in its log directory, then speaks MCP to each from
inside the agent's container with the standard library only (initialize, tools/list, one `get_image`) and writes
what it saw to `mcp_probe.json`. It makes one tool call and does not finish the job: the reward is 0.
"""

import json
from typing import override

from harbor.agents.base import BaseAgent
from harbor.agents.capabilities import AgentCapabilities
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

CLIENT = r'''
import base64, io, json, sys, urllib.request
from PIL import Image

def rpc(url, method, params, request_id):
    body = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=120) as response:
        return json.loads(response.read())["result"]

url = sys.argv[1]
started = rpc(url, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "probe", "version": "0"}}, 1)
tools = [tool["name"] for tool in rpc(url, "tools/list", {}, 2)["tools"]]
content = rpc(url, "tools/call", {"name": "get_image", "arguments": {"camera": "wrist"}}, 3)["content"]
png = base64.b64decode(next(block["data"] for block in content if block["type"] == "image"))
image = Image.open(io.BytesIO(png))
print(json.dumps({"url": url, "server": started["serverInfo"], "protocol": started["protocolVersion"], "tools": tools,
                  "content": [[block["type"], block.get("mimeType")] for block in content],
                  "image": {"format": image.format, "size": list(image.size), "bytes": len(png)},
                  "text": json.loads(content[0]["text"])}))
'''


class ProbeAgent(BaseAgent):
    capabilities = AgentCapabilities(mcp_servers=True)

    @staticmethod
    @override
    def name() -> str:
        return "ternfield-probe"

    @override
    def version(self) -> str:
        return "1.0.0"

    @override
    async def setup(self, environment: BaseEnvironment) -> None:
        pass

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        servers = [server.model_dump(mode="json") for server in self.mcp_servers]
        (self.logs_dir / "mcp_servers.json").write_text(json.dumps(servers, indent=1))
        (self.logs_dir / "instruction_seen.md").write_text(instruction)
        seen = []
        for server in servers:
            command = f"cat > /tmp/mcp_probe.py <<'PROBE'\n{CLIENT}\nPROBE\nid -un; python3 /tmp/mcp_probe.py {server['url']}"
            ran = await environment.exec(command, timeout_sec=180)
            seen.append({"return_code": ran.return_code, "stdout": ran.stdout, "stderr": ran.stderr})
        (self.logs_dir / "mcp_probe.json").write_text(json.dumps(seen, indent=1))
