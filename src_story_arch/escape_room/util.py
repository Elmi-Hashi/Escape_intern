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

def default_state(seed: int | None = None):
    if seed is None:
        seed = random.randint(1, 10_000_000)
    return {
        "seed": seed,
        "room": "room_0",
        "inventory": [],
        "flags": {"escaped": False},  # engine-owned
        "turn": 0,
        "room_cache": {},     # room_id -> RoomSpec
        "graph": {},          # room_id -> list[edge]
        "items_catalog": [],  # items used in this run
        "exit_room": "outside",
        "theme_id": None,     # set by story init
        "story": None,        # story blueprint JSON
        "room_plan": {},      # room_id -> {subarea_name,purpose,progression}
        "run_title": None,
        "run_premise": None,
        "run_goal": None,
    }