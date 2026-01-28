from __future__ import annotations
from typing import Dict, Any, List, Optional, Tuple

from .content import GAME_VIEW, TRUTH
from .state import has_item, add_item, mark_discovered, mark_completed

class EngineError(Exception):
    pass

def available_targets(state: Dict[str, Any]) -> Dict[str, List[str]]:
    """Compute valid IDs the judge is allowed to reference this turn."""
    room = state["room"]

    clue_ids = [cid for cid, c in GAME_VIEW["clues"].items() if c["room"] == room]
    puzzle_ids = [pid for pid, p in GAME_VIEW["puzzles"].items() if p["room"] == room]
    exit_ids = [e["id"] for e in TRUTH["exits"] if e["from"] == room]
    objects = GAME_VIEW["rooms"][room]["objects"]

    return {
        "clues": clue_ids,
        "puzzles": puzzle_ids,
        "exits": exit_ids,
        "objects": objects,
    }

def _set_flags(state: Dict[str, Any], flags_patch: Dict[str, bool]) -> None:
    # Only allow known flags and only allow False->True for progress-like flags
    for k, v in flags_patch.items():
        if k not in state["flags"]:
            # you can choose to allow dynamic flags; for stability, reject
            raise EngineError(f"Unknown flag: {k}")
        if v is False and state["flags"][k] is True:
            raise EngineError(f"Refusing to revert flag {k}")
        state["flags"][k] = v

def _check_requires(state: Dict[str, Any], requires: Dict[str, Any]) -> bool:
    if not requires:
        return True

    # items requirement
    items = requires.get("items", [])
    for it in items:
        if not has_item(state, it):
            return False

    # flags requirement
    flags = requires.get("flags", {})
    for fk, fv in flags.items():
        if state["flags"].get(fk) != fv:
            return False

    # completed requirement
    completed = requires.get("completed", [])
    for pid in completed:
        if pid not in state["completed"]:
            return False

    return True

def apply_engine_result(state: Dict[str, Any], judge: Dict[str, Any]) -> Dict[str, Any]:
    """
    Apply judge intent deterministically.
    Returns: {"ok": bool, "gm_result_text": str}
    """
    intent = (judge.get("intent") or "").strip()
    target_type = judge.get("target_type")
    target_id = judge.get("target_id")
    item = judge.get("item")
    answer = judge.get("answer")

    # Default fallback text if judge forgets
    fallback = judge.get("gm_result_text") or "Nothing changes."

    # No state changes allowed except through this function
    if target_type == "clue":
        return _apply_clue(state, target_id, fallback)

    if target_type == "puzzle":
        return _apply_puzzle(state, target_id, item=item, answer=answer, fallback=fallback)

    if target_type == "exit":
        return _apply_exit(state, target_id, fallback)

    # object/other -> no-op
    return {"ok": False, "gm_result_text": fallback}

def _apply_clue(state: Dict[str, Any], clue_id: Optional[str], fallback: str) -> Dict[str, Any]:
    if not clue_id or clue_id not in TRUTH["clues"]:
        return {"ok": False, "gm_result_text": fallback}

    first_time = mark_discovered(state, clue_id)
    truth = TRUTH["clues"][clue_id]

    if first_time:
        if truth.get("sets_flags"):
            _set_flags(state, truth["sets_flags"])
        return {"ok": True, "gm_result_text": truth.get("gm_success", fallback)}

    return {"ok": False, "gm_result_text": truth.get("gm_repeat", "Nothing new.")}

def _apply_puzzle(
    state: Dict[str, Any],
    puzzle_id: Optional[str],
    item: Optional[str],
    answer: Optional[str],
    fallback: str
) -> Dict[str, Any]:
    if not puzzle_id or puzzle_id not in TRUTH["puzzles"]:
        return {"ok": False, "gm_result_text": fallback}

    # Idempotency: puzzles are "completed once"
    if puzzle_id in state["completed"]:
        truth = TRUTH["puzzles"][puzzle_id]
        return {"ok": False, "gm_result_text": truth.get("gm_repeat", "You already did that.")}

    truth = TRUTH["puzzles"][puzzle_id]
    ptype = truth["type"]

    # Check requirements first (generic)
    requires = truth.get("requires", {})
    if not _check_requires(state, requires):
        return {"ok": False, "gm_result_text": truth.get("gm_fail", fallback)}

    # Apply by type
    if ptype == "reveal_item_once":
        # complete + award item
        mark_completed(state, puzzle_id)
        awarded = truth.get("award_item")
        txt = truth.get("gm_success", fallback)

        if awarded:
            # unique enforcement + text correction
            added = add_item(state, awarded)
            if not added:
                txt = "You check again—nothing you didn’t already take."
        return {"ok": True, "gm_result_text": txt}

    if ptype == "requires_item":
        # requirement already checked above
        mark_completed(state, puzzle_id)
        return {"ok": True, "gm_result_text": truth.get("gm_success", fallback)}

    if ptype == "requires_flags_then_award_item":
        mark_completed(state, puzzle_id)
        awarded = truth.get("award_item")
        txt = truth.get("gm_success", fallback)
        if awarded:
            added = add_item(state, awarded)
            if not added:
                txt = "It seems you already took what was inside earlier."
        return {"ok": True, "gm_result_text": txt}

    if ptype == "use_item_on_object":
        # We already checked requires items; complete it
        mark_completed(state, puzzle_id)
        return {"ok": True, "gm_result_text": truth.get("gm_success", fallback)}

    if ptype == "pattern_match":
        # judge provides answer; we validate
        ans = (answer or "").strip().lower()
        valid = [a.lower() for a in truth.get("answers", [])]
        if ans in valid:
            mark_completed(state, puzzle_id)
            return {"ok": True, "gm_result_text": truth.get("gm_success", fallback)}
        return {"ok": False, "gm_result_text": truth.get("gm_fail", fallback)}

    if ptype == "requires_completed":
        # requirements checked above
        mark_completed(state, puzzle_id)
        # winning condition example
        if puzzle_id == "final_escape":
            state["won"] = True
        return {"ok": True, "gm_result_text": truth.get("gm_success", fallback)}

    return {"ok": False, "gm_result_text": fallback}

def _apply_exit(state: Dict[str, Any], exit_id: Optional[str], fallback: str) -> Dict[str, Any]:
    if not exit_id:
        return {"ok": False, "gm_result_text": fallback}

    room = state["room"]
    exit_def = None
    for e in TRUTH["exits"]:
        if e["id"] == exit_id and e["from"] == room:
            exit_def = e
            break

    if not exit_def:
        return {"ok": False, "gm_result_text": "You can't go that way."}

    # Requirements (completed)
    for pid in exit_def.get("requires_completed", []):
        if pid not in state["completed"]:
            return {"ok": False, "gm_result_text": exit_def.get("gm_fail", "You can't go yet.")}

    # Move happens only here
    state["room"] = exit_def["to"]
    return {"ok": True, "gm_result_text": exit_def.get("gm_success", "You move on.")}
