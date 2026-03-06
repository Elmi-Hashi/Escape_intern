# escape_room/procgen.py
import random
from .util import stable_hash
from .llm_api import call_story_designer, call_room_designer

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
# Story blueprint (Story AI)
# ============================

def _story_ok(story: dict, room_count: int) -> bool:
    if not isinstance(story, dict):
        return False
    rooms = story.get("rooms")
    if not isinstance(rooms, list) or len(rooms) != room_count:
        return False
    for i, r in enumerate(rooms):
        if not isinstance(r, dict):
            return False
        if r.get("room_id") != f"room_{i}":
            return False
    return True


def init_story_once(state, room_count: int):
    """Run once per game. Produces freeform setting + per-room intentions."""
    if state.get("story") is not None and state.get("room_plan"):
        return

    story = call_story_designer(
        seed=state["seed"],
        room_count=room_count,
        exit_room_id=state["exit_room"],
    )

    if not _story_ok(story, room_count):
        story = {
            "title": "Escape",
            "setting": "an unfamiliar place",
            "premise": "You wake somewhere you don't recognize.",
            "goal": "Find a way out.",
            "rooms": [
                {
                    "room_id": f"room_{i}",
                    "subarea_name": f"room {i}",
                    "purpose": "A step toward escape.",
                    "progression": "You feel closer to leaving.",
                    "constraint": "This area has an unusual constraint.",
                    "signature_mechanic": "search and deduce",
                }
                for i in range(room_count)
            ],
            "exit": {"room_id": state["exit_room"], "description": "Freedom."},
        }

    state["story"] = story
    state["run_title"] = story.get("title")
    state["run_setting"] = story.get("setting")
    state["run_premise"] = story.get("premise")
    state["run_goal"] = story.get("goal")

    rp = {}
    for r in story.get("rooms", []):
        rid = r.get("room_id")
        if not rid:
            continue
        rp[rid] = {
            "subarea_name": r.get("subarea_name") or "room",
            "purpose": r.get("purpose") or "",
            "progression": r.get("progression") or "",
            "constraint": r.get("constraint") or "",
            "signature_mechanic": r.get("signature_mechanic") or "",
        }
    state["room_plan"] = rp


# ============================
# Graph
# ============================

def ensure_run_graph(state, length: int = 4):
    """Build a linear graph with backtracking."""
    if state.get("graph"):
        return

    edges: dict[str, list[dict]] = {}

    for i in range(length):
        rid = f"room_{i}"
        edges.setdefault(rid, [])

        nxt = f"room_{i+1}" if i < length - 1 else state["exit_room"]
        edges[rid].append({
            "to": nxt,
            "via": "exit",
            "direction": "forward",
            "requires_flags": {f"unlocked_{rid}": True},
        })

        if i > 0:
            prev = f"room_{i-1}"
            edges[rid].append({
                "to": prev,
                "via": "exit",
                "direction": "back",
                "requires_flags": {},
            })

    edges[state["exit_room"]] = []
    state["graph"] = edges


# ============================
# RoomModel helpers
# ============================

def _normalize_label(label: str) -> str:
    if not isinstance(label, str):
        return ""
    s = " ".join(label.strip().split())
    if not s:
        return ""
    parts = s.split()
    if len(parts) > 5:
        s = " ".join(parts[:5])
    return s


def _dedup_preserve(seq: list[str]) -> list[str]:
    seen = set()
    out = []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


REQUIRED_SINGLETON_TAGS = ["exit", "info_source"]
REQUIRED_AT_LEAST_ONE_TAGS = ["container", "surface"]


def validate_room_model(model: dict) -> tuple[bool, str]:
    if not isinstance(model, dict):
        return False, "model_not_dict"
    items = model.get("items")
    zones = model.get("zones")
    if not isinstance(items, list) or len(items) < 4:
        return False, "items_missing"
    if not isinstance(zones, list) or len(zones) < 2:
        return False, "zones_missing"

    tag_counts = {t: 0 for t in REQUIRED_SINGLETON_TAGS + REQUIRED_AT_LEAST_ONE_TAGS}
    for it in items:
        if not isinstance(it, dict):
            continue
        tags = it.get("role_tags") or []
        if not isinstance(tags, list):
            continue
        lowtags = [str(t).lower() for t in tags]
        for t in tag_counts:
            if t in lowtags:
                tag_counts[t] += 1

    for t in REQUIRED_SINGLETON_TAGS:
        if tag_counts[t] != 1:
            return False, f"need_exactly_one_{t}"
    for t in REQUIRED_AT_LEAST_ONE_TAGS:
        if tag_counts[t] < 1:
            return False, f"need_{t}"

    return True, "ok"


def build_role_map(items: list[dict]) -> dict[str, dict]:
    role_map: dict[str, dict] = {}
    for it in items:
        tags = [str(t).lower() for t in (it.get("role_tags") or [])]
        for role in ["exit", "info_source", "container", "surface"]:
            if role in tags and role not in role_map:
                role_map[role] = it
    return role_map


# ============================
# Room generation
# ============================

def generate_room_spec(state, room_id: str) -> dict:
    rng = random.Random(stable_hash(f"{state['seed']}::{room_id}"))

    plan = (state.get("room_plan") or {}).get(room_id, {}) or {}
    area = plan.get("subarea_name") or "room"
    purpose = plan.get("purpose") or ""
    constraint = plan.get("constraint") or ""
    signature_mechanic = plan.get("signature_mechanic") or ""

    designed_desc = None
    objects = None
    room_items = None
    role_map = None

    if state.get("story"):
        designed = call_room_designer(
            story=state["story"],
            room_id=room_id,
            subarea_name=area,
            purpose=purpose,
            constraint=constraint,
            signature_mechanic=signature_mechanic,
            min_items=6,
            max_items=9,
        )
        ok, _reason = validate_room_model(designed)
        if ok:
            room_items = designed.get("items")
            role_map = build_role_map(room_items)
            designed_desc = designed.get("room_concept")
            labels = []
            for it in room_items:
                if not isinstance(it, dict):
                    continue
                lbl = _normalize_label(it.get("label", ""))
                if lbl:
                    labels.append(lbl)
            labels = _dedup_preserve(labels)[:9]
            objects = labels

    if not objects or not room_items or not role_map:
        # AI failed: minimal playable non-themed fallback
        room_items = [
            {"id": "exit", "label": "sealed exit hatch", "role_tags": ["exit"], "affordances": ["inspect", "open"]},
            {"id": "note", "label": "torn scrap note", "role_tags": ["info_source"], "affordances": ["inspect", "read"]},
            {"id": "container", "label": "buckled storage box", "role_tags": ["container"], "affordances": ["inspect", "open", "search"]},
            {"id": "surface", "label": "scarred work surface", "role_tags": ["surface"], "affordances": ["inspect", "place"]},
            {"id": "prop1", "label": "odd wall fixture", "role_tags": ["prop"], "affordances": ["inspect", "touch"]},
            {"id": "prop2", "label": "loose floor panel", "role_tags": ["prop"], "affordances": ["inspect", "move"]},
        ]
        role_map = build_role_map(room_items)
        objects = [it["label"] for it in room_items][:9]
        designed_desc = "A strange room with mismatched details."

    exit_obj = _normalize_label(role_map["exit"]["label"])
    info_obj = _normalize_label(role_map["info_source"]["label"])
    container_obj = _normalize_label(role_map["container"]["label"])
    surface_obj = _normalize_label(role_map["surface"]["label"])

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

    # Cache puzzle: hide key in the container
    pid_cache = f"{room_id}__cache"
    puzzles_view[pid_cache] = {
        "description": f"Something about the {container_obj} seems worth checking closely.",
        "hint_small": f"Try inspecting the {container_obj}.",
        "hint_strong": f"Search the {container_obj} thoroughly; it might hide something.",
    }
    puzzles_truth[pid_cache] = {
        "type": "reveal_item_once",
        "reveal_item": key_item,
        "once_flag": f"found_{key_item}",
        "on_success_patch": {"flags": {f"found_{key_item}": True}},
        "requires_object": container_obj,
        "success_text": f"You find {key_item} hidden inside.",
        "fail_text": "You don't find anything new.",
    }

    # Optional crowbar stash
    if has_crowbar_here:
        pid_crowbar = f"{room_id}__crowbar"
        puzzles_view[pid_crowbar] = {
            "description": f"A {tool_item} is tucked where you might miss it.",
            "hint_small": "Inspect around carefully.",
            "hint_strong": "Search the room thoroughly.",
        }
        puzzles_truth[pid_crowbar] = {
            "type": "reveal_item_once",
            "reveal_item": tool_item,
            "once_flag": f"found_{tool_item}",
            "on_success_patch": {"flags": {f"found_{tool_item}": True}},
            "success_text": f"You pick up the {tool_item}.",
            "fail_text": "Nothing else stands out.",
        }

    # Exit lock: requires key
    pid_lock = f"{room_id}__lock"
    puzzles_view[pid_lock] = {
        "description": f"The {exit_obj} is locked.",
        "hint_small": "You might need a key.",
        "hint_strong": f"Find {key_item} and try unlocking it.",
    }
    puzzles_truth[pid_lock] = {
        "type": "requires_item",
        "requires_items": [key_item],
        "on_success_patch": {"flags": {f"unlocked_{room_id}": True}},
        "success_text": "It clicks open.",
        "fail_text": "Still locked.",
    }

    # Riddle: on the info source
    pid_riddle = f"{room_id}__riddle"
    puzzles_view[pid_riddle] = {
        "description": f"On the {info_obj}: '{riddle_q}'",
        "hint_small": "Answer it plainly.",
        "hint_strong": "Try a common short answer.",
    }
    puzzles_truth[pid_riddle] = {
        "type": "pattern_match",
        "answers": riddle_answers,
        "on_success_patch": {"flags": {f"riddle_{room_id}_solved": True}},
        "success_text": "That seems right.",
        "fail_text": "That doesn't fit.",
    }

    # Cipher tool puzzle on the surface
    pid_cipher = f"{room_id}__cipher"
    puzzles_view[pid_cipher] = {
        "description": f"Marked on the {surface_obj}: '{cipher_text}'. It looks encoded.",
        "hint_small": "It might be a simple shift.",
        "hint_strong": "Try a Caesar shift.",
    }
    puzzles_truth[pid_cipher] = {
        "type": "tool_required",
        "tool": "caesar_decrypt",
        "station_object": surface_obj,
        "expects_plaintext": cipher_plain,
        "ciphertext": cipher_text,
        "shift": cipher_shift,
        "on_success_patch": {"flags": {f"decoded_{room_id}": True}},
        "success_text": "The message resolves into something meaningful.",
        "fail_text": "It still looks like nonsense.",
    }

    object_to_tools: dict[str, list[str]] = {surface_obj: ["caesar_decrypt"]}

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

    setting = state.get("run_setting") or "an unknown setting"
    base_desc = (
        designed_desc.strip()
        if isinstance(designed_desc, str) and designed_desc.strip()
        else f"In {setting}, you enter {area}."
    )
    desc = f"{base_desc} You notice: {', '.join(objects)}."

    exit_desc = None
    if isinstance(state.get("story"), dict):
        exit_desc = ((state["story"].get("exit") or {}).get("description"))
    if not exit_desc:
        exit_desc = "Cold air and open sky. You're out."

    game_view = {
        "rooms": {
            room_id: {"description": desc, "objects": objects},
            state["exit_room"]: {"description": exit_desc, "objects": []},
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
            "role_labels": {
                "exit": exit_obj,
                "info_source": info_obj,
                "container": container_obj,
                "surface": surface_obj,
            },
            "room_items": room_items,
        },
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



def pregenerate_all_rooms(state, room_count: int):
    """
    Generate and cache every playable room up front so the run is coherent
    before the player starts moving around.
    """
    ensure_run_graph(state, length=room_count)

    generated = []
    for i in range(room_count):
        room_id = f"room_{i}"
        spec = get_room_spec(state, room_id)
        generated.append((room_id, spec))

    return generated
