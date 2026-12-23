"""Run by test_mcp.py with an interpreter that has the `fastmcp` package: a real MCP client against the facade.
Prints one JSON line with what it saw."""

import asyncio
import json
import sys

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport


async def main(url: str) -> None:
    async with Client(StreamableHttpTransport(url)) as client:
        tools = await client.list_tools()
        state = await client.call_tool("get_state", {})
        image = await client.call_tool("get_image", {"camera": "wrist"})
        invalid = await client.call_tool("wait", {"seconds": -1})
        print(json.dumps({
            "tools": [tool.name for tool in tools],
            "state": json.loads(state.content[0].text),
            "image": [[block.type, getattr(block, "mimeType", None)] for block in image.content],
            "image_bytes": len(image.content[1].data),
            "invalid": json.loads(invalid.content[0].text),
        }))  # fmt: skip


asyncio.run(main(sys.argv[1]))
