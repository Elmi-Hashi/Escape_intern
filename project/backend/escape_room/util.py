import json, hashlib, random
from datetime import datetime, timezone
from .config import LOG_FILE

def to_jsonable(x):
    if isinstance(x, set):
        return sorted([to_jsonable(v) for v in x])
    if isinstance(x, tuple):
        return [to_jsonable(v) for v in x]
    if isinstance(x, dict):
        return {str(k): to_jsonable(v) for k, v in x.items()}
    if isinstance(x, list):
        return [to_jsonable(v) for v in x]
    return x

def safe_json_parse(text: str):
    try:
        return json.loads(text)
    except Exception:
        return {
            "verdict": "invalid",
            "gm_result_text": text.strip(),
            "state_update": {},
            "award_item": None,
            "reason_private": "Model returned invalid JSON",
            "needs_tool": False
        }

def deep_merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            deep_merge(dst[k], v)
        else:
            dst[k] = v
    return dst

def apply_patch(state, patch):
    if not patch:
        return state
    if "inventory" in patch and isinstance(patch["inventory"], list):
        state["inventory"] = patch["inventory"]
        patch = {k: v for k, v in patch.items() if k != "inventory"}
    deep_merge(state, patch)
    return state

def stable_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]

def log_turn(entry: dict):
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {"meta": {"created_at": datetime.now(timezone.utc).isoformat()}, "turns": []}

    data["turns"].append(entry)
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def build_narrator_state(state: dict) -> dict:
    """Return only the fields the narrator needs — strips puzzle specs, graph details, and item spoilers."""
    return {
        "turn": state.get("turn"),
        "run_setting": state.get("run_setting"),
        "run_title": state.get("run_title"),
        "run_premise": state.get("run_premise"),
        "run_goal": state.get("run_goal"),
        "current_room": state.get("room"),
        "inventory": state.get("inventory", []),
        # Only expose flags that are already TRUE (earned by player actions)
        "unlocked_flags": [k for k, v in state.get("flags", {}).items() if v],
        "visited_rooms": list(state.get("visited_rooms", [])),
    }


def default_state(seed: int | None = None):
    if seed is None:
        seed = random.randint(1, 10_000_000)
    return {
        "seed": seed,
        # engine expects the current room at state["room"]
        "room": "room_0",
        # optional alias (doesn't hurt; useful for UI)
        "current_room": "room_0",
        "inventory": [],
        # engine-owned flag: escaped
        "flags": {"escaped": False},
        "turn": 0,
        "room_cache": {},     # room_id -> RoomSpec
        "graph": {},          # room_id -> list[edge]
        "items_catalog": [],  # items used in this run
        "exit_room": "outside",
        "story": None,        # story blueprint JSON
        "room_plan": {},      # room_id -> {subarea_name,purpose,progression,constraint,signature_mechanic}
        "run_title": None,
        "run_setting": None,
        "run_premise": None,
        "run_goal": None,
        "visited_rooms": set(),
        "branch_parents": [],   # main rooms that have optional side branches
        "branch_locks": {},     # next_room_id -> required branch item
    }