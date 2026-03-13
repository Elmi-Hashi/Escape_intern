# AI Escape Room

An AI-powered, procedurally generated escape room game. Each playthrough creates a unique story, rooms, puzzles, and images — all driven by large language models. The player navigates rooms, inspects objects, and solves puzzles through natural language in a browser-based interface.

---

## How it works (overview)

- **Frontend** — a React app running in your browser. It shows the current room image, a map, your inventory, narrator text, and an input bar for typing actions.
- **Backend** — a FastAPI server that manages game sessions, runs six specialized LLM agents to judge your actions, narrate events, and generate the story, and talks to an external image generation service.
- **Image generation** — a separate MCP server running on a remote machine (accessible only via Tailscale VPN) that generates room and item artwork in the background.

---

## Prerequisites

### Python (backend)

- **Python 3.10+** required — `escape_room/procgen.py`, `escape_room/engine.py`, and `escape_room/util.py` use native `X | Y` union type hints (a Python 3.10+ feature).
- **Python 3.12 recommended and tested.**

Check your version:
```bash
python3 --version
```

### Node.js (frontend)

- **Node.js 18+** required — Vite 7 (the frontend build tool) requires it.
- npm is bundled with Node.js, no separate install needed.

Check your version:
```bash
node --version
```

### API key

You need an OpenAI API key set as an environment variable before starting the backend:

```bash
# Linux/macOS
export OPENAI_API_KEY="sk-..."

# Windows PowerShell
$env:OPENAI_API_KEY = "sk-..."
```

### Tailscale (optional — for image generation)

The image generation server runs on a machine that is only reachable via Tailscale VPN. If you are not on the same Tailscale network, images will fail silently unless you disable image generation:

```bash
export MCP_IMAGE_ENABLED=false   # Linux/macOS
$env:MCP_IMAGE_ENABLED = "false" # Windows PowerShell
```

See [tailscale.com](https://tailscale.com) for installation if you need access.

---

## Installation

Run these commands from the **project root** (`project/`). The virtual environment is created at the project root, not inside `backend/`.

**Linux / macOS**
```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r backend/requirements.txt && cd frontend && npm install && cd ..
```

**Windows (PowerShell)**
```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r backend\requirements.txt; cd frontend; npm install; cd ..
```

---

## Environment variables

All variables are optional except `OPENAI_API_KEY`.

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | *(required)* | Your OpenAI API key |
| `LLM_MODEL` | `gpt-4o-mini` | Which model to use for all LLM agents |
| `LLM_BASE_URL` | *(none)* | Custom OpenAI-compatible base URL (e.g. a local Ollama or LM Studio server). Setting this swaps all cloud calls for a locally running model. |
| `LLM_API_KEY` | falls back to `OPENAI_API_KEY` | API key for a custom LLM endpoint |
| `MCP_SERVER_URL` | *(required for images)* | URL of the MCP image generation server — e.g. `http://<your-mcp-server-ip>:8000/mcp` |
| `MCP_IMAGE_ENABLED` | `true` | Set to `false` to disable image generation entirely |

---

## Running the app

Open two terminals, both from the project root.

**Terminal 1 — backend**
```bash
source .venv/bin/activate       # Windows: .\.venv\Scripts\Activate.ps1
cd backend
uvicorn server:app --host 0.0.0.0 --port 8080
```

**Terminal 2 — frontend (development)**
```bash
cd frontend
npm run dev
```

Then open your browser at **http://localhost:5173**.

> The frontend Vite dev server proxies all `/api/*` requests to `http://localhost:8080`, so the two processes communicate automatically.

---

> For the full architecture breakdown, agent pipeline, and design rationale see the [project overview README](../README.md).

---

## Project structure

```
project/
├── .venv/                  # Python virtual environment (created by you, gitignored)
├── backend/
│   ├── escape_room/
│   │   ├── config.py       # Env var loading, OpenAI client init
│   │   ├── engine.py       # Game mechanics: movement, puzzle dispatch, tools
│   │   ├── image_client.py # MCP client for image generation
│   │   ├── intent.py       # Intent parsing helpers
│   │   ├── llm_api.py      # All six LLM agent call functions
│   │   ├── procgen.py      # Procedural story/room/graph generation
│   │   ├── prompts.py      # System prompts for every agent
│   │   └── util.py         # State helpers, logging
│   ├── main.py             # CLI version of the game (no server, for testing)
│   ├── server.py           # FastAPI app — endpoints, session management
│   └── requirements.txt
└── frontend/
    ├── src/
    │   ├── components/     # React components (RoomImage, RoomMap, NarratorBox, …)
    │   ├── api.js          # All fetch calls to the backend
    │   └── App.jsx         # Root component, game state
    ├── vite.config.js      # Vite config + /api proxy rule
    └── package.json
```
