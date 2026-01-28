CLUES_VIEW = {
  "painting_symbols": {
    "room": "hallway",
    "object": "painting",
    "description": "A cracked painting whose frame looks recently handled.",
    "hint_small": "The frame might hide something.",
    "hint_strong": "Try inspecting the top edge of the frame.",
  },
}

# Truth: what discovery happens (engine enforces once)
CLUES_TRUTH = {
  "painting_symbols": {
    "sets": {"saw_symbol_pattern": True},
    "gm_success": "You find a pattern of symbols carved along the frame.",
    "gm_repeat": "You re-check the frame, but notice nothing new.",
  },
}
