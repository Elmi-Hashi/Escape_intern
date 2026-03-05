# escape_room/procgen.py
import random
from .util import stable_hash

# ============================
# Procedural content templates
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


# ============================
# Graph + theme selection
# ============================

def ensure_run_graph(state, length: int = 4):
    """
    Build a linear graph:
      room_0 <-> room_1 <-> ... <-> room_{length-1} -> outside

    Forward movement requires unlocked_room_i.
    Backward movement is always allowed (no lock), so rooms remain revisitable.
    """
    if state.get("graph"):
        return

    edges: dict[str, list[dict]] = {}

    for i in range(length):
        rid = f"room_{i}"
        edges.setdefault(rid, [])

        # forward edge
        nxt = f"room_{i+1}" if i < length - 1 else state["exit_room"]
        edges[rid].append({
            "to": nxt,
            "via": "door",
            "direction": "forward",
            "requires_flags": {f"unlocked_{rid}": True},
        })

        # backward edge (only if not the first room)
        if i > 0:
            prev = f"room_{i-1}"
            edges[rid].append({
                "to": prev,
                "via": "door",
                "direction": "back",
                "requires_flags": {},  # allow backtracking freely
            })

    edges[state["exit_room"]] = []
    state["graph"] = edges


def set_run_theme_once(state):
    if state.get("theme_id") is not None:
        return
    rng = random.Random(stable_hash(str(state["seed"])))
    state["theme_id"] = rng.randrange(len(THEMES))


# ============================
# Room generation
# ============================

def generate_room_spec(state, room_id: str) -> dict:
    """
    Generates one room spec deterministically from (seed, room_id).
    IMPORTANT CHANGE: fewer objects per room
      - swaps: 0–1 (instead of 1–2)
      - extras: 0–2 (instead of 2–4)
      - signature does NOT add a new object (it is chosen from objects)
    """
    rng = random.Random(stable_hash(f"{state['seed']}::{room_id}"))
    theme, lighting, base_objs = THEMES[state["theme_id"]]
    area = rng.choice(SUBAREAS.get(theme, ["chamber"]))

    # Start with core objects
    objects = list(base_objs)

    # Swaps (0–1) for variety without increasing count
    swaps = list(BASE_SWAPS.get(theme, []))
    rng.shuffle(swaps)
    for (a, b) in swaps[: rng.randint(0, 1)]:
        objects = [b if o == a else o for o in objects]

    # Ensure door exists
    if "door" not in objects:
        objects.append("door")

    # Extras (0–2) to reduce clutter
    # extras = list(EXTRA_PROPS.get(theme, []))
    # rng.shuffle(extras)
    # objects += extras[: rng.randint(0, 2)]

    #use when removing extras temp
    extras = []

    # Note always present (keeps the "read/inspect note" affordance)
    if "note" not in objects:
        objects.append("note")

    # Deduplicate while preserving order
    seen = set()
    objects = [o for o in objects if not (o in seen or seen.add(o))]

    # Signature: choose an existing object (does NOT add an extra item)
    non_door_objs = [o for o in objects if "door" not in o.lower()]
    signature_obj = rng.choice(non_door_objs) if non_door_objs else "note"

    # Items catalog
    key_item = f"key_{room_id}"
    if key_item not in state["items_catalog"]:
        state["items_catalog"].append(key_item)

    tool_item = "crowbar"
    if tool_item not in state["items_catalog"]:
        state["items_catalog"].append(tool_item)

    # Crowbar appears in one deterministic room
    crowbar_index = int(stable_hash(str(state["seed"]))[:2], 16) % 6
    crowbar_room = f"room_{crowbar_index}"
    has_crowbar_here = (room_id == crowbar_room)

    cipher_text, cipher_shift, cipher_plain = rng.choice(CIPHERS)
    riddle_q, riddle_answers = rng.choice(RIDDLE_QA)

    puzzles_truth: dict[str, dict] = {}
    puzzles_view: dict[str, dict] = {}

    # Cache puzzle: hide key in a chosen object
    searchable = signature_obj if rng.random() < 0.5 else rng.choice(non_door_objs or ["note"])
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

    # Optional crowbar stash puzzle
    if has_crowbar_here:
        pid_tool = f"{room_id}__tool_cache"
        stash_obj = rng.choice(non_door_objs or ["note"])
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

    # Door lock puzzle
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

    # Riddle puzzle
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

    # Tool-required cipher puzzle (only if a station object exists)
    station_obj = None
    for candidate in ["desk", "writing desk", "console", "status terminal", "workbench", "steel table"]:
        if candidate in objects:
            station_obj = candidate
            break

    object_to_tools: dict[str, list[str]] = {}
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

    # Allowed patch keys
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
        "meta": {"area": area, "signature_object": signature_obj},
    }


# ============================
# Spec caching + payload builder
# ============================

def get_room_spec(state, room_id: str) -> dict:
    cache = state["room_cache"]
    if room_id not in cache:
        cache[room_id] = generate_room_spec(state, room_id)
        for fk in cache[room_id]["allowed"]["flags_can_set"]:
            if fk not in state["flags"]:
                state["flags"][fk] = False
    return cache[room_id]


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