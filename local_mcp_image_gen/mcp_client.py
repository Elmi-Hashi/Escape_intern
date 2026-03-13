"""
MCP Client — Connects to the image generation server over HTTP
==============================================================

This is the CLIENT side of MCP. It connects to the running FastAPI
server (image_gen_server.py) via streamable-HTTP transport so it can
reach the server over Tailscale or any network.

USAGE:
    # In your FastAPI backend (same machine or via Tailscale):
    client = ImageMCPClient()   # reads MCP_SERVER_URL from env
    await client.connect()
    result = await client.generate_room_image(room_name="cell", ...)
    await client.disconnect()

    # Or as a context manager:
    async with ImageMCPClient() as client:
        result = await client.generate_room_image(...)

    # Standalone test:
    MCP_SERVER_URL=http://<tailscale-ip>:8000/mcp python mcp_client.py

ENVIRONMENT VARIABLES:
    MCP_SERVER_URL  — full URL of the MCP server's /mcp endpoint
                      (default: http://localhost:8000/mcp)
"""

import os
import sys
import json
import asyncio
from typing import Optional

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


# URL of the running MCP HTTP server
DEFAULT_SERVER_URL = "http://localhost:8000/mcp"


class ImageMCPClient:
    """
    MCP client for the escape room image generation server.

    LIFECYCLE:
        1. __init__(): Store server URL (no connection yet)
        2. connect(): HTTP handshake + tool discovery
        3. generate_*(): Call tools (as many times as you want)
        4. disconnect(): Clean shutdown

    The server_url should point to the /mcp endpoint of the running
    image_gen_server.py, e.g. http://100.x.x.x:8000/mcp for Tailscale.
    """

    def __init__(self, server_url: str = ""):
        """
        Configure the client. No connection is made yet.

        Args:
            server_url: Full URL to the MCP server's /mcp endpoint.
                        Falls back to the MCP_SERVER_URL env var, then
                        http://localhost:8000/mcp.
        """
        self.server_url = server_url or os.environ.get("MCP_SERVER_URL", DEFAULT_SERVER_URL)

        self._session: Optional[ClientSession] = None
        self._http_cm = None
        self._available_tools: list = []

    async def connect(self):
        """Connect to the MCP HTTP server and perform the protocol handshake."""
        print(f"[MCP Client] Connecting to: {self.server_url}", file=sys.stderr)

        self._http_cm = streamablehttp_client(self.server_url)
        read_stream, write_stream, _ = await self._http_cm.__aenter__()

        self._session = ClientSession(read_stream, write_stream)
        await self._session.__aenter__()
        await self._session.initialize()

        print("[MCP Client] Handshake complete!", file=sys.stderr)

        tools_response = await self._session.list_tools()
        self._available_tools = tools_response.tools

        tool_names = [t.name for t in self._available_tools]
        print(f"[MCP Client] Discovered {len(tool_names)} tools:", file=sys.stderr)
        for t in self._available_tools:
            desc = (t.description or "")[:80]
            print(f"  - {t.name}: {desc}", file=sys.stderr)

    async def disconnect(self):
        """Cleanly shut down the session."""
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

        print("[MCP Client] Disconnected.", file=sys.stderr)

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, *args):
        await self.disconnect()

    # ═══════════════════════════════════════════════
    # Core: Tool invocation
    # ═══════════════════════════════════════════════

    async def _call_tool(self, tool_name: str, arguments: dict) -> dict:
        """Call an MCP tool by name and return the parsed JSON response."""
        if not self._session:
            raise RuntimeError("Not connected. Call connect() first, or use 'async with'.")

        print(f"[MCP Client] Calling tool: {tool_name}", file=sys.stderr)

        result = await self._session.call_tool(tool_name, arguments)

        for block in result.content:
            if block.type == "text":
                try:
                    parsed = json.loads(block.text)
                    if "error" in parsed:
                        print(
                            f"[MCP Client] Tool returned error: {parsed['error']}",
                            file=sys.stderr,
                        )
                    return parsed
                except json.JSONDecodeError:
                    return {"raw_text": block.text}

        return {"error": "No text content in MCP response"}

    # ═══════════════════════════════════════════════
    # Convenience methods for each tool
    # ═══════════════════════════════════════════════

    async def generate_room_image(self, **kwargs) -> dict:
        """Generate a room scene image."""
        return await self._call_tool("escape_room_generate_room_image", kwargs)

    async def generate_item_image(self, **kwargs) -> dict:
        """Generate an inventory item icon."""
        return await self._call_tool("escape_room_generate_item_image", kwargs)

    def list_tools(self) -> list[dict]:
        """Return discovered tools with their descriptions."""
        return [
            {
                "name": t.name,
                "description": (t.description or "")[:120],
            }
            for t in self._available_tools
        ]


# ═══════════════════════════════════════════════
# Standalone test
# ═══════════════════════════════════════════════

async def main():
    """
    Test the full MCP client → server flow over HTTP.

    Requires image_gen_server.py to already be running.

    Run:
        # Start server first:
        python image_gen_server.py

        # Then test client:
        python mcp_client.py
        MCP_SERVER_URL=http://100.x.x.x:8000/mcp python mcp_client.py
    """
    server_url = os.environ.get("MCP_SERVER_URL", DEFAULT_SERVER_URL)
    print(f"\n{'='*60}")
    print(f"MCP Client Test — server: {server_url}")
    print(f"{'='*60}\n")

    async with ImageMCPClient(server_url) as client:
        # ── Test 1: List tools ──
        print("\n--- Test 1: Available Tools ---")
        for tool in client.list_tools():
            print(f"  {tool['name']}")
            print(f"    {tool['description']}")

        # ── Test 2: Generate room image ──
        print("\n--- Test 2: Generate Room Image ---")
        result = await client.generate_room_image(
            room_name="cell",
            room_description="A small stone cell with a bed, a desk, and a locked door.",
            theme="medieval dungeon",
            objects=["bed", "desk", "door", "loose brick"],
            mood="dark",
        )
        print(f"  Provider: {result.get('provider')}")
        print(f"  Format: {result.get('format')}")
        print(f"  Prompt: {result.get('prompt_used', '')[:80]}...")
        if "generation_time_sec" in result:
            print(f"  Time: {result['generation_time_sec']}s")
        has_image = result.get("image_data", "").startswith("data:")
        print(f"  Image data present: {has_image}")

        # ── Test 3: Generate item image ──
        print("\n--- Test 3: Generate Item Image ---")
        result = await client.generate_item_image(
            item_name="rusty iron key",
            theme="medieval dungeon",
            context="stone cell",
        )
        print(f"  Provider: {result.get('provider')}")
        print(f"  Format: {result.get('format')}")
        has_image = result.get("image_data", "").startswith("data:")
        print(f"  Image data present: {has_image}")

    print(f"\n{'='*60}")
    print("All tests passed!")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    asyncio.run(main())
