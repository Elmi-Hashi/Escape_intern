from __future__ import annotations
from typing import Dict, Any, List

def default_state() -> Dict[str, Any]:
    return {
        "room": "cell",
        "inventory": [],   # list for JSON logging
        "discovered": [],  # clue ids (once)
        "completed": [],   # puzzle ids (once)
        "flags": {
            "hint_level": 0,
            "saw_symbol_pattern": False,
        },
        "turn": 0,
        "won": False,
    }

def has_item(state, item: str) -> bool:
    return item in state["inventory"]

def add_item(state, item: str) -> bool:
    """Return True if item actually added."""
    if item in state["inventory"]:
        return False
    state["inventory"].append(item)
    return True

def mark_discovered(state, clue_id: str) -> bool:
    if clue_id in state["discovered"]:
        return False
    state["discovered"].append(clue_id)
    return True

def mark_completed(state, puzzle_id: str) -> bool:
    if puzzle_id in state["completed"]:
        return False
    state["completed"].append(puzzle_id)
    return True
