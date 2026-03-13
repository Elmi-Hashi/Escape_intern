# AI Escape Room — Microsoft Internship Project

> **Internship:** Microsoft Dev Center Tromsø, Norway — 3-week student project (March 2026)
> **Team:** 3 students

---

## About This Project

This project was developed during a 3-week internship at **Microsoft Dev Center in Tromsø** by a group of three students. The internship gave us the opportunity to explore the rapidly evolving landscape of **large language model (LLM) agents** — a field that has seen enormous growth in the past year and is increasingly central to how modern software is built, operated, and automated.

The driving question behind the project was: *How do you actually build something useful with LLMs?* Not just call an API and display output, but architect a multi-agent system where models take on distinct roles, pass structured context between each other, and produce coherent, emergent behavior — all while integrating with external tools and local services.

To explore this in a fun and tangible way, we built an **AI-powered escape room game** — entirely playable in the browser, with a unique story, rooms, puzzles, and images generated from scratch on every playthrough.

### What We Explored

- Making structured **API calls to cloud LLM models** (OpenAI `gpt-4o-mini` / `o4-mini`)
- Designing a **multi-agent pipeline** where specialized agents handle distinct steps
- Configuring the system to support **local LLM models** (via Ollama / LM Studio) as a drop-in replacement
- Building and hosting our own **MCP (Model Context Protocol) server** for image generation
- Connecting a remote GPU machine over **Tailscale VPN** without exposing any ports
- Async orchestration, session management, and frontend polling patterns

---

## What Is It?

An **AI-powered, procedurally generated escape room** that runs in the browser.

Every time you start a new game:
- A unique **story theme, setting, and premise** is invented by an LLM
- Rooms are designed with specific objects, zones, and puzzles — all generated fresh
- You interact by typing natural language: *"inspect the desk"*, *"use the key on the door"*
- Six specialized LLM agents interpret your actions, judge outcomes, and narrate events
- Room scenes and item icons are generated as **Stable Diffusion images** in the background

The game ends when you solve all the puzzles and escape.

---

## Architecture Overview

The system has three independent components:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          PLAYER'S MACHINE (Laptop)                          │
│                                                                             │
│  ┌──────────────────────┐       ┌──────────────────────────────────────┐    │
│  │   Browser            │       │   FastAPI Backend (Python)           │    │
│  │   React Frontend     │◄─────►│   localhost:8080                     │    │
│  │   localhost:5173     │  REST │                                      │    │
│  │                      │       │  • Session management                │    │
│  │  • Game UI           │       │  • Procedural generation             │    │
│  │  • Room/item images  │       │  • LLM agent orchestration           │    │
│  │  • Map sidebar       │       │  • Puzzle engine                     │    │
│  │  • Narrative history │       │  • Image cache                       │    │
│  └──────────────────────┘       └─────────────────┬────────────────────┘    │
│                                                   │                         │
│                                                   │ MCP over HTTP           │
│                                                   │ (Tailscale VPN)         │
└───────────────────────────────────────────────────┼─────────────────────────┘
                                                    │
                                         ┌──────────▼──────────────────────┐
                                         │  External GPU Machine           │
                                         │  (separate network)             │
                                         │                                 │
                                         │  MCP Image Server (Python)      │
                                         │  port 8000 — Tailscale only     │
                                         │                                 │
                                         │  • FastMCP + streamable-HTTP    │
                                         │  • Stable Diffusion (A1111)     │
                                         │  • 2 MCP tools exposed          │
                                         └─────────────────────────────────┘
```

### Component 1 — React Frontend (`project/frontend/`)

A single-page app (React 19 + Vite + Tailwind CSS). It communicates with the backend over a local dev proxy — all `/api/*` calls are forwarded to the FastAPI server.

Key UI panels:
- **NarratorBox** — scrollable history of LLM-generated narration and player actions
- **RoomImage** — displays the AI-generated room scene; polls the backend every 3 seconds until the image is ready
- **RoomMap** — sidebar graph showing visited rooms and locked/unlocked connections
- **Inventory** — items the player carries, each with a generated icon image
- **InputBar** — free-text input for player actions

### Component 2 — FastAPI Backend (`project/backend/`)

The core orchestration layer. Written in Python, it manages:
- Game session state (in-memory per process)
- Procedural generation of story and rooms (calling LLM agents)
- Per-turn action processing (intent → tool → judge → narrator pipeline)
- Background image generation tasks (calling the MCP server asynchronously)
- Serving cached images to the frontend on demand

Two endpoints drive the game:
- `POST /start` — initializes a session, generates the full story + room layout, kicks off image generation
- `POST /turn` — processes one player action through the full agent pipeline

### Component 3 — MCP Image Server (`local_mcp_image_gen/`)

A standalone Python server implementing the **Model Context Protocol (MCP)** over HTTP. It runs on a separate machine with a GPU and is reachable only via **Tailscale VPN** — no ports are exposed on either network.

It exposes two MCP tools:
- `escape_room_generate_room_image` — generates a 768×512 scene image for a room
- `escape_room_generate_item_image` — generates a 256×256 icon for an inventory item

The backend connects to it via an async MCP client, fires off generation tasks at game start, and caches the results. The frontend polls for them as they arrive.

---

## The LLM Agent Pipeline

Each player turn passes through a sequence of specialized LLM agents. Each agent has a narrow, well-defined job and receives only the context it needs.

```mermaid
flowchart TD
    A[POST /start] --> B[Story Designer]
    B --> C[Room Designer]
    C --> D[Background: Image Generation via MCP]

    E[POST /turn - player text] --> F[Intent Parser]
    F --> G{needs tool?}
    G -- yes --> I[Tool Selector]
    I --> J[Judge]
    G -- no --> J
    J --> K[Apply State Patch - flags / inventory]
    K --> L[Narrator]
    L --> M[Return GameOut to frontend]
```

| Agent | Called | Temperature | Role |
|---|---|---|---|
| **Story Designer** | Once at `/start` | 0.7 | Invents setting, theme, premise, goal, and per-room narrative intent for the entire run |
| **Room Designer** | Once per room | 0.7 | Takes the story context and room intent, outputs concrete items, zones, affordances, and puzzle specifications |
| **Intent Parser** | Every turn | 0.0 | Classifies the player's free-text input into a structured intent: `move`, `inspect`, `interact`, `use`, `answer`, or `unknown` |
| **Tool Selector** | When a puzzle requires a tool | 0.0 | Given the available tools and the player's message, picks the best tool and extracts its arguments |
| **Judge** | Every turn | 0.0 | Sees the hidden puzzle truth; evaluates the action as `correct`, `incorrect`, `partial`, or `invalid`; returns a state patch (flags, inventory changes) |
| **Narrator** | Every turn (after Judge) | 0.7 | Reads the judge's verdict and writes immersive, player-facing narration — never reveals puzzle secrets |

---

## Model Context Protocol (MCP)

[MCP](https://modelcontextprotocol.io) is an open standard (introduced by Anthropic) that defines a structured way for applications to expose **tools** that LLM agents can call. Think of it as a well-defined interface between an AI orchestrator and external services — analogous to how REST standardizes HTTP APIs.

In this project, MCP serves a different but related purpose: the backend uses it as the communication protocol to talk to the image generation server. Instead of a custom API, the MCP client does a tool-call handshake, discovers the available generation tools, and invokes them with typed parameters.

### Why Tailscale instead of a public server?

The GPU machine running Stable Diffusion is on a different network. We used **Tailscale** to create a private encrypted tunnel between the laptop and the GPU machine. The MCP server binds only to the Tailscale interface (`100.x.x.x`) — it is invisible from the public internet and from other machines on both local networks. No firewall rules, no port forwarding, no VPN configuration on the router.

```
Laptop (100.x.x.x) ──── Tailscale encrypted tunnel ──── GPU machine (100.x.x.x)
       │                                                          │
  MCP client                                                 MCP server :8000
(image_client.py)                                         (image_gen_server.py)
```

---

## Tech Stack

| Layer | Technology | Why |
|---|---|---|
| Frontend | React 19 + Vite 7 | Fast dev server, component model, modern JSX |
| Styling | Tailwind CSS 4 | Utility-first, no separate CSS files |
| Backend | Python + FastAPI | Async-native, great for I/O-heavy LLM orchestration |
| LLM API | OpenAI SDK (`gpt-4o-mini`) | Structured outputs, tool-calling support |
| Semantic search | `sentence-transformers` | Embedding-based tool candidate ranking |
| Web search tool | `duckduckgo-search` | No API key required for search puzzles |
| Image server | FastMCP + Uvicorn | MCP-compliant HTTP server |
| Image generation | Stable Diffusion (A1111 WebUI) | Local GPU-powered image synthesis |
| Networking | Tailscale VPN | Secure cross-network access without exposed ports |
| Protocol | MCP (streamable-HTTP) | Standardized tool interface between backend and image server |

---

## Key Learnings

**Multi-agent design:** A single LLM doing everything is brittle. Giving each agent a narrow role and the right temperature produces more reliable, debuggable output. The boundary between `Judge` (temp=0, deterministic) and `Narrator` (temp=0.7, creative) was one of the most important design decisions.

**Structured outputs matter:** Returning JSON from agents instead of free text makes downstream processing reliable. An intent parser that returns `{ "action": "move", "target": "north" }` is far easier to work with than one that returns a paragraph.

**MCP as a transport:** We originally thought of MCP as purely an LLM-agent tool-calling protocol. Using it as the interface between two Python services was an interesting application of the standard — and it meant we could drop the image server into any MCP-compatible orchestrator later.

**Local models are viable:** Swapping the OpenAI endpoint for a local Ollama model works for most agents. Smaller models struggle with structured JSON output and the Judge role, but the Narrator and story agents work well locally.

**Async image generation UX:** Generating images takes 10-30 seconds per room. Running it in the background and having the frontend poll for results means the player can start playing immediately while images load in — a much better experience than blocking on generation.

---

## Running the Project

Setup instructions for each component are in their own README files:

- **Game (backend + frontend):** [`project/README.md`](project/README.md)
- **MCP image server:** [`local_mcp_image_gen/README.md`](local_mcp_image_gen/README.md)

---

## Project Structure

```
Escape_intern/
│
├── README.md                        ← You are here
│
├── project/                         ← Main game application
│   ├── README.md                    ← Setup & run instructions
│   ├── backend/
│   │   ├── server.py                ← FastAPI app, endpoints, session management
│   │   ├── main.py                  ← CLI/test entry point
│   │   ├── requirements.txt
│   │   └── escape_room/
│   │       ├── config.py            ← Env vars (API keys, model, MCP URL)
│   │       ├── engine.py            ← Game mechanics, puzzle dispatch, state patching
│   │       ├── procgen.py           ← Procedural story + room generation
│   │       ├── llm_api.py           ← The 6 LLM agent call functions
│   │       ├── prompts.py           ← System prompts for each agent
│   │       ├── image_client.py      ← Async MCP client for image generation
│   │       ├── intent.py            ← Intent parsing helpers
│   │       └── util.py              ← State helpers, logging
│   └── frontend/
│       ├── src/
│       │   ├── App.jsx              ← Root: game state, /start and /turn calls
│       │   ├── api.js               ← Fetch wrappers for all backend endpoints
│       │   └── components/
│       │       ├── NarratorBox.jsx  ← Scrollable narrative history
│       │       ├── RoomImage.jsx    ← Polls for room image until ready
│       │       ├── RoomMap.jsx      ← Room graph sidebar
│       │       ├── Inventory.jsx    ← Items + item image polling
│       │       ├── InputBar.jsx     ← Player text input
│       │       ├── WinScreen.jsx    ← Victory screen
│       │       └── DebugPanel.jsx   ← Raw JSON response viewer
│       ├── vite.config.js           ← Dev proxy: /api → localhost:8080
│       └── package.json
│
└── local_mcp_image_gen/             ← Standalone MCP image generation server
    ├── README.md                    ← Setup & config instructions
    ├── image_gen_server.py          ← FastMCP server exposing 2 tools
    ├── mcp_client.py                ← Client for testing the server
    ├── requirements.txt
    └── providers/
        ├── a1111_webui.py           ← Stable Diffusion WebUI integration
        └── mock_provider.py         ← SVG placeholder generator (no GPU needed)

```
