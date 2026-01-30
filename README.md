# Escape_intern
Interns making a escape room game


# To start server run
uvicorn server:app --host 127.0.0.1 --port 8000


# Game folder structure for the project (TODO: Simplyfie structure)
escape-room/
  src/
    main.py
    game/
      __init__.py
      content.py     # ALL content combined here (view + truth + exits + items)
      state.py       # default_state + helpers
      prompts.py     # judge + narrator prompts (event schema)
      llm.py         # call_judge + call_narrator
      engine.py      # authoritative rules + apply_event + available targets
    game_log.json


# Escape Room (FastAPI + HTML) — Local Setup (WSL/Ubuntu/Linux/macOS)

This project runs a local FastAPI server that serves an HTML UI and exposes a JSON API. All Python dependencies are installed inside a virtual environment (`.venv`) to avoid touching global/system Python packages.

Prerequisites (install once on your system):
- `python3` + `python3-venv`
- `make`
- (optional) `git`

On Ubuntu/WSL:
```bash
sudo apt update
sudo apt install -y python3 python3-venv make
``` 

# Clone / enter the project folder:
cd ~/ms_intern/Escape_intern


# Install and run (everything inside the virtual environment):
# Open the app in your browser:
make venv
source .venv/bin/activate

make install
make run

# Leaving the virtual environment:
deactivate

# Resetting everything (removes the venv and caches):
make clean
