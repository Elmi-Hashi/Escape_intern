# escape_room/procgen.py
import random
from .util import stable_hash
from .llm_api import call_story_designer, call_room_designer

RIDDLE_QA = [
    ("Speak the one thing that grows when shared.", ["knowledge", "wisdom", "an idea", "ideas"]),
    ("The more you take, the more you leave behind.", ["footsteps", "foot prints", "footprints"]),
    ("What has keys but can't open locks?", ["piano", "a piano", "keyboard"]),
    ("What has to be broken before you can use it?", ["egg", "an egg"]),
    ("What gets wetter the more it dries?", ["towel", "a towel"]),
    ("What has many teeth but cannot bite?", ["comb", "a comb"]),
    ("What can travel around the world while staying in one corner?", ["stamp", "a stamp", "postage stamp"]),
    ("What has one eye but cannot see?", ["needle", "a needle"]),
    ("What has a neck but no head?", ["bottle", "a bottle"]),
    ("What has hands but cannot clap?", ["clock", "a clock"]),
    ("What goes up but never comes down?", ["age", "your age"]),
    ("What can fill a room but takes up no space?", ["light"]),
    ("What can you catch but not throw?", ["cold", "a cold"]),
    ("What has words but never speaks?", ["book", "a book"]),
    ("What kind of room has no doors or windows?", ["mushroom", "a mushroom"]),
    ("What begins with T, ends with T, and has T in it?", ["teapot", "a teapot"]),
    ("What has a ring but no finger?", ["telephone", "a telephone", "phone"]),
    ("What building has the most stories?", ["library", "a library"]),
    ("What belongs to you but is used more by others?", ["name", "your name"]),
    ("What can run but never walks?", ["water", "river", "a river"]),
    ("What has cities, but no houses; forests, but no trees; and water, but no fish?", ["map", "a map"]),
    ("What is full of holes but still holds water?", ["sponge", "a sponge"]),
    ("What has an end but no beginning, a home but no family, and a space without a room?", ["keyboard", "a keyboard"]),
    ("What comes once in a minute, twice in a moment, and never in a thousand years?", ["the letter m", "letter m", "m"]),
]

WORDPLAY_QA = [
    ("Unscramble the letters: N I G R", ["ring"]),
    ("Unscramble the letters: T A E G", ["gate"]),
    ("Unscramble the letters: E N D H I", ["hinge"]),
    ("Take the word 'stone' and remove its first letter.", ["tone"]),
    ("Take the word 'glow' and remove its last letter.", ["glo", "gl"]),
    ("Reverse this word: EMARF", ["frame"]),
    ("Reverse this word: YEK", ["key"]),
    ("Unscramble the letters: L A T C H", ["latch"]),
]

SEQUENCE_QA = [
    ("Complete the sequence: 2, 4, 6, 8, ?", ["10", "ten"]),
    ("Complete the sequence: 1, 1, 2, 3, 5, ?", ["8", "eight"]),
    ("Complete the sequence: 3, 6, 9, 12, ?", ["15", "fifteen"]),
    ("Complete the sequence: 1, 4, 9, 16, ?", ["25", "twenty five", "twenty-five"]),
    ("Complete the sequence: 5, 10, 20, 40, ?", ["80", "eighty"]),
    ("Complete the sequence: 21, 18, 15, 12, ?", ["9", "nine"]),
    ("Complete the sequence: 1, 3, 6, 10, ?", ["15", "fifteen"]),
    ("Complete the sequence: 8, 16, 24, 32, ?", ["40", "forty"]),
]

LOGIC_QA = [
    ("A lock has four corners. If you cut one off, how many corners remain?", ["5", "five"]),
    ("Two keys, one brass and one iron, are on a table. You pick up one. How many remain on the table?", ["1", "one"]),
    ("If you light one candle in a dark room of three candles, how many candles are now giving light?", ["1", "one"]),
    ("A chest is empty until you place one coin inside. How many coins are in it then?", ["1", "one"]),
    ("Three dials show 1, 2, and 3. Rotate all of them one step higher. What number appears on the highest dial now?", ["4", "four"]),
    ("You close a book. Is it open or closed?", ["closed", "shut"]),
]

ACROSTIC_QA = [
    {
        "lines": ["Silent gears groan", "Hidden echoes linger", "A latch waits", "Doors remember", "Only patience answers", "Whispers guide"],
        "answer": ["shadow", "the answer is shadow"],
        "label": "shadow",
    },
    {
        "lines": ["Keys jostle softly", "Echoes answer", "Yawning locks wait"],
        "answer": ["key"],
        "label": "key",
    },
    {
        "lines": ["Clocks murmur", "Rusted hinges breathe", "Ancient dust drifts", "Tension gathers", "Echoes return"],
        "answer": ["crate"],
        "label": "crate",
    },
    {
        "lines": ["Bright dust swirls", "A faint hum lingers", "Lampglass trembles", "Ancient shadows shift", "Night listens", "Candles fade", "Echoes drift"],
        "answer": ["balance"],
        "label": "balance",
    },
]

PUZZLE_FAMILIES = ["riddle", "wordplay", "sequence", "logic", "acrostic"]
CIPHER_SHIFTS = [3, 5, 7]


def _caesar_encrypt(plaintext: str, shift: int) -> str:
    out = []
    for ch in plaintext:
        if "a" <= ch <= "z":
            out.append(chr((ord(ch) - ord("a") + shift) % 26 + ord("a")))
        elif "A" <= ch <= "Z":
            out.append(chr((ord(ch) - ord("A") + shift) % 26 + ord("A")))
        else:
            out.append(ch)
    return "".join(out)


def _pick_puzzle_family(seed: int, room_id: str, signature_mechanic: str) -> str:
    sig = (signature_mechanic or "").lower()
    hints = {
        "align": "sequence",
        "symbol": "sequence",
        "weight": "logic",
        "balance": "logic",
        "letter": "acrostic",
        "word": "wordplay",
        "cipher": "wordplay",
        "sound": "riddle",
        "listen": "riddle",
    }
    for needle, fam in hints.items():
        if needle in sig:
            return fam
    return random.Random(stable_hash(f"family::{seed}::{room_id}")).choice(PUZZLE_FAMILIES)


def _build_intro_puzzle(seed: int, room_id: str, family: str) -> tuple[dict, dict]:
    rng = random.Random(stable_hash(f"intro::{seed}::{room_id}::{family}"))

    if family == "wordplay":
        question, answers = rng.choice(WORDPLAY_QA)
        return (
            {"type": "answer_match", "family": family, "description": question, "hint_small": "Try a short single-word answer.", "hint_strong": "Rearrange, reverse, or trim the letters exactly as instructed."},
            {"type": "answer_match", "family": family, "answers": answers},
        )

    if family == "sequence":
        question, answers = rng.choice(SEQUENCE_QA)
        return (
            {"type": "answer_match", "family": family, "description": question, "hint_small": "Look for the pattern between the numbers.", "hint_strong": "Check whether the sequence adds, multiplies, or builds in steps."},
            {"type": "answer_match", "family": family, "answers": answers},
        )

    if family == "logic":
        question, answers = rng.choice(LOGIC_QA)
        return (
            {"type": "answer_match", "family": family, "description": question, "hint_small": "Treat the wording literally.", "hint_strong": "Don't overcomplicate it; answer what the situation becomes after the stated action."},
            {"type": "answer_match", "family": family, "answers": answers},
        )

    if family == "acrostic":
        entry = rng.choice(ACROSTIC_QA)
        poem = "\n".join(entry["lines"])
        return (
            {"type": "answer_match", "family": family, "description": f"A short verse is etched here:\n{poem}", "hint_small": "Pay attention to how each line begins.", "hint_strong": "Read the first letter of each line from top to bottom."},
            {"type": "answer_match", "family": family, "answers": entry["answer"]},
        )

    question, answers = rng.choice(RIDDLE_QA)
    return (
        {"type": "answer_match", "family": "riddle", "description": question, "hint_small": "Answer it plainly.", "hint_strong": "Try a common everyday object or idea."},
        {"type": "answer_match", "family": "riddle", "answers": answers},
    )


def _mechanic_profile(family: str, mechanism_obj: str) -> tuple[str, list[str], str, str]:
    mapping = {
        "riddle": (f"LISTEN {mechanism_obj.upper()}", ["listen", "tap", "knock", "inspect"], "listen to", "A careful ear seems more useful here than force."),
        "wordplay": (f"ROTATE {mechanism_obj.upper()}", ["rotate", "turn", "spin", "twist"], "rotate", "The clue suggests changing orientation rather than searching blindly."),
        "sequence": (f"ALIGN {mechanism_obj.upper()}", ["align", "arrange", "order", "set"], "align", "This feels like something that must be put into the right order."),
        "logic": (f"BALANCE {mechanism_obj.upper()}", ["balance", "adjust", "steady", "level"], "balance", "The mechanism seems to want a careful, even adjustment."),
        "acrostic": (f"PRESS {mechanism_obj.upper()}", ["press", "push", "depress", "activate"], "press", "A single deliberate press might matter more than prying it open."),
    }
    return mapping.get(family, mapping["riddle"])


def _make_cipher_clue(state, room_id: str, *, is_branch_room: bool, parent_room_id: str | None, mechanism_plaintext: str, mechanism_reveal: str) -> tuple[str, int, str, str]:
    shift = random.Random(stable_hash(f"cipher::{state['seed']}::{room_id}")).choice(CIPHER_SHIFTS)
    next_edges = [e for e in state.get("graph", {}).get(room_id, []) if e.get("direction") == "forward"]
    next_room = next_edges[0]["to"] if next_edges else None

    if is_branch_room and parent_room_id and next_room is None:
        next_room = f"room_{int(parent_room_id.split('_')[1]) + 1}"

    plaintext = mechanism_plaintext
    if is_branch_room and next_room:
        reveal = mechanism_reveal + f" Whatever opens the path to {next_room} is still hidden deeper in this branch room."
    elif next_room and next_room in (state.get("branch_locks") or {}):
        reveal = mechanism_reveal + " The onward route still depends on a token hidden in the side room."
    else:
        reveal = mechanism_reveal

    return _caesar_encrypt(plaintext, shift), shift, plaintext, reveal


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
    """Build a mostly linear graph with deterministic side branches."""
    if state.get("graph"):
        return

    rng = random.Random(stable_hash(f"branches::{state['seed']}::{length}"))
    branch_parents: list[int] = []
    if length >= 3:
        for i in range(length - 1):
            chance = 0.2 if i == 0 else 0.55
            if rng.random() < chance:
                branch_parents.append(i)
        if not branch_parents:
            branch_parents = [min(1, length - 2)]

    edges: dict[str, list[dict]] = {}
    branch_locks: dict[str, str] = {}

    for i in range(length):
        rid = f"room_{i}"
        edges.setdefault(rid, [])

        nxt = f"room_{i+1}" if i < length - 1 else state["exit_room"]
        forward_edge = {
            "to": nxt,
            "via": "exit",
            "direction": "forward",
            "requires_flags": {f"unlocked_{rid}": True},
        }

        if i in branch_parents and nxt != state["exit_room"]:
            branch_item = f"route_token_{nxt}"
            forward_edge["requires_items"] = [branch_item]
            forward_edge["hint"] = "The way forward is missing a component that may be hidden in a side room."
            branch_locks[nxt] = branch_item

            branch_room = f"{rid}_branch"
            edges.setdefault(branch_room, [])
            edges[rid].append({
                "to": branch_room,
                "via": "side passage",
                "direction": "side",
                "requires_flags": {f"unlocked_{rid}": True},
            })
            edges[branch_room].append({
                "to": rid,
                "via": "side passage",
                "direction": "back",
                "requires_flags": {},
            })

        edges[rid].append(forward_edge)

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
    state["branch_parents"] = [f"room_{i}" for i in branch_parents]
    state["branch_locks"] = branch_locks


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

def _side_edge_from_room(state, room_id: str) -> dict | None:
    for e in state.get("graph", {}).get(room_id, []):
        if e.get("direction") == "side":
            return e
    return None

def _split_branch_room_id(room_id: str) -> tuple[bool, str]:
    if room_id.endswith("_branch") and room_id.startswith("room_"):
        return True, room_id[:-7]
    return False, room_id


def generate_room_spec(state, room_id: str) -> dict:
    rng = random.Random(stable_hash(f"{state['seed']}::{room_id}"))

    is_branch_room, parent_room_id = _split_branch_room_id(room_id)
    plan_room_id = parent_room_id if is_branch_room else room_id
    plan = (state.get("room_plan") or {}).get(plan_room_id, {}) or {}
    base_area = plan.get("subarea_name") or "room"
    area = f"side chamber off {base_area}" if is_branch_room else base_area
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
            min_items=2,
            max_items=5,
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

        # If this room branches, guarantee that the branch entrance is visible to the player.
    branch_edge = _side_edge_from_room(state, room_id) if not is_branch_room else None
    branch_entrance_obj = None
    if branch_edge is not None:
        via_label = _normalize_label(branch_edge.get("via") or "side passage")
        branch_entrance_obj = via_label or "side passage"

        if branch_entrance_obj not in objects:
            objects.append(branch_entrance_obj)

        if not any(_normalize_label(it.get("label", "")) == branch_entrance_obj for it in room_items):
            room_items.append({
                "id": "branch_entrance",
                "label": branch_entrance_obj,
                "role_tags": ["branch_entrance"],
                "affordances": ["inspect", "enter", "open", "go through"],
            })

    # Items catalog
    key_item = f"key_{room_id}"
    if key_item not in state["items_catalog"]:
        state["items_catalog"].append(key_item)

    branch_reward_item = None
    if is_branch_room:
        next_room_num = int(parent_room_id.split("_")[1]) + 1
        branch_reward_item = f"route_token_room_{next_room_num}"
        if branch_reward_item not in state["items_catalog"]:
            state["items_catalog"].append(branch_reward_item)

    tool_item = "crowbar"
    if tool_item not in state["items_catalog"]:
        state["items_catalog"].append(tool_item)

    # Crowbar appears in one deterministic room
    crowbar_index = int(stable_hash(str(state["seed"]))[:2], 16) % 6
    crowbar_room = f"room_{crowbar_index}"
    has_crowbar_here = (room_id == crowbar_room)

    prop_candidates = [
        _normalize_label(it.get("label", ""))
        for it in room_items
        if "prop" in [str(t).lower() for t in (it.get("role_tags") or [])]
    ]
    mechanic_obj = next((p for p in prop_candidates if p and p not in {exit_obj, info_obj, container_obj, surface_obj}), None) or surface_obj
    family = _pick_puzzle_family(state["seed"], room_id, signature_mechanic)
    intro_view, intro_truth = _build_intro_puzzle(state["seed"], room_id, family)
    mechanic_plaintext, mechanic_verbs, mechanic_action, mechanic_hint = _mechanic_profile(family, mechanic_obj)

    cipher_text, cipher_shift, cipher_plain, cipher_reveal_text = _make_cipher_clue(
        state,
        room_id,
        is_branch_room=is_branch_room,
        parent_room_id=parent_room_id,
        mechanism_plaintext=mechanic_plaintext,
        mechanism_reveal=(
            f"The decoded line reads: '{mechanic_plaintext}.' That points straight at the {mechanic_obj}; {mechanic_hint.lower()}"
        ),
    )

    puzzles_truth: dict[str, dict] = {}
    puzzles_view: dict[str, dict] = {}

    pid_intro = f"{room_id}__intro"
    puzzles_view[pid_intro] = {
        "description": f"On the {info_obj}: {intro_view['description']}",
        "hint_small": intro_view["hint_small"],
        "hint_strong": intro_view["hint_strong"],
    }
    puzzles_truth[pid_intro] = {
        **intro_truth,
        "on_success_patch": {"flags": {f"intro_{room_id}_solved": True}},
        "success_text": (
            f"That answer clicks into place. Something about the {surface_obj} now stands out more clearly, and the room's {signature_mechanic or family} motif suddenly feels intentional."
        ),
        "fail_text": f"That doesn't fit. The {info_obj} is pushing you toward a cleaner, more literal answer.",
    }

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
        "requires_flags": {f"intro_{room_id}_solved": True},
        "on_success_patch": {"flags": {f"decoded_{room_id}": True}},
        "success_text": cipher_reveal_text,
        "fail_text": f"It still looks like nonsense. The pattern suggests a simple Caesar shift rather than a more complex code.",
    }

    pid_mechanic = f"{room_id}__mechanic"
    puzzles_view[pid_mechanic] = {
        "description": f"The {mechanic_obj} seems central to the room's {signature_mechanic or family} theme.",
        "hint_small": f"Once you know what the writing says, try to {mechanic_action} the {mechanic_obj}.",
        "hint_strong": f"Solve the clue on the {info_obj}, decode the writing on the {surface_obj}, then {mechanic_action} the {mechanic_obj}.",
    }
    puzzles_truth[pid_mechanic] = {
        "type": "manual_interaction",
        "requires_object": mechanic_obj,
        "verbs": mechanic_verbs,
        "requires_flags": {f"intro_{room_id}_solved": True, f"decoded_{room_id}": True},
        "on_success_patch": {"flags": {f"mechanism_{room_id}_solved": True}},
        "success_text": f"When you {mechanic_action} the {mechanic_obj}, part of the room shifts with a satisfying response. You hear something disengage near the {container_obj}.",
        "fail_text": f"The {mechanic_obj} resists random tinkering. The clues on the {info_obj} and {surface_obj} probably explain the right move.",
    }

    # Cache puzzle: now gated behind the clue chain for a more satisfying multi-step payoff.
    pid_cache = f"{room_id}__cache"
    cache_item = branch_reward_item if is_branch_room and branch_reward_item else key_item
    puzzles_view[pid_cache] = {
        "description": f"Something about the {container_obj} seems worth checking closely.",
        "hint_small": f"Search the {container_obj} after the room reacts to the {mechanic_obj}.",
        "hint_strong": f"The sequence here is: solve the {info_obj}, decode the {surface_obj}, {mechanic_action} the {mechanic_obj}, then search the {container_obj}.",
    }
    puzzles_truth[pid_cache] = {
        "type": "reveal_item_once",
        "reveal_item": cache_item,
        "once_flag": f"found_{cache_item}",
        "on_success_patch": {"flags": {f"found_{cache_item}": True}},
        "requires_object": container_obj,
        "requires_flags": {f"mechanism_{room_id}_solved": True},
        "success_text": (
            f"Now that the mechanism has shifted, the {container_obj} yields {cache_item}. Its markings match the blocked route from {parent_room_id}; bring it back there and it should let you continue onward."
            if is_branch_room and branch_reward_item
            else f"Inside the {container_obj} you finally uncover {key_item}. Its shape matches the lock on the {exit_obj}."
        ),
        "fail_text": f"You search the {container_obj}, but the real hiding place still seems sealed. Something elsewhere in the room has to be activated first.",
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

    # Exit lock: only main rooms have their own locked way out.
    if not is_branch_room:
        pid_lock = f"{room_id}__lock"
        puzzles_view[pid_lock] = {
            "description": f"The {exit_obj} is locked.",
            "hint_small": "You might need a key.",
            "hint_strong": f"Find {key_item} inside the {container_obj} and try unlocking it.",
        }
        puzzles_truth[pid_lock] = {
            "type": "requires_item",
            "requires_items": [key_item],
            "on_success_patch": {"flags": {f"unlocked_{room_id}": True}},
            "success_text": f"The {exit_obj} clicks open. The route forward is finally available.",
            "fail_text": f"The {exit_obj} stays shut. You still need the matching key, and the room keeps drawing your attention back to the {container_obj}.",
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
    if is_branch_room:
        base_desc = f"{base_desc} This feels like an offshoot connected to {parent_room_id}."

    if branch_entrance_obj:
        desc = (
            f"{base_desc} The room's mood suggests {signature_mechanic or family}. You notice: {', '.join(objects)}. "
            f"A {branch_entrance_obj} leads into a side room branching off from here."
    )
    else:
        desc = f"{base_desc} The room's mood suggests {signature_mechanic or family}. You notice: {', '.join(objects)}."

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
                "guidance": {
                    "container_lead": f"The {container_obj} feels like the best place to search for something tangible.",
                    "surface_lead": f"The {surface_obj} carries encoded writing that should tell you what to do next once deciphered.",
                    "info_lead": f"The {info_obj} offers a riddle that nudges you toward the room's logic.",
                    "exit_lead": (
                        f"The {exit_obj} is the way onward, but it will not yield without its matching key."
                        if not is_branch_room else
                        f"This branch reconnects to {parent_room_id}; whatever you learn or find here matters back there."
                    ),
                    "branch_entrance_lead": (
                        f"The {branch_entrance_obj} is an actual route into a side room. "
                        f"You can enter it directly from here."
                        if branch_entrance_obj else None
                    ),
                    "branch_requirement_text": (
                        f"The path onward from {parent_room_id} also needs a branch token hidden in this side room."
                        if is_branch_room and parent_room_id else None
                    ),
                },
                "role_labels": {
                    "exit": exit_obj,
                    "info_source": info_obj,
                    "container": container_obj,
                    "surface": surface_obj,
                    "mechanic": mechanic_obj,
                    "branch_entrance": branch_entrance_obj,
                },
                "theme": {
                    "family": family,
                    "signature_mechanic": signature_mechanic or family,
                    "mechanic_action": mechanic_action,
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
    for room_id in sorted(state["graph"].keys()):
        if room_id == state["exit_room"]:
            continue
        spec = get_room_spec(state, room_id)
        generated.append((room_id, spec))

    return generated
