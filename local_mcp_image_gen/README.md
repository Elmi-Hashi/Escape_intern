# MCP Image Generation Server

This is the image generation service for the AI Escape Room project. It runs on a dedicated GPU machine alongside [AUTOMATIC1111 Stable Diffusion WebUI](https://github.com/AUTOMATIC1111/stable-diffusion-webui). The game backend (on a separate machine) sends image requests over Tailscale VPN as MCP tool calls → this server builds a Stable Diffusion prompt → forwards it to A1111 WebUI's local REST API → returns the result as a base64 PNG.

The server exposes two MCP tools:
- `escape_room_generate_room_image` — atmospheric 512×512 room scene
- `escape_room_generate_item_image` — inventory item icon at 256×256

**No GPU? No problem.** Set `PROVIDER=mock` to generate instant SVG placeholder images for local development.

---

## Prerequisites

### 1. Hardware

- **NVIDIA GPU recommended** — A1111 WebUI's CPU mode is too slow for interactive use (minutes per image). 4 GB+ VRAM for SD 1.5 models; 8 GB+ for SDXL.

### 2. Stable Diffusion WebUI (AUTOMATIC1111)

A1111 manages its **own internal Python 3.10 virtual environment** when first launched — you do not need to create one for it. You only need Python 3.10 available on the system.

- Install guide & releases: https://github.com/AUTOMATIC1111/stable-diffusion-webui
- **Must be started with the `--api` flag** to expose the REST API this server calls.
- Listens on `http://127.0.0.1:7860` by default (localhost only — not exposed to the network).

### 3. Python for the MCP server

- **Python 3.10+** — the MCP server code uses no newer syntax, but 3.10 matches A1111's requirement and keeps the environments consistent.
- The MCP server uses its **own `.venv`** inside this folder, separate from A1111's internal venv.

### 4. Tailscale

This machine must be enrolled in the project Tailscale tailnet. The MCP server binds to `0.0.0.0:8000`, but port 8000 is only reachable by other Tailscale-enrolled devices — not from the public internet.

- Install: https://tailscale.com/download
- After install: `tailscale up` and authenticate with your account.

---

## Installation (MCP server only)

Run from inside the `local_mcp_image_gen/` directory. A1111 installs itself separately.

**Linux / macOS**
```bash
python3.10 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
```

**Windows (PowerShell)**
```powershell
py -3.10 -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt
```

---

## Running

> **Order matters:** start Stable Diffusion WebUI first, then the MCP server.

### Step 1 — Start A1111 WebUI with the API flag

**Linux / macOS** (from the A1111 repo directory):
```bash
./webui.sh --api
```

**Windows** (from the A1111 repo directory):

Open `webui-user.bat` in a text editor and add `--api` to the `COMMANDLINE_ARGS` line:
```bat
set COMMANDLINE_ARGS=--api
```
Then run `webui-user.bat`. Wait for the message `Running on local URL: http://127.0.0.1:7860`.

### Step 2 — Start the MCP server

From `local_mcp_image_gen/`:

```bash
source .venv/bin/activate        # Windows: .\.venv\Scripts\Activate.ps1
python image_gen_server.py
# Listening on http://0.0.0.0:8000
```

The game backend should point `MCP_SERVER_URL` to `http://<your-tailscale-ip>:8000/mcp`.

### Running without a GPU (mock mode)

Generates deterministic SVG placeholder images instantly — useful for development on a machine without a GPU:

```bash
PROVIDER=mock python image_gen_server.py          # Linux/macOS
$env:PROVIDER="mock"; python image_gen_server.py  # Windows PowerShell
```

---

## Environment variables

### MCP server

| Variable | Default | Description |
|---|---|---|
| `PROVIDER` | `a1111` | Image backend: `a1111` (real SD) or `mock` (SVG, no GPU) |
| `MCP_HOST` | `0.0.0.0` | Network interface to bind |
| `MCP_PORT` | `8000` | Port the MCP server listens on |

### A1111 provider (`providers/a1111_webui.py`)

| Variable | Default | Description |
|---|---|---|
| `A1111_URL` | `http://127.0.0.1:7860` | Base URL of the running A1111 WebUI |
| `A1111_TIMEOUT` | `300` | Seconds to wait per request (GPU inference can be slow) |
| `A1111_STEPS` | `24` | Diffusion steps (higher = better quality, slower) |
| `A1111_CFG_SCALE` | `6.0` | CFG scale — how strictly the image follows the prompt |
| `A1111_SAMPLER` | `DPM++ 2M Karras` | Sampler algorithm |
| `A1111_NEGATIVE_PROMPT` | `people, character, blurry, low quality, watermark, text` | Global negative prompt |

Per-call overrides for `steps`, `cfg_scale`, `sampler_name`, `seed`, and `model_checkpoint` can be passed directly as tool arguments from the game backend.

---

## Architecture

```
  Game Backend (developer machine or server)
  ──────────────────────────────────────────
  escape_room/image_client.py  (ImageMCPClient)
    │
    │  1. MCP initialize + list_tools handshake
    │  2. call_tool: escape_room_generate_room_image(room_name, room_description, theme, objects, mood, ...)
    │  3. call_tool: escape_room_generate_item_image(item_name, theme, context, ...)
    │     [MCP streamable-HTTP protocol over JSON-RPC]
    │
    │  ════════════ Tailscale VPN ════════════════════
    ▼
  This machine (GPU server)
  ──────────────────────────────────────────────────────────
  image_gen_server.py  (FastMCP — port 8000)
    │
    │  build_room_prompt() or item prompt string
    │  selects provider via PROVIDER env var
    │
    ├── PROVIDER=a1111  (default)
    │     providers/a1111_webui.py
    │       POST http://127.0.0.1:7860/sdapi/v1/txt2img  (JSON payload)
    │                          │
    │                          ▼
    │            AUTOMATIC1111 Stable Diffusion WebUI  (port 7860)
    │              bound to 127.0.0.1 only — NOT reachable from network
    │              runs txt2img inference on local GPU
    │              returns: { "images": ["<base64 PNG>"], "info": "..." }
    │
    └── PROVIDER=mock  (testing / no GPU)
          providers/mock_provider.py
            deterministic SVG based on prompt hash — instant, no GPU

  Response returned to game backend:
    { "image_data": "data:image/png;base64,...",
      "seed": 1234, "generation_time_sec": 8.4,
      "prompt_used": "...", "dimensions": "512x512" }
    → cached in backend memory by session+room/item key
    → served to frontend via GET /room-image and /item-image endpoints
```

**Security note:** A1111 WebUI is bound to `127.0.0.1` only and is never reachable from the network. Only the MCP server at port 8000 is accessible, and only to Tailscale-enrolled devices. No public firewall rules or port forwarding are needed.

---

## MCP tools reference

### `escape_room_generate_room_image`

Generates an atmospheric scene for a game room.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `room_name` | str | *(required)* | Room identifier (e.g. `"stone cell"`) |
| `room_description` | str | *(required)* | Short description of the room |
| `theme` | str | `"dark fantasy"` | Visual theme (e.g. `"medieval dungeon"`, `"sci-fi"`) |
| `objects` | list[str] | `[]` | Notable objects to include in the scene |
| `mood` | str | `"mysterious"` | Lighting/atmosphere: `mysterious`, `tense`, `eerie`, `hopeful`, `dark`, `triumphant` |
| `width` | int | `512` | Image width in pixels |
| `height` | int | `512` | Image height in pixels |
| `seed` | int | random | Generation seed for reproducibility |
| `steps` | int | `30` | Diffusion steps |
| `cfg_scale` | float | `6` | CFG scale |
| `sampler_name` | str | A1111 default | Sampler override |
| `model_checkpoint` | str | A1111 active model | SD model checkpoint name |

### `escape_room_generate_item_image`

Generates a small inventory icon for a game item.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `item_name` | str | *(required)* | Item name (e.g. `"rusty key"`) |
| `theme` | str | `"dark fantasy"` | Visual theme |
| `context` | str | `""` | Where the item was found (used in prompt) |
| `width` | int | `256` | Image width |
| `height` | int | `256` | Image height |
| `seed` | int | random | Generation seed |
| `steps` | int | `25` | Diffusion steps |
| `cfg_scale` | float | `6` | CFG scale |
| `sampler_name` | str | A1111 default | Sampler override |
| `model_checkpoint` | str | A1111 active model | SD model checkpoint name |

---

## File structure

```
local_mcp_image_gen/
├── image_gen_server.py   # FastMCP server — registers tools, builds prompts, routes to provider
├── mcp_client.py         # Standalone MCP client (mirrors game backend's image_client.py)
├── requirements.txt      # Python dependencies for this module's venv
├── providers/
│   ├── __init__.py
│   ├── a1111_webui.py    # POSTs to A1111 /sdapi/v1/txt2img, returns base64 PNG dict
│   └── mock_provider.py  # Generates SVG placeholder (no GPU required)
```
