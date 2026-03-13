"""
MCP Image Generation Server — A1111 WebUI Edition
==================================================

A Model Context Protocol server that forwards image generation requests
to a running AUTOMATIC1111 Stable Diffusion WebUI instance.

Exposes a FastAPI / streamable-HTTP endpoint so it can be reached over
a Tailscale VPN from any machine on the network.

IMPORTANT LESSON LEARNED:
  FastMCP auto-generates a Pydantic model from your function signature.
  Do NOT pass a single `params: MyModel` argument — instead, use flat
  keyword arguments directly. FastMCP inspects each parameter's type
  annotation and builds the JSON Schema automatically.

  WRONG:  async def my_tool(params: MyModel) -> str:
  RIGHT:  async def my_tool(name: str, count: int = 10) -> str:

RUNNING:
  # Default: HTTP on 0.0.0.0:8000 using a1111 backend
  python image_gen_server.py

  # Override host/port via env vars
  MCP_HOST=100.x.x.x MCP_PORT=9000 python image_gen_server.py

  # Use mock provider (no SD WebUI needed)
  PROVIDER=mock python image_gen_server.py

  # Explicit stdio mode (for local subprocess use)
  python image_gen_server.py --transport stdio
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import json
import argparse
import logging
from typing import Optional, List

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("escape_room_image_mcp")


# ═══════════════════════════════════════════════
# 1. SERVER INIT
# ═══════════════════════════════════════════════

mcp = FastMCP("escape_room_image_mcp")


# ═══════════════════════════════════════════════
# 2. PROVIDER LOADING
# ═══════════════════════════════════════════════

def _load_provider_func():
    provider = os.environ.get("PROVIDER", "a1111").lower()
    if provider == "mock":
        from providers.mock_provider import generate_image
    elif provider == "a1111":
        from providers.a1111_webui import generate_image
    else:
        raise ValueError(f"Unknown PROVIDER '{provider}'. Valid options: a1111, mock")
    logger.info(f"Loaded provider: {provider}")
    return generate_image

_generate_image = _load_provider_func()


# ═══════════════════════════════════════════════
# 3. PROMPT ENGINEERING
# ═══════════════════════════════════════════════

def build_room_prompt(
    room_name: str, room_description: str, theme: str,
    objects: List[str], mood: str,
) -> str:
    objects_str = ", ".join(objects[:6]) if objects else ""
    mood_styles = {
        "mysterious": "dim moody lighting, deep shadows, cool blue-green tones",
        "tense": "harsh directional light, high contrast, warm shadows",
        "eerie": "pale sickly light, fog, desaturated colors",
        "hopeful": "warm golden light filtering in, soft highlights",
        "dark": "near-darkness, single light source, heavy shadows",
        "triumphant": "bright dramatic light, warm golden tones",
    }
    style = mood_styles.get(mood.lower(), mood_styles["mysterious"])
    prompt = (
        f"Interior scene of a {mood} {room_name} in a {theme} setting. "
        f"{room_description} "
    )
    if objects_str:
        prompt += f"Notable elements: {objects_str}. "
    prompt += (
        f"Lighting: {style}. "
        f"Style: detailed video game concept art, atmospheric, "
        f"first-person perspective, painterly textures, no text, no UI elements."
    )
    return prompt.strip()


# ═══════════════════════════════════════════════
# 4. TOOLS — FLAT PARAMETERS
# ═══════════════════════════════════════════════
#
# FastMCP inspects your function signature and builds
# a JSON Schema from the individual parameters.
#
# The client sends arguments as a flat dict:
#   {"room_name": "cell", "room_description": "...", ...}
#
# FastMCP validates each one, then calls your function
# with them as keyword arguments.

@mcp.tool(
    name="escape_room_generate_room_image",
    annotations={
        "title": "Generate Room Image",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def generate_room_image(
    room_name: str,
    room_description: str,
    theme: str = "dark fantasy",
    objects: Optional[List[str]] = None,
    mood: str = "mysterious",
    width: int = 768,
    height: int = 512,
    seed: Optional[int] = None,
    negative_prompt: Optional[str] = None,
    steps: Optional[int] = 30,
    cfg_scale: Optional[float] = 6,
    sampler_name: Optional[str] = None,
    model_checkpoint: Optional[str] = None,
) -> str:
    """Generate an atmospheric image for an escape room scene.

    Creates a visual representation of a room based on its description,
    theme, objects, and mood. Best used when a player enters a new room
    or uses the 'look' command.
    """
    if not room_name.strip():
        return json.dumps({"error": "room_name must not be empty"})

    if not room_description.strip():
        return json.dumps({"error": "room_description must not be empty"})

    objects = objects or []

    prompt = build_room_prompt(room_name, room_description, theme, objects, mood)

    try:
        result = await _generate_image(
            prompt=prompt,
            width=width,
            height=height,
            seed=seed,
            negative_prompt=negative_prompt,
            steps=steps,
            cfg_scale=cfg_scale,
            sampler_name=sampler_name,
            model_checkpoint=model_checkpoint,
        )
    except Exception as e:
        return json.dumps({"error": str(e), "prompt_used": prompt})

    result["prompt_used"] = prompt
    result["context"] = {"type": "room", "room": room_name}
    return json.dumps(result)


@mcp.tool(
    name="escape_room_generate_item_image",
    annotations={
        "title": "Generate Item Image",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def generate_item_image(
    item_name: str,
    theme: str = "dark fantasy",
    context: str = "",
    width: int = 256,
    height: int = 256,
    seed: Optional[int] = None,
    steps: Optional[int] = 25,
    cfg_scale: Optional[float] = 6,
    sampler_name: Optional[str] = None,
    model_checkpoint: Optional[str] = None,
) -> str:
    """Generate a small inventory item icon for an escape room.

    Creates a visual for a pickable item the player can carry.
    Used to populate the inventory sidebar with item images.
    """
    if not item_name.strip():
        return json.dumps({"error": "item_name must not be empty"})

    context_clause = f", found in {context}" if context else ""
    prompt = (
        f"escape room game inventory item icon: {item_name}{context_clause}, "
        f"{theme} art style, isolated on dark background, "
        "detailed prop, no people, no text, no UI"
    )

    try:
        result = await _generate_image(
            prompt=prompt,
            width=width,
            height=height,
            seed=seed,
            steps=steps,
            cfg_scale=cfg_scale,
            sampler_name=sampler_name,
            model_checkpoint=model_checkpoint,
        )
    except Exception as e:
        return json.dumps({"error": str(e), "prompt_used": prompt})

    result["prompt_used"] = prompt
    result["context"] = {"type": "item", "item": item_name}
    return json.dumps(result)


# ═══════════════════════════════════════════════
# 5. ENTRYPOINT
# ═══════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Escape Room Image MCP Server")
    parser.add_argument(
        "--transport", choices=["stdio", "http"], default="http",
        help="Transport mode (default: http)"
    )
    parser.add_argument(
        "--host", default=os.environ.get("MCP_HOST", "0.0.0.0"),
        help="Bind address for HTTP mode (default: 0.0.0.0)"
    )
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("MCP_PORT", "8000")),
        help="Port for HTTP mode (default: 8000)"
    )
    args = parser.parse_args()

    provider = os.environ.get("PROVIDER", "a1111")
    logger.info(f"Starting MCP server: transport={args.transport}, provider={provider}")

    if args.transport == "http":
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        if args.host not in ("127.0.0.1", "localhost", "::1"):
            mcp.settings.transport_security = TransportSecuritySettings(
                enable_dns_rebinding_protection=False
            )
        logger.info(f"Listening on http://{args.host}:{args.port}")
        mcp.run(transport="streamable-http")
    else:
        logger.info("Running in stdio mode (JSON-RPC over stdin/stdout)")
        mcp.run()
