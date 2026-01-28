def default_state():
    return {
        "room": "cell",
        "inventory": [],
        "discovered": [],  # clue ids discovered
        "completed": [],   # puzzle ids completed
        "flags": {"hint_level": 0},  # keep only meta flags here
        "turn": 0
    }
