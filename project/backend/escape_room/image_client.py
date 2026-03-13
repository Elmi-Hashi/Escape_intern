"""
MCP Image Client — backend package copy
========================================

Connects to the remote image generation MCP server (image_gen_server.py)
running on the Tailscale machine. Used by server.py to pre-generate room
and item images at game start.

Configure via environment variables:
    MCP_SERVER_URL  — e.g. http://<your-mcp-server-ip>:8000/mcp
"""

import os
import json
import logging
from typing import Optional

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

logger = logging.getLogger(__name__)

DEFAULT_SERVER_URL = ""


class ImageMCPClient:
    """
    MCP client for the escape room image generation server.

    Use as an async context manager:

        async with ImageMCPClient(MCP_SERVER_URL) as client:
            result = await client.generate_room_image(room_name="cell", ...)
    """

    def __init__(self, server_url: str = ""):
        self.server_url = server_url or os.environ.get("MCP_SERVER_URL", DEFAULT_SERVER_URL)
        self._session: Optional[ClientSession] = None
        self._http_cm = None
        self._available_tools: list = []

    async def connect(self):
        logger.debug("Connecting to MCP server: %s", self.server_url)
        self._http_cm = streamablehttp_client(self.server_url)
        read_stream, write_stream, _ = await self._http_cm.__aenter__()
        self._session = ClientSession(read_stream, write_stream)
        await self._session.__aenter__()
        await self._session.initialize()
        logger.debug("MCP handshake complete")
        tools_response = await self._session.list_tools()
        self._available_tools = tools_response.tools
        logger.debug("Discovered tools: %s", [t.name for t in self._available_tools])

    async def disconnect(self):
        if self._session is not None:
            try:
                await self._session.__aexit__(None, None, None)
            except Exception:
                pass
            self._session = None
        if self._http_cm is not None:
            try:
                await self._http_cm.__aexit__(None, None, None)
            except Exception:
                pass
            self._http_cm = None
        logger.debug("MCP client disconnected")

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, *args):
        await self.disconnect()

    async def _call_tool(self, tool_name: str, arguments: dict) -> dict:
        if not self._session:
            raise RuntimeError("Not connected. Use 'async with ImageMCPClient(...) as client'.")
        logger.debug("Calling MCP tool: %s", tool_name)
        result = await self._session.call_tool(tool_name, arguments)
        for block in result.content:
            if block.type == "text":
                try:
                    parsed = json.loads(block.text)
                    if "error" in parsed:
                        logger.warning("MCP tool %s returned error: %s", tool_name, parsed["error"])
                    return parsed
                except json.JSONDecodeError:
                    return {"raw_text": block.text}
        return {"error": "No text content in MCP response"}

    async def generate_room_image(self, **kwargs) -> dict:
        return await self._call_tool("escape_room_generate_room_image", kwargs)

    async def generate_item_image(self, **kwargs) -> dict:
        return await self._call_tool("escape_room_generate_item_image", kwargs)

    def list_tools(self) -> list:
        return [
            {"name": t.name, "description": (t.description or "")[:120]}
            for t in self._available_tools
        ]
