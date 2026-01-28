# Escape_intern
Interns making a escape room game


# To start server run
uvicorn server:app --host 127.0.0.1 --port 8000



# Game folder structure for the project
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
  logs/
    game_log.json
