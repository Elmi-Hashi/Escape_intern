"""
PROCEDURAL, GRAPH-BASED ESCAPE ROOM — OPTION A (ONE THEME PER RUN)
FIXES:
- Removed narrator "options"
- Fixed movement false positives (e.g., "check out the cabinet" no longer triggers move)
- Added engine-side "ambient inspect" for look/examine/inspect/read so harmless actions don't get blocked by judge

Env (optional):
  export LLM_BASE_URL="http://localhost:1234/v1"
  export LLM_API_KEY="local"
  export LLM_MODEL="deepseek-r1-distill-qwen-14b"
"""

from openai import OpenAI
import os, json, math, re, random, hashlib
from datetime import datetime, timezone
from sentence_transformers import SentenceTransformer
from duckduckgo_search import DDGS


# ============================
# 0) LLM client config
# ============================
BASE_URL = os.getenv("LLM_BASE_URL")  # e.g. http://localhost:1234/v1
API_KEY = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", "local"))
MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

client = OpenAI(api_key=API_KEY, base_url=BASE_URL) if BASE_URL else OpenAI(api_key=API_KEY)
LOG_FILE = "game_log.json"


# ============================
# 1) JSON safety
# ============================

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

def safe_json_parse(text):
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


# ============================
# 2) Prompts
# ============================

JUDGE_PROMPT = """
You are the Escape Room JUDGE. You can see the ground truth PUZZLE_TRUTH.

Hard rules:
- You will be given only the CURRENT room view and only puzzles available in that room.
- The player may ONLY interact with objects that exist in the CURRENT room's object list.
- Inventory items may be used anywhere, but ONLY on objects in the CURRENT room.
- If the action targets an object not present in the CURRENT room, verdict MUST be "invalid" and no state changes.
- PLAYER_ACTION is a natural language string.
- TOOL_CONTEXT may be null or an object containing: tool_station_object, tool_used, tool_args, tool_output.
- If a puzzle has "type": "tool_required" and the player is attempting to solve it, you MUST set "needs_tool": true
  unless TOOL_CONTEXT.tool_output is already provided.
- When TOOL_CONTEXT.tool_output is provided, compare it against the puzzle’s expected value and apply on_success_patch.

CRITICAL ENGINE RULES:
- You MUST NOT move the player between rooms. Do NOT output state_update.room.
- You MUST NOT set flags.escaped (engine-owned).
- You MUST NOT create new items or flags not in GAME_VIEW.items / CURRENT_STATE.flags keys.

Output format (MUST be valid JSON):
{
  "verdict": "correct|incorrect|partial|invalid",
  "gm_result_text": "in-world result (NEVER reveal secret answers/codes)",
  "state_update": { ...partial state patch... },
  "award_item": "item_name_or_null",
  "reason_private": "short internal note (may include secrets; will NOT be shown to player)",
  "needs_tool": true|false
}
"""

NARRATOR_PROMPT = """
You are the Puzzle Master narrator for an Escape Room game.

Hard rules:
- Stay in the game world. No out-of-world explanations.
- Do NOT reveal solutions/codes/passwords unless the player has earned it.
- Never invent new items or rooms not listed in GAME_VIEW.
- Always be consistent with CURRENT_STATE and JUDGE_RESULT and ENGINE_EVENT.

Output format (MUST be valid JSON):
{
  "narration": "what happens (flavor + context)",
  "state_update": {}
}
"""

TOOL_SELECTOR_PROMPT = """
You are selecting a real external/computational tool to run for an escape room.

Rules:
- You may ONLY pick from the provided CANDIDATES.
- Pick the one that best matches USER_TEXT.
- If none apply, output {"choice_id":"none","args":{},"needs_clarification":false}.
- If the tool needs args, extract them from USER_TEXT if possible.
  - For caesar_decrypt: ciphertext (string) and shift (int) if mentioned.
  - For web_search: query (string). If user doesn't give one, use USER_TEXT.

Output valid JSON only:
{
  "choice_id": "candidate_id_or_none",
  "args": { ... },
  "needs_clarification": true|false
}
"""


# ============================
# 3) State + misc helpers
# ============================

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

def log_turn(entry):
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

        # OPTION A
        "theme_id": None,     # set once in main()
    }


# ============================
# 4) Procedural generation (Option A)
# ============================

THEMES = [
    ("dungeon", "torchlit stone", ["door", "loose brick", "desk", "bed"]),
    ("laboratory", "cold fluorescent light", ["door", "metal cabinet", "workbench", "vent"]),
    ("manor", "dusty candlelight", ["door", "painting", "desk", "wardrobe"]),
    ("spaceship", "dim emergency lights", ["door", "console", "locker", "floor grate"]),
]

EXTRA_PROPS = {
    "dungeon": ["rusty chain", "skull", "torch sconce", "iron ring", "straw pile", "moldy bucket"],
    "laboratory": ["broken vial", "warning sign", "rubber gloves", "clipboard", "test tube rack", "stained apron"],
    "manor": ["grand mirror", "candelabra", "music box", "curtain", "locked drawer", "silver tray"],
    "spaceship": ["status panel", "cable bundle", "oxygen canister", "sealed hatch", "toolkit", "burnt circuit board"],
}

SUBAREAS = {
    "dungeon": ["guard cell", "torture alcove", "storage vault", "chapel ruin", "drain tunnel"],
    "laboratory": ["analysis bay", "cold room", "specimen ward", "decontamination nook", "server closet"],
    "manor": ["library wing", "drawing room", "servants’ corridor", "attic landing", "music salon"],
    "spaceship": ["engine bay", "med bay", "crew quarters", "cargo junction", "navigation pit"],
}

# Some base objects can be swapped out per room for variation (theme-consistent)
BASE_SWAPS = {
    "spaceship": [("locker", "storage crate"), ("console", "status terminal"), ("floor grate", "maintenance hatch")],
    "laboratory": [("workbench", "steel table"), ("metal cabinet", "specimen locker"), ("vent", "air scrubber")],
    "manor": [("wardrobe", "sideboard"), ("painting", "portrait"), ("desk", "writing desk")],
    "dungeon": [("bed", "straw cot"), ("loose brick", "cracked stone"), ("desk", "rough table")],
}

RIDDLE_QA = [
    ("Speak the one thing that grows when shared.", ["knowledge", "wisdom", "an idea", "ideas"]),
    ("The more you take, the more you leave behind.", ["footsteps", "foot prints", "footprints"]),
    ("What has keys but can't open locks?", ["piano", "a piano", "keyboard"]),
]

CIPHERS = [
    ("KHOOR", 3, "HELLO"),
    ("ZHOFRPH", 3, "WELCOME"),
    ("FUBSWR", 3, "CRYPTO"),
]

def ensure_run_graph(state, length: int = 4):
    if state["graph"]:
        return
    edges = {}
    for i in range(length):
        rid = f"room_{i}"
        nxt = f"room_{i+1}" if i < length - 1 else state["exit_room"]
        edges[rid] = [{
            "to": nxt,
            "via": "door",
            "requires_flags": {f"unlocked_{rid}": True},
        }]
    edges[state["exit_room"]] = []
    state["graph"] = edges

def set_run_theme_once(state):
    if state["theme_id"] is not None:
        return
    rng = random.Random(stable_hash(str(state["seed"])))
    state["theme_id"] = rng.randrange(len(THEMES))


def generate_room_spec(state, room_id: str) -> dict:
    rng = random.Random(stable_hash(f"{state['seed']}::{room_id}"))
    theme, lighting, base_objs = THEMES[state["theme_id"]]

    # 1) Pick a theme-consistent subarea (gives each room a role)
    area = rng.choice(SUBAREAS.get(theme, ["chamber"]))

    # 2) Start from base objs, then do 1–2 swaps for variety
    objects = list(base_objs)
    swaps = list(BASE_SWAPS.get(theme, []))
    rng.shuffle(swaps)
    for (a, b) in swaps[: rng.randint(1, 2)]:
        objects = [b if o == a else o for o in objects]

    # Ensure "door" exists for movement
    if "door" not in objects:
        objects.append("door")

    # 3) Add more extras than before (2–4 instead of 1–2)
    extras = list(EXTRA_PROPS.get(theme, []))
    rng.shuffle(extras)
    objects += extras[: rng.randint(2, 4)]

    # 4) Add a per-room signature prop (unique-ish, always present)
    signature = rng.choice(extras) if extras else f"{theme} marker"
    signature_obj = signature
    if signature_obj not in objects:
        objects.append(signature_obj)

    # Note always present
    if "note" not in objects:
        objects.append("note")

    # Deduplicate while preserving order
    seen = set()
    objects = [o for o in objects if not (o in seen or seen.add(o))]

    # Items: room key and crowbar one-time placement
    key_item = f"key_{room_id}"
    if key_item not in state["items_catalog"]:
        state["items_catalog"].append(key_item)

    tool_item = "crowbar"
    if tool_item not in state["items_catalog"]:
        state["items_catalog"].append(tool_item)

    crowbar_index = int(stable_hash(str(state["seed"]))[:2], 16) % 6
    crowbar_room = f"room_{crowbar_index}"
    has_crowbar_here = (room_id == crowbar_room)

    cipher_text, cipher_shift, cipher_plain = rng.choice(CIPHERS)
    riddle_q, riddle_answers = rng.choice(RIDDLE_QA)

    puzzles_truth = {}
    puzzles_view = {}

    # Cache puzzle: hide key in a non-door object (prefer signature sometimes)
    non_door_objs = [o for o in objects if "door" not in o.lower()]
    # bias towards signature object for uniqueness
    searchable = signature_obj if rng.random() < 0.5 else rng.choice(non_door_objs)
    pid_cache = f"{room_id}__cache"
    puzzles_view[pid_cache] = {
        "description": f"Something about the {searchable} seems worth checking closely.",
        "hint_small": f"Try inspecting the {searchable}.",
        "hint_strong": f"Search the {searchable} thoroughly; it might hide something.",
    }
    puzzles_truth[pid_cache] = {
        "type": "reveal_item_once",
        "reveal_item": key_item,
        "once_flag": f"found_{key_item}",
        "on_success_patch": {"flags": {f"found_{key_item}": True}},
        "success_text": f"You find a small key tucked inside the {searchable}.",
        "fail_text": "You find nothing else."
    }

    if has_crowbar_here:
        pid_tool = f"{room_id}__tool_cache"
        stash_obj = rng.choice(non_door_objs)
        puzzles_view[pid_tool] = {
            "description": f"A spot near the {stash_obj} looks disturbed—like something was stashed there.",
            "hint_small": "Try searching for a tool.",
            "hint_strong": "Look for something you could use as leverage.",
        }
        puzzles_truth[pid_tool] = {
            "type": "reveal_item_once",
            "reveal_item": tool_item,
            "once_flag": f"found_{tool_item}",
            "on_success_patch": {"flags": {f"found_{tool_item}": True}},
            "success_text": "You pull out a sturdy crowbar.",
            "fail_text": "Nothing else seems hidden there."
        }

    pid_lock = f"{room_id}__door_lock"
    puzzles_view[pid_lock] = {
        "description": "The door has a stubborn lock.",
        "hint_small": "A key might help.",
        "hint_strong": "Find the key hidden somewhere in this room.",
    }
    puzzles_truth[pid_lock] = {
        "type": "requires_item",
        "requires_items": [key_item],
        "on_success_patch": {"flags": {f"unlocked_{room_id}": True}},
        "success_text": "The key turns—*click*.",
        "fail_text": "The lock won’t budge."
    }

    pid_riddle = f"{room_id}__riddle"
    puzzles_view[pid_riddle] = {
        "description": f"Faded writing: '{riddle_q}'",
        "hint_small": "Answer the riddle aloud.",
        "hint_strong": "Try a common answer; keep it short.",
    }
    puzzles_truth[pid_riddle] = {
        "type": "pattern_match",
        "answers": riddle_answers,
        "on_success_patch": {"flags": {f"riddle_{room_id}_solved": True}},
        "success_text": "The air shifts, as if the room acknowledges your words.",
        "fail_text": "Nothing changes."
    }

    # Tool-required cipher puzzle if station exists
    station_obj = None
    for candidate in ["desk", "writing desk", "console", "status terminal", "workbench", "steel table"]:
        if candidate in objects:
            station_obj = candidate
            break

    object_to_tools = {}
    if station_obj:
        pid_cipher = f"{room_id}__cipher"
        puzzles_view[pid_cipher] = {
            "description": f"Scratched near the {station_obj}: '{cipher_text}'. It looks encoded.",
            "hint_small": "It might be a simple shift.",
            "hint_strong": "Try a Caesar shift.",
        }
        puzzles_truth[pid_cipher] = {
            "type": "tool_required",
            "tool": "caesar_decrypt",
            "station_object": station_obj,
            "expects_plaintext": cipher_plain,
            "ciphertext": cipher_text,
            "shift": cipher_shift,
            "on_success_patch": {"flags": {f"decoded_{room_id}": True}},
            "success_text": "The message resolves into something meaningful.",
            "fail_text": "It still looks like nonsense."
        }
        object_to_tools[station_obj] = ["caesar_decrypt"]

    allowed_flags = set()
    allowed_items_awarded = set()
    for p in puzzles_truth.values():
        flags = ((p.get("on_success_patch") or {}).get("flags") or {})
        allowed_flags |= set(flags.keys())
        if p.get("type") == "reveal_item_once":
            allowed_items_awarded.add(p.get("reveal_item"))
        if p.get("award_item"):
            allowed_items_awarded.add(p.get("award_item"))
    allowed_flags.discard("escaped")

    # per room description
    desc = f"A {theme} {area} under {lighting}. You notice: {', '.join(objects)}."

    game_view = {
        "rooms": {
            room_id: {"description": desc, "objects": objects},
            state["exit_room"]: {"description": "Cold air and open sky. You're out.", "objects": []},
        },
        "puzzles": puzzles_view,
        "items": list(state["items_catalog"]),
    }

    
    return {
        "room_id": room_id,
        "game_view": game_view,
        "puzzles_truth": puzzles_truth,
        "object_to_tools": object_to_tools,
        "allowed": {
            "flags_can_set": sorted(list(allowed_flags)),
            "items_can_award": sorted([x for x in allowed_items_awarded if x]),
        },
        "meta": {
            "area": area,
            "signature_object": signature_obj,
        }
    }


def get_room_spec(state, room_id: str) -> dict:
    cache = state["room_cache"]
    if room_id not in cache:
        cache[room_id] = generate_room_spec(state, room_id)
        for fk in cache[room_id]["allowed"]["flags_can_set"]:
            if fk not in state["flags"]:
                state["flags"][fk] = False
    return cache[room_id]


# ============================
# 5) Room-scoped payload builder
# ============================

def build_room_scoped_payload(state):
    spec = get_room_spec(state, state["room"])
    room_id = state["room"]

    room_view = spec["game_view"]["rooms"][room_id]
    puzzles_view = spec["game_view"]["puzzles"]
    puzzles_truth = spec["puzzles_truth"]

    scoped_game_view = {
        "current_room": room_id,
        "room": room_view,
        "puzzles": puzzles_view,
        "items": spec["game_view"]["items"],
        "exits": state["graph"].get(room_id, []),
    }
    return spec, scoped_game_view, puzzles_truth


# ============================
# 6) Patch validation
# ============================

def validate_patch(state, spec, patch: dict):
    if not patch:
        return

    if "room" in patch:
        raise ValueError("Disallowed: judge may not change rooms.")

    inv = patch.get("inventory")
    if inv is not None:
        for it in inv:
            if it not in state["items_catalog"]:
                raise ValueError(f"Invalid inventory item: {it}")

    flags = patch.get("flags") or {}
    if "escaped" in flags:
        raise ValueError("Disallowed: judge may not set escaped (engine-owned).")

    allowed_flags = set(spec["allowed"]["flags_can_set"])
    for fk in flags.keys():
        if fk not in state["flags"]:
            raise ValueError(f"Invalid flag (not in state schema): {fk}")
        if fk not in allowed_flags:
            raise ValueError(f"Disallowed flag update in this room: {fk}")

def award_item_to_state(state, spec, item):
    if not item:
        return {}
    if item not in state["items_catalog"]:
        raise ValueError(f"Invalid awarded item: {item}")
    if item not in set(spec["allowed"]["items_can_award"]):
        raise ValueError(f"Item not awardable in this room: {item}")
    if item in state["inventory"]:
        return {}
    return {"inventory": state["inventory"] + [item]}


# ============================
# 7) Engine-owned movement (FIXED)
# ============================

MOVE_TRIGGER_WORDS = {
    "door", "exit", "leave", "outside", "out of here", "get out", "go through", "through the door"
}


def engine_try_unlock_door(state, room_id: str, user_text: str):
    t = _wordish(user_text)
    if "door" not in t:
        return None

    # player intent (broad, doesn’t restrict language much)
    if not any(w in t for w in ["unlock", "open", "use", "key", "turn"]):
        return None

    needed = f"key_{room_id}"
    if needed in state["inventory"]:
        state["flags"][f"unlocked_{room_id}"] = True
        return True, "The key turns—*click*. The door is now unlocked."
    return False, "You tug at the door, but you don’t have the right key yet."

def _wordish(text: str) -> str:
    return re.sub(r"[^a-z0-9\s_-]+", " ", text.lower()).strip()

def wants_room_exit(text: str) -> bool:
    t = _wordish(text)
    # Only treat as room-to-room movement if door/exit is referenced
    if "door" in t:
        return True
    if "exit" in t or "leave" in t:
        return True
    # phrases (since _wordish strips punctuation)
    if "out of here" in t or "get out" in t or "go through" in t:
        return True
    return False

def try_move(state, user_text: str):
    room = state["room"]
    edges = state["graph"].get(room, [])
    if not edges:
        return None, None

    # NEW: only move if the player is clearly trying to exit the room
    if not wants_room_exit(user_text):
        return None, None

    # choose the first exit for now (you can extend to multiple exits later)
    edge = edges[0]

    req = edge.get("requires_flags") or {}
    for k, v in req.items():
        if state["flags"].get(k) != v:
            return False, "You try the door, but it’s still blocked."

    state["room"] = edge["to"]
    if state["room"] == state["exit_room"]:
        state["flags"]["escaped"] = True
        return True, "You push through the door and feel open air—freedom."
    return True, "You pass through the door into the next room."

# ============================
# 7b) Engine ambient inspection (NEW)
# ============================

INSPECT_VERBS = {"look", "examine", "inspect", "read", "observe", "view", "study"}

def detect_inspect_object(spec, user_text: str) -> str | None:
    """
    If the player is doing a harmless inspection (look/examine/inspect/read),
    return the mentioned object if it exists in the room. Otherwise None.

    IMPORTANT: we avoid "search/check" here so we don't bypass puzzle awarding.
    """
    t = _wordish(user_text)
    words = set(t.split())
    if not (words & INSPECT_VERBS):
        return None

    room_id = spec["room_id"]
    objs = spec["game_view"]["rooms"][room_id]["objects"]
    # longest-match first (handles "metal cabinet" vs "cabinet")
    objs_sorted = sorted(objs, key=lambda s: len(s), reverse=True)
    for o in objs_sorted:
        if _wordish(o) in t:
            return o
    return None


# ============================
# 8) Tool routing (embeddings)
# ============================

_st_model = SentenceTransformer("all-MiniLM-L6-v2")
_CAND_EMB_CACHE = {}

def embed_text(text: str) -> list[float]:
    return _st_model.encode(text).tolist()

def cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x*y for x, y in zip(a, b))
    na = math.sqrt(sum(x*x for x in a))
    nb = math.sqrt(sum(y*y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)

def retrieve_top_k_tool_candidates(user_text: str, candidates: list[dict], k=5):
    q_emb = embed_text(user_text)
    scored = []
    for c in candidates:
        cid = c["id"]
        if cid not in _CAND_EMB_CACHE:
            _CAND_EMB_CACHE[cid] = embed_text(c["text"])
        sim = cosine_sim(q_emb, _CAND_EMB_CACHE[cid])
        scored.append((sim, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:k]

def tool_stations_in_current_room(spec):
    room_objects = spec["game_view"]["rooms"][spec["room_id"]]["objects"]
    stations = {}
    for obj in room_objects:
        tools = spec["object_to_tools"].get(obj, [])
        if tools:
            stations[obj] = tools
    return stations

def build_tool_candidates_from_stations(stations: dict):
    candidates = []
    for obj, tools in stations.items():
        for tool in tools:
            candidates.append({
                "id": f"{obj}::{tool}",
                "object": obj,
                "tool": tool,
                "text": f"use {tool} via {obj}; interact with {obj} to {tool}"
            })
    return candidates

def station_allows_tool(spec, obj: str, tool: str) -> bool:
    return tool in spec["object_to_tools"].get(obj, [])


# ============================
# 9) Tools
# ============================

def caesar_decrypt(ciphertext: str, shift: int) -> str:
    out = []
    for ch in ciphertext:
        if "a" <= ch <= "z":
            out.append(chr((ord(ch) - ord("a") - shift) % 26 + ord("a")))
        elif "A" <= ch <= "Z":
            out.append(chr((ord(ch) - ord("A") - shift) % 26 + ord("A")))
        else:
            out.append(ch)
    return "".join(out)

def run_tool(tool_name: str, args: dict):
    if tool_name == "caesar_decrypt":
        ciphertext = args.get("ciphertext", "") or ""
        shift_raw = args.get("shift", 0)
        try:
            shift = int(shift_raw)
        except Exception:
            shift = 0
        return {"plaintext": caesar_decrypt(ciphertext, shift)}

    if tool_name == "web_search":
        query = (args.get("query") or "").strip()
        if not query:
            return {"error": "Missing query"}
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=5):
                results.append({
                    "title": r.get("title"),
                    "url": r.get("href"),
                    "snippet": r.get("body"),
                })
        return {"query": query, "results": results}

    return {"error": f"Unknown tool: {tool_name}"}

def apply_autofill_for_known_tool_puzzles(spec, obj: str, tool: str, tool_args: dict) -> dict:
    if tool == "caesar_decrypt":
        for p in spec["puzzles_truth"].values():
            if p.get("type") == "tool_required" and p.get("tool") == "caesar_decrypt" and p.get("station_object") == obj:
                tool_args.setdefault("ciphertext", p.get("ciphertext", "KHOOR"))
                tool_args.setdefault("shift", p.get("shift", 3))
                break
    return tool_args


# ============================
# 10) LLM calls
# ============================

def call_judge(state, scoped_view, scoped_truth, user_input, tool_ctx=None):
    payload = {
        "GAME_VIEW": scoped_view,
        "PUZZLE_TRUTH": scoped_truth,
        "CURRENT_STATE": state,
        "PLAYER_ACTION": user_input,
        "TOOL_CONTEXT": tool_ctx
    }
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": JUDGE_PROMPT},
            {"role": "user", "content": json.dumps(to_jsonable(payload))}
        ],
        temperature=0.0,
        max_tokens=700
    )
    return safe_json_parse(resp.choices[0].message.content)

def call_narrator(state, scoped_view, user_input, judge_result, engine_event_text=""):
    payload = {
        "GAME_VIEW": scoped_view,
        "CURRENT_STATE": state,
        "PLAYER_ACTION": user_input,
        "JUDGE_RESULT": {
            "verdict": judge_result.get("verdict"),
            "gm_result_text": judge_result.get("gm_result_text")
        },
        "ENGINE_EVENT": engine_event_text
    }
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": NARRATOR_PROMPT},
            {"role": "user", "content": json.dumps(to_jsonable(payload))}
        ],
        temperature=0.7,
        max_tokens=900
    )
    return safe_json_parse(resp.choices[0].message.content)

def call_tool_selector(user_text: str, top_candidates):
    payload = {
        "USER_TEXT": user_text,
        "CANDIDATES": [
            {"id": c["id"], "object": c["object"], "tool": c["tool"], "description": c["text"]}
            for _, c in top_candidates
        ]
    }
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": TOOL_SELECTOR_PROMPT},
            {"role": "user", "content": json.dumps(to_jsonable(payload))}
        ],
        temperature=0.0,
        max_tokens=250
    )
    return safe_json_parse(resp.choices[0].message.content)


# ============================
# 11) Main loop
# ============================

def main():
    state = default_state()
    set_run_theme_once(state)
    ensure_run_graph(state, length=4)

    # ensure first room exists + flags schema is expanded
    get_room_spec(state, state["room"])

    theme_name, _, _ = THEMES[state["theme_id"]]

    print("=== PROCEDURAL ESCAPE ROOM (One Theme Per Run) ===")
    print(f"(Run theme: {theme_name})")
    print("Type 'quit' to exit.\n")

    # show initial room
    spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
    print(scoped_view["room"]["description"])

    while True:
        user_text = input("\nYou: ").strip()
        if user_text.lower() in {"quit", "exit"}:
            break

        state["turn"] += 1

        # refresh room scope each turn
        spec, scoped_view, scoped_truth = build_room_scoped_payload(state)

        # ------------------------------------------------------------
        # 0) ENGINE: door unlocking (guarantees critical-path solvable)
        # ------------------------------------------------------------
        room_id = state["room"]
        unlock_res = engine_try_unlock_door(state, room_id, user_text)

        if unlock_res is not None:
            ok, msg = unlock_res

            judge = {
                "verdict": "correct" if ok else "incorrect",
                "gm_result_text": msg,
                "state_update": {},
                "award_item": None,
                "reason_private": "Engine door unlock handler.",
                "needs_tool": False,
            }

            # update views after potential unlock
            spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
            narr = call_narrator(state, scoped_view, user_text, judge, engine_event_text=msg)

            print(f"\n[DEBUG] Room: {state['room']}  Turn: {state['turn']}")
            if narr.get("narration"):
                print("\nGame:", narr["narration"])
            if judge.get("gm_result_text"):
                print("\nResult:", judge["gm_result_text"])

            log_turn({
                "turn": state["turn"],
                "player_input": user_text,
                "room": state["room"],
                "theme": theme_name,
                "judge": {
                    "verdict": judge.get("verdict"),
                    "gm_result_text": judge.get("gm_result_text"),
                    "state_update": judge.get("state_update"),
                    "award_item": judge.get("award_item"),
                    "needs_tool": judge.get("needs_tool"),
                },
                "narrator": {"narration": narr.get("narration")},
                "state": {
                    "seed": state["seed"],
                    "room": state["room"],
                    "inventory": state["inventory"],
                    "flags": state["flags"],
                }
            })

            if state["flags"].get("escaped"):
                print("\n🎉 You escape!")
                break

            continue  # IMPORTANT: don't also run movement/judge this turn

        # ------------------------------------
        # 1) ENGINE: movement (room transitions)
        # ------------------------------------
        moved, move_text = try_move(state, user_text)

        if moved is True:
            # entering a new room: generate/cache it
            if state["room"] != state["exit_room"]:
                get_room_spec(state, state["room"])

            spec, scoped_view, scoped_truth = build_room_scoped_payload(state)

            judge = {
                "verdict": "partial",
                "gm_result_text": move_text,
                "state_update": {},
                "award_item": None,
                "reason_private": "Engine movement applied.",
                "needs_tool": False
            }
            narr = call_narrator(state, scoped_view, user_text, judge, engine_event_text=move_text)

        elif moved is False:
            # movement attempted but blocked by flags
            judge = {
                "verdict": "incorrect",
                "gm_result_text": move_text,
                "state_update": {},
                "award_item": None,
                "reason_private": "Engine movement blocked.",
                "needs_tool": False
            }
            narr = call_narrator(state, scoped_view, user_text, judge, engine_event_text=move_text)

        else:
            # ------------------------------------------------
            # 2) ENGINE: ambient inspect (harmless look/read)
            # ------------------------------------------------
            inspected_obj = detect_inspect_object(spec, user_text)
            if inspected_obj is not None:
                judge = {
                    "verdict": "partial",
                    "gm_result_text": f"You take a closer look at the {inspected_obj}.",
                    "state_update": {},
                    "award_item": None,
                    "reason_private": "Engine ambient inspect.",
                    "needs_tool": False
                }
                narr = call_narrator(
                    state, scoped_view, user_text, judge,
                    engine_event_text=f"Player inspects: {inspected_obj}"
                )
            else:
                # --------------------------
                # 3) LLM judge (game logic)
                # --------------------------
                judge = call_judge(state, scoped_view, scoped_truth, user_text)

                # --------------------------
                # 4) Tools (if needed)
                # --------------------------
                if judge.get("needs_tool") is True:
                    stations = tool_stations_in_current_room(spec)
                    candidates = build_tool_candidates_from_stations(stations)

                    if not candidates:
                        judge = {
                            "verdict": "invalid",
                            "gm_result_text": "There's nothing here you can use to do that.",
                            "state_update": {},
                            "award_item": None,
                            "reason_private": "needs_tool but no tool stations available.",
                            "needs_tool": False
                        }
                    else:
                        top = retrieve_top_k_tool_candidates(user_text, candidates, k=5)
                        selection = call_tool_selector(user_text, top)

                        choice_id = selection.get("choice_id")
                        if not choice_id or choice_id == "none":
                            judge = {
                                "verdict": "partial",
                                "gm_result_text": "You're not sure which object here could help with that.",
                                "state_update": {},
                                "award_item": None,
                                "reason_private": "Tool selector returned none.",
                                "needs_tool": False
                            }
                        else:
                            obj, tool = choice_id.split("::", 1)

                            if not station_allows_tool(spec, obj, tool):
                                judge = {
                                    "verdict": "invalid",
                                    "gm_result_text": "You can't do that from here.",
                                    "state_update": {},
                                    "award_item": None,
                                    "reason_private": "Station/tool mismatch.",
                                    "needs_tool": False
                                }
                            else:
                                tool_args = selection.get("args") or {}
                                tool_args = apply_autofill_for_known_tool_puzzles(spec, obj, tool, tool_args)
                                tool_output = run_tool(tool, tool_args)

                                tool_ctx = {
                                    "tool_station_object": obj,
                                    "tool_used": tool,
                                    "tool_args": tool_args,
                                    "tool_output": tool_output
                                }
                                judge = call_judge(state, scoped_view, scoped_truth, user_text, tool_ctx=tool_ctx)
                                judge["tool_station_object"] = obj
                                judge["tool_used"] = tool

                # --------------------------
                # 5) Apply judge patch
                # --------------------------
                patch = judge.get("state_update", {}) or {}
                try:
                    validate_patch(state, spec, patch)
                    state = apply_patch(state, patch)

                    award_item = judge.get("award_item")
                    if award_item in (None, "", "null", "None", "NULL"):
                        award_item = None
                    if award_item:
                        state = apply_patch(state, award_item_to_state(state, spec, award_item))

                except Exception as e:
                    print("\n[Judge state update rejected:", e, "]")

                # narrator after judge
                spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
                narr = call_narrator(state, scoped_view, user_text, judge)

        # --------------------------
        # 6) Output + log
        # --------------------------
        print(f"\n[DEBUG] Room: {state['room']}  Turn: {state['turn']}")

        log_turn({
            "turn": state["turn"],
            "player_input": user_text,
            "room": state["room"],
            "theme": theme_name,
            "judge": {
                "verdict": judge.get("verdict"),
                "gm_result_text": judge.get("gm_result_text"),
                "state_update": judge.get("state_update"),
                "award_item": judge.get("award_item"),
                "needs_tool": judge.get("needs_tool"),
            },
            "narrator": {"narration": narr.get("narration")},
            "state": {
                "seed": state["seed"],
                "room": state["room"],
                "inventory": state["inventory"],
                "flags": state["flags"],
            }
        })

        if narr.get("narration"):
            print("\nGame:", narr["narration"])
        if judge.get("gm_result_text"):
            print("\nResult:", judge["gm_result_text"])

        if state["flags"].get("escaped"):
            print("\n🎉 You escape!")
            break

if __name__ == "__main__" :
    main()