"""Probe the official MCP SDK on loopback with synthetic image data only.

Run in a disposable environment with mcp==2.3.0 and uvicorn. This probe uses
neither the PrecutTool database nor any application credentials.
"""

import asyncio
import base64
import socket

import uvicorn
from mcp import Client
from mcp.server import MCPServer
from mcp.server.mcpserver import Image

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "/x8AAwMCAO+a0scAAAAASUVORK5CYII="
)


async def probe():
    mcp = MCPServer("PrecutTool transport probe")

    @mcp.tool()
    def synthetic_frame() -> Image:
        """Return a synthetic PNG fixture."""
        return Image(data=PNG, format="png")

    app = mcp.streamable_http_app(stateless_http=True, json_response=True)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Probe listener did not start")
                await asyncio.sleep(0.01)
            async with Client(f"http://127.0.0.1:{port}/mcp") as client:
                tools = await client.list_tools()
                if [tool.name for tool in tools.tools] != ["synthetic_frame"]:
                    raise RuntimeError("Unexpected MCP tool discovery result")
                response = await client.call_tool("synthetic_frame")
                images = [item for item in response.content if item.type == "image"]
                if len(images) != 1 or images[0].mime_type != "image/png":
                    raise RuntimeError("Client did not receive a PNG image payload")
                if base64.b64decode(images[0].data) != PNG:
                    raise RuntimeError("Image bytes changed in transit")
            print("Streamable HTTP initialize/list/call and PNG payload passed")
        finally:
            server.should_exit = True
            await task


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(probe(), timeout=20))
