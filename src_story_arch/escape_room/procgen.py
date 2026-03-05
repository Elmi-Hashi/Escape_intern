# escape_room/procgen.py
import random
from .util import stable_hash
from .llm_api import call_story_designer, call_room_designer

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
# Story blueprint (Story AI) — new architecture layer
# ============================

THEME_NAME_TO_ID = {name: i for i, (name, _, _) in enumerate(THEMES)}

def init_story_once(state, room_count: int):
    """
    Runs once per game:
      - calls Story Designer AI to get a coherent blueprint
      - sets state.theme_id + story fields + room_plan
    Falls back to random theme + procedural subareas if LLM output is invalid.
    """
    if state.get("story") is not None and state.get("room_plan"):
        return

    allowed_themes = [t[0] for t in THEMES]
    story = call_story_designer(
        seed=state["seed"],
        allowed_themes=allowed_themes,
        room_count=room_count,
        exit_room_id=state["exit_room"],
    )

    theme = story.get("theme")
    rooms = story.get("rooms")

    if theme not in allowed_themes or not isinstance(rooms, list) or len(rooms) != room_count:
        # fallback story
        set_run_theme_once(state)
        theme_name, _, _ = THEMES[state["theme_id"]]
        story = {
            "title": f"Escape the {theme_name}",
            "theme": theme_name,
            "premise": f"You must escape a {theme_name}.",
            "goal": "Find a way out.",
            "rooms": [
                {
                    "room_id": f"room_{i}",
                    "subarea_name": random.choice(SUBAREAS.get(theme_name, ["chamber"])),
                    "purpose": "A step deeper into the escape.",
                    "progression": "You can continue onward.",
                }
                for i in range(room_count)
            ],
            "exit": {"room_id": state["exit_room"], "description": "Cold air and open sky. You're out."},
        }

    state["story"] = story

    story_theme = story.get("theme")
    if story_theme in THEME_NAME_TO_ID:
        state["theme_id"] = THEME_NAME_TO_ID[story_theme]
    else:
        set_run_theme_once(state)

    state["run_title"] = story.get("title")
    state["run_premise"] = story.get("premise")
    state["run_goal"] = story.get("goal")

    rp = {}
    for r in story.get("rooms", []):
        rid = r.get("room_id")
        if rid:
            rp[rid] = {
                "subarea_name": r.get("subarea_name") or "chamber",
                "purpose": r.get("purpose") or "",
                "progression": r.get("progression") or "",
            }
    state["room_plan"] = rp


def _suggested_object_pool_for_theme(theme: str) -> list[str]:
    """Small, theme-scoped pool (not a big content library)."""
    base = []
    for name, _, base_objs in THEMES:
        if name == theme:
            base = list(base_objs)
            break
    extras = list(EXTRA_PROPS.get(theme, []))
    swaps = [b for _, b in BASE_SWAPS.get(theme, [])]
    pool = base + swaps + extras + ["note", "door"]
    seen = set()
    out = []
    for o in pool:
        if o not in seen:
            seen.add(o)
            out.append(o)
    return out


def _normalize_objects(objs: list[str]) -> list[str]:
    out = []
    for o in objs:
        if not isinstance(o, str):
            continue
        o2 = o.strip()
        if not o2:
            continue
        if len(o2.split()) > 4:
            o2 = " ".join(o2.split()[:4])
        out.append(o2)
    seen = set()
    dedup = []
    for o in out:
        if o not in seen:
            seen.add(o)
            dedup.append(o)
    return dedup


_CONTAINER_WORDS = ("cabinet", "locker", "drawer", "chest", "crate", "box", "safe", "wardrobe", "sideboard", "locker")
_SURFACE_WORDS = ("desk", "table", "workbench", "terminal", "console", "bench")

def _has_container(objs: list[str]) -> bool:
    low = " ".join(o.lower() for o in objs)
    return any(w in low for w in _CONTAINER_WORDS)

def _has_surface(objs: list[str]) -> bool:
    low = " ".join(o.lower() for o in objs)
    return any(w in low for w in _SURFACE_WORDS)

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

    # Story-driven subarea + purpose (if available)
    plan = (state.get("room_plan") or {}).get(room_id, {}) or {}
    area = plan.get("subarea_name") or rng.choice(SUBAREAS.get(theme, ["chamber"]))
    purpose = plan.get("purpose") or ""

    # ------------------------------------------------------------
    # Room Designer AI: generate description + objects (middle ground)
    # ------------------------------------------------------------
    designed_desc = None
    objects = None

    if state.get("story"):
        suggested = _suggested_object_pool_for_theme(theme)
        designed = call_room_designer(
            story=state["story"],
            room_id=room_id,
            subarea_name=area,
            purpose=purpose,
            suggested_objects=suggested,
            max_objects=6,
        )

        designed_desc = designed.get("description") if isinstance(designed, dict) else None
        objs = _normalize_objects((designed or {}).get("objects", []) if isinstance(designed, dict) else [])
        # enforce core affordances
        if "door" not in [o.lower() for o in objs]:
            objs = ["door"] + objs
        if "note" not in [o.lower() for o in objs]:
            objs = objs + ["note"]

        # keep within 4..6 objects
        if len(objs) < 4:
            for s in suggested:
                if len(objs) >= 4:
                    break
                if s not in objs and s not in ("door", "note"):
                    objs.append(s)

        # ensure at least one container + one surface/station
        if not _has_container(objs):
            cand = next((s for s in suggested if any(w in s.lower() for w in _CONTAINER_WORDS)), None) or "cabinet"
            if cand not in objs:
                objs.insert(1, cand)

        if not _has_surface(objs):
            cand = next((s for s in suggested if any(w in s.lower() for w in _SURFACE_WORDS)), None) or "table"
            if cand not in objs:
                # put it near front for visibility
                insert_at = 2 if len(objs) >= 2 else 1
                objs.insert(insert_at, cand)

        # final trim (preserve door + note)
        objs = _normalize_objects(objs)
        # keep door first, note last if possible
        objs_no_core = [o for o in objs if o.lower() not in ("door", "note")]
        objs = ["door"] + objs_no_core
        if len(objs) > 5:
            objs = objs[:5]
        if "note" not in [o.lower() for o in objs]:
            objs.append("note")
        else:
            # move note to end
            objs = [o for o in objs if o.lower() != "note"] + ["note"]

        objects = objs

    # ------------------------------------------------------------
    # Fallback: lightweight procedural objects (if room designer fails)
    # ------------------------------------------------------------
    if not objects:
        objects = list(base_objs)

        swaps = list(BASE_SWAPS.get(theme, []))
        rng.shuffle(swaps)
        for (a, b) in swaps[: rng.randint(0, 1)]:
            objects = [b if o == a else o for o in objects]

        if "door" not in objects:
            objects.append("door")

        # Extras (0–2)
        extras = list(EXTRA_PROPS.get(theme, []))
        rng.shuffle(extras)
        objects += extras[: rng.randint(0, 2)]

        if "note" not in objects:
            objects.append("note")

        # Deduplicate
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

    base_desc = f"A {theme} {area} under {lighting}."
    if designed_desc and isinstance(designed_desc, str) and designed_desc.strip():
        base_desc = designed_desc.strip()
    desc = f"{base_desc} You notice: {', '.join(objects)}."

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