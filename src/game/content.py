
# SAFE view (narrator sees this)
GAME_VIEW = {
    "rooms": {
        "cell": {
            "description": "A small stone cell. A bed, a desk, a locked door, and a loose brick.",
            "objects": ["bed", "desk", "door", "loose brick", "note"],
        },
        "hallway": {
            "description": "A narrow torchlit hallway. A locked cabinet, a cracked painting, and a metal grate in the floor.",
            "objects": ["cabinet", "painting", "grate", "torch sconce"],
        },
    },

    "clues": {
        "painting_symbols": {
            "room": "hallway",
            "object": "painting",
            "description": "A cracked painting whose frame looks recently handled.",
            "hint_small": "The frame might hide something.",
            "hint_strong": "Try inspecting the top edge of the frame.",
        },
    },

    "puzzles": {
        "loose_brick_cache": {
            "room": "cell",
            "description": "A brick that looks slightly out of place.",
            "hint_small": "Try pulling or prying it.",
            "hint_strong": "It's loose enough to remove with your fingers.",
        },
        "door_lock": {
            "room": "cell",
            "description": "A heavy iron door with a simple lock.",
            "hint_small": "Maybe there's a key somewhere nearby.",
            "hint_strong": "You haven't thoroughly checked the loose brick.",
        },
        "cabinet_lock": {
            "room": "hallway",
            "description": "A small cabinet with a latch and a faint symbol carved into it.",
            "hint_small": "A clue nearby might match that symbol.",
            "hint_strong": "The painting frame has the same symbol pattern.",
        },
        "grate_requires_tool": {
            "room": "hallway",
            "description": "A metal grate bolted down tight.",
            "hint_small": "You'll need leverage.",
            "hint_strong": "Something like a crowbar could help.",
        },
        "phrase_riddle": {
            "room": "hallway",
            "description": "Faded writing: 'Speak the one thing that grows when shared.'",
            "hint_small": "Think of ideas, not objects.",
            "hint_strong": "A common answer is 'knowledge'.",
        },
        "final_escape": {
            "room": "hallway",
            "description": "The opening beyond the grate looks like it might lead out.",
            "hint_small": "If the grate is open, you might be able to climb down.",
            "hint_strong": "Open the grate first.",
        },
    },

    # safe list of items
    "items": ["rusty_key", "small_cabinet_key", "crowbar", "note_piece", "chalk"],
}

# SECRET truth (judge sees this). Engine applies effects, not the judge.
TRUTH = {
    "items": {
        "rusty_key": {"unique": True},
        "small_cabinet_key": {"unique": True},
        "crowbar": {"unique": True},
        "note_piece": {"unique": True},
        "chalk": {"unique": False},
    },

    "clues": {
        "painting_symbols": {
            "sets_flags": {"saw_symbol_pattern": True},
            "gm_success": "You find a pattern of symbols carved along the frame.",
            "gm_repeat": "You re-check the frame, but notice nothing new.",
        },
    },

    "puzzles": {
        "loose_brick_cache": {
            "type": "reveal_item_once",
            "award_item": "rusty_key",
            "requires": {},
            "gm_success": "Behind the brick you find a rusty key.",
            "gm_repeat": "You check the cavity again—it's empty now.",
        },

        "door_lock": {
            "type": "requires_item",
            "requires": {"items": ["rusty_key"]},
            "gm_success": "The rusty key grinds in the lock… *click*.",
            "gm_fail": "The lock won't budge.",
        },

        "cabinet_lock": {
            "type": "requires_flags_then_award_item",
            "requires": {"flags": {"saw_symbol_pattern": True}},
            "award_item": "small_cabinet_key",
            "gm_success": "You match the symbols and the cabinet latch gives way.",
            "gm_fail": "The cabinet symbols don't make sense yet.",
        },

        "grate_requires_tool": {
            "type": "use_item_on_object",
            "requires": {"items": ["crowbar"]},
            "gm_success": "With a screech of metal, the grate pops loose.",
            "gm_fail": "You can't shift it by hand.",
        },

        "phrase_riddle": {
            "type": "pattern_match",
            "answers": ["knowledge", "an idea", "ideas", "wisdom"],
            "gm_success": "The air feels lighter—like something acknowledged your words.",
            "gm_fail": "Nothing changes.",
        },

        "final_escape": {
            "type": "requires_completed",
            "requires": {"completed": ["grate_requires_tool"]},
            "gm_success": "Cold air rushes up from below. You climb down into freedom.",
            "gm_fail": "That way isn’t open yet.",
        },
    },

    # movement rules (room changes ONLY here)
    "exits": [
        {
            "id": "cell_to_hallway",
            "from": "cell",
            "to": "hallway",
            "requires_completed": ["door_lock"],
            "gm_success": "You slip into the hallway beyond the cell door.",
            "gm_fail": "The door still holds fast.",
        }
    ],
}
