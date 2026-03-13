import re, math, os
from sentence_transformers import SentenceTransformer
from duckduckgo_search import DDGS

from .util import apply_patch

# ---------- validation ----------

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


# ---------- text helpers ----------

def _wordish(text: str) -> str:
    return re.sub(r"[^a-z0-9\s_-]+", " ", text.lower()).strip()


def _room_objects(spec) -> list[str]:
    return list((spec.get("game_view") or {}).get("rooms", {}).get(spec.get("room_id"), {}).get("objects", []))


def _match_room_object(spec, text: str) -> str | None:
    t = _wordish(text)
    objs = sorted(_room_objects(spec), key=lambda s: len(s), reverse=True)
    for o in objs:
        if _wordish(o) in t:
            return o
    words = set(t.split())
    stop = {"the", "a", "an", "to", "of", "and", "in", "on", "at", "with", "from", "my", "your"}
    best = None
    best_score = 0
    for o in objs:
        ow = set(_wordish(o).split()) - stop
        score = len((words - stop) & ow)
        if score > best_score:
            best = o
            best_score = score
    return best if best_score >= 1 else None


def build_inspect_feedback(state, spec, obj: str) -> str:
    meta = spec.get("meta") or {}
    roles = meta.get("role_labels") or {}
    guide = meta.get("guidance") or {}
    room_id = spec.get("room_id")

    if obj == roles.get("branch_entrance"):
        return (
            guide.get("branch_entrance_lead")
            or f"The {obj} is a real route, not decoration. You can enter it directly by typing things like "
               f"'go to the side room', 'enter the side passage', or 'take the branch passage'."
        )

    if obj == roles.get("surface"):
        cipher = spec.get("puzzles_truth", {}).get(f"{room_id}__cipher", {})
        cipher_text = cipher.get("ciphertext")
        if state["flags"].get(f"decoded_{room_id}"):
            return cipher.get("success_text") or guide.get("surface_lead") or f"The {obj} already gave up its message."
        return (
            f"On the {obj} you can make out an encoded line: '{cipher_text}'. It looks deliberate, not decorative. "
            f"Decoding it should tell you what to do next."
        )

    if obj == roles.get("info_source"):
        if state["flags"].get(f"riddle_{room_id}_solved"):
            solved = spec.get("puzzles_truth", {}).get(f"{room_id}__riddle", {})
            return solved.get("success_text") or guide.get("info_lead") or f"The {obj} has already pointed you in the right direction."
        return f"The {obj} presents a riddle. Solving it should sharpen your sense of what in this room matters most."

    if obj == roles.get("container"):
        found_here = [
            k for k, v in state["flags"].items()
            if v and k.startswith("found_")
        ]
        if found_here:
            return f"The {obj} has already been searched and yielded something important."
        if not state["flags"].get(f"mechanism_{room_id}_solved"):
            mech = roles.get("mechanic")
            if mech:
                return f"The {obj} looks promising, but some hidden catch still seems active. Something about the {mech} may have to change first."
        return guide.get("container_lead") or f"The {obj} looks like the best place to search for a useful item."

    if obj == roles.get("mechanic"):
        if not state["flags"].get(f"decoded_{room_id}"):
            return f"The {obj} feels important, but without decoding the writing on the {roles.get('surface')} you are mostly guessing."
        if state["flags"].get(f"mechanism_{room_id}_solved"):
            return f"The {obj} has already been set correctly. Whatever it controlled should now affect the {roles.get('container')}."
        return f"The {obj} now feels like the room's centerpiece. The decoded message likely tells you exactly how to handle it."

    if obj == roles.get("exit"):
        exits = state.get("graph", {}).get(room_id, [])
        forward = next((e for e in exits if e.get("direction") == "forward"), None)
        if state["flags"].get(f"unlocked_{room_id}"):
            if forward and (forward.get("requires_items") or []):
                needed = ", ".join(forward.get("requires_items") or [])
                if any(it not in state["inventory"] for it in (forward.get("requires_items") or [])):
                    side_obj = roles.get("branch_entrance")
                    if side_obj:
                        return (
                            f"The {obj} itself is unlocked, but the route beyond still lacks {needed}. "
                            f"The missing piece is likely through the {side_obj}."
                        )
                    return f"The {obj} is unlocked, but the path beyond still lacks {needed}. That missing piece likely comes from a side room."
            return f"The {obj} is unlocked. You should be able to head onward from here."
        return guide.get("exit_lead") or f"The {obj} is clearly the way onward, but it will not open yet."

    return (
        f"Looking over the {obj} helps a little, but the strongest leads still point to the "
        f"{roles.get('surface')} and {roles.get('container')}."
    )


# ---------- door unlock (engine-owned) ----------

def engine_try_unlock_door(state, room_id: str, user_text: str):
    t = _wordish(user_text)
    # Allow different kinds of exits (not just literal "door")
    if not any(w in t for w in ["door", "exit", "hatch", "gate"]):
        return None
    if not any(w in t for w in ["unlock", "open", "use", "key", "turn"]):
        return None

    needed = f"key_{room_id}"
    if needed in state["inventory"]:
        state["flags"][f"unlocked_{room_id}"] = True
        return True, "The key turns—*click*. The way out is now unlocked."
    return False, "You try the exit, but you don’t have the right key yet."


# ---------- movement (engine-owned) ----------

def wants_room_exit(text: str) -> bool:
    t = _wordish(text)
    return any(kw in t for kw in [
        "door", "exit", "leave", "go through", "through the door", "get out", "out of here",
        "enter", "step through", "walk through", "branch", "side room", "side passage"
    ])

def wants_go_back(text: str) -> bool:
    t = _wordish(text)
    strong = ["go back", "head back", "turn back", "return to previous room", "return to the previous room"]
    if any(kw in t for kw in strong):
        return True
    return t in {"back", "return", "previous", "prev"}

def wants_side_room(text: str) -> bool:
    t = _wordish(text)
    return any(kw in t for kw in [
        "branch", "side room", "side passage", "side door", "detour", "optional room"
    ])

def _edge_requirements_met(state, edge):
    req = edge.get("requires_flags") or {}
    for k, v in req.items():
        if state["flags"].get(k) != v:
            return False, "You try the exit, but it’s still blocked."

    req_items = edge.get("requires_items") or []
    missing = [it for it in req_items if it not in state["inventory"]]
    if missing:
        missing_txt = ", ".join(missing)
        return False, f"This route is still missing {missing_txt}. You likely need to recover it from a branch or from a clue you have not acted on yet."

    return True, None

def _side_text_hint(text: str) -> bool:
    t = _wordish(text)
    return any(kw in t for kw in [
        "branch", "side room", "side passage", "hidden passage",
        "passage on the side", "alcove", "niche", "offshoot", "detour"
    ])


def _forward_text_hint(text: str) -> bool:
    t = _wordish(text)
    return any(kw in t for kw in [
        "forward", "next room", "continue", "ahead", "through the door",
        "go through", "leave the room", "exit", "go onward"
    ])


def _back_text_hint(text: str) -> bool:
    t = _wordish(text)
    return any(kw in t for kw in [
        "go back", "back", "return", "previous room", "head back", "turn back"
    ])

def try_move(state, user_text: str):
    room = state["room"]
    edges = state["graph"].get(room, [])
    if not edges:
        return None, None, None

    if not wants_room_exit(user_text):
        return None, None, None

    going_back = wants_go_back(user_text)
    going_side = wants_side_room(user_text)

    edge = None
    if going_side:
        for e in edges:
            if e.get("direction") == "side":
                edge = e
                break
        if edge is None:
            return False, "There doesn’t seem to be a side passage to take here.", None
    elif going_back:
        for e in edges:
            if e.get("direction") == "back":
                edge = e
                break
        if edge is None and edges:
            edge = edges[0]
    else:
        for e in edges:
            if e.get("direction") != "back":
                edge = e
                break
        if edge is None and edges:
            edge = edges[0]

    ok, fail_msg = _edge_requirements_met(state, edge)
    if not ok:
        return False, fail_msg, None

    to_room = edge["to"]

    if to_room == state["exit_room"]:
        return True, "You push through and feel open air—freedom.", to_room

    if edge.get("direction") == "back":
        return True, "You retrace your steps back into the previous room.", to_room
    if edge.get("direction") == "side":
        return True, "You slip into a side room branching off from here.", to_room

    return True, "You pass through into the next room.", to_room


# ---------- ambient inspect (engine-owned) ----------

INSPECT_VERBS = {"look", "examine", "inspect", "read", "observe", "view", "study"}

def detect_inspect_object(spec, user_text: str) -> str | None:
    t = _wordish(user_text)
    words = set(t.split())
    if not (words & INSPECT_VERBS):
        return None

    room_id = spec["room_id"]
    objs = spec["game_view"]["rooms"][room_id]["objects"]

    # 1) exact phrase match first (your current behavior)
    objs_sorted = sorted(objs, key=lambda s: len(s), reverse=True)
    for o in objs_sorted:
        if _wordish(o) in t:
            return o

    # 2) fallback: keyword overlap (so "note" matches "torn scrap note")
    stop = {"the","a","an","to","of","and","in","on","at","with","from","my","your"}
    best = None
    best_score = 0
    for o in objs:
        ow = set(_wordish(o).split()) - stop
        if not ow:
            continue
        overlap = len((words - stop) & ow)
        if overlap > best_score:
            best_score = overlap
            best = o

    # require at least 1 overlapping keyword
    if best_score >= 1:
        return best
    return None


# ---------- tools ----------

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


# ---------- tool routing (embeddings) ----------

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



DEV_MODE = os.getenv("DEV_MODE", "0") == "1"

def dev_parse_command(text: str):
    t = text.strip()
    if not t.startswith(":"):
        return None
    parts = t[1:].strip().split()
    if not parts:
        return ("help", None)
    cmd = parts[0].lower()
    arg = " ".join(parts[1:]).strip() if len(parts) > 1 else None
    return (cmd, arg)

def dev_handle_command(state, arg_cmd, get_room_spec_fn, ensure_graph_fn, graph_len=4):
    """
    Returns (handled:bool, message:str)
    """
    cmd, arg = arg_cmd

    if cmd in {"help", "h", "?"}:
        return True, (
            "DEV commands:\n"
            "  :rooms            list rooms\n"
            "  :goto N|room_id   jump to room (e.g. :goto 2 or :goto room_2)\n"
            "  :where            show current room + exits\n"
            "  :seed             show seed/theme\n"
            "  :state            show inventory/flags\n"
        )

    if cmd == "rooms":
        # ensure graph exists so we know how many rooms exist logically
        ensure_graph_fn(state, length=graph_len)
        rooms = sorted([k for k in state["graph"].keys() if k.startswith("room_")],
                       key=lambda x: int(x.split("_")[1]))
        made = set(state["room_cache"].keys())
        lines = []
        for r in rooms:
            mark = " (current)" if r == state["room"] else ""
            gen = " [generated]" if r in made else ""
            lines.append(f"- {r}{mark}{gen}")
        lines.append(f"- {state['exit_room']} (exit)")
        return True, "\n".join(lines)

    if cmd == "goto":
        if not arg:
            return True, "Usage: :goto 2  OR  :goto room_2"
        ensure_graph_fn(state, length=graph_len)

        target = arg.strip()
        if re.fullmatch(r"\d+", target):
            target = f"room_{int(target)}"

        if target != state["exit_room"] and target not in state["graph"]:
            return True, f"Unknown room: {target}"

        # generate room if needed (except outside)
        if target != state["exit_room"]:
            get_room_spec_fn(state, target)

        state["room"] = target

        # trigger win if outside
        if target == state["exit_room"]:
            state["flags"]["escaped"] = True
            return True, "Teleported outside. You escape!"

        return True, f"Teleported to {target}."

    if cmd == "where":
        room = state["room"]
        exits = state["graph"].get(room, [])
        if not exits:
            return True, f"You are in {room}. No exits."
        lines = [f"You are in {room}. Exits:"]
        for e in exits:
            req = e.get("requires_flags") or {}
            req_items = e.get("requires_items") or []
            req_parts = []
            if req:
                req_parts.append(f"flags={req}")
            if req_items:
                req_parts.append(f"items={req_items}")
            req_txt = "" if not req_parts else f" requires {'; '.join(req_parts)}"
            lines.append(f"- {e.get('direction','?')} -> {e['to']}{req_txt}")
        return True, "\n".join(lines)

    if cmd == "seed":
        return True, f"Seed={state.get('seed')} theme_id={state.get('theme_id')}"

    if cmd == "state":
        inv = ", ".join(state["inventory"]) if state["inventory"] else "(empty)"
        # show only true flags to avoid spam
        true_flags = [k for k,v in state["flags"].items() if v]
        tf = ", ".join(true_flags) if true_flags else "(none true)"
        return True, f"Room={state['room']}\nInventory={inv}\nTrue flags={tf}"

    return True, f"Unknown dev command: :{cmd} (try :help)"



def try_move_from_intent(state, intent_obj):
    room = state["room"]
    edges = state["graph"].get(room, [])
    if not edges:
        return None, None, None

    if not intent_obj or intent_obj.get("type") != "move":
        return None, None, None

    direction = (intent_obj.get("direction") or "").strip().lower()
    move_obj = _wordish(intent_obj.get("object") or "")

    chosen = None

    # Robust side-route detection:
    # if the parser explicitly says side, or the move target text clearly refers
    # to the side route, prefer the side edge.
    if direction == "side" or any(kw in move_obj for kw in [
        "branch", "side room", "side passage", "hidden passage", "alcove", "niche", "offshoot", "detour"
    ]):
        for e in edges:
            if e.get("direction") == "side":
                chosen = e
                break
        if chosen is None:
            return False, "There doesn’t seem to be a side passage to take here.", None

    elif direction in {"back", "previous", "return"}:
        for e in edges:
            if e.get("direction") == "back":
                chosen = e
                break

    elif direction in {"forward", "next", "ahead", "out", "exit"}:
        for e in edges:
            if e.get("direction") == "forward":
                chosen = e
                break

    if chosen is None and edges:
        # safer fallback: prefer forward over back, but only if no side intent survived parsing
        for e in edges:
            if e.get("direction") == "forward":
                chosen = e
                break
        if chosen is None:
            chosen = edges[0]

    ok, fail_msg = _edge_requirements_met(state, chosen)
    if not ok:
        if chosen.get("direction") == "forward":
            side_edge = next((e for e in edges if e.get("direction") == "side"), None)
            if side_edge is not None and side_edge.get("requires_flags", {}) == {} or state["flags"].get(f"unlocked_{room}", False):
                return False, (
                    fail_msg + " There is also a side passage here you can enter directly."
                ), None
        return False, fail_msg, None

    to_room = chosen["to"]

    if to_room == state["exit_room"]:
        return True, "You push through and feel open air—freedom.", to_room

    if chosen.get("direction") == "back":
        return True, "You retrace your steps back into the previous room.", to_room

    if chosen.get("direction") == "side":
        return True, "You enter the side passage and step into a branch room.", to_room

    return True, "You pass through into the next room.", to_room