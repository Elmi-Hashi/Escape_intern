PUZZLES_VIEW = {
  "door_lock": {
    "room": "cell",
    "description": "A heavy iron door with a simple lock.",
    "hint_small": "Maybe there's a key somewhere nearby.",
    "hint_strong": "You haven't thoroughly checked the loose brick.",
  },
  "loose_brick_cache": {
    "room": "cell",
    "description": "A brick that looks slightly out of place.",
    "hint_small": "Try pulling or prying it.",
    "hint_strong": "It's loose enough to remove with your fingers.",
  },
}

PUZZLES_TRUTH = {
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
    "complete_id": "door_lock",
    "gm_success": "The rusty key grinds in the lock… *click*.",
    "gm_fail": "The lock won't budge.",
  },
}
