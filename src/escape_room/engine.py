import re, math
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


# ---------- door unlock (engine-owned) ----------

def engine_try_unlock_door(state, room_id: str, user_text: str):
    t = _wordish(user_text)
    if "door" not in t:
        return None
    if not any(w in t for w in ["unlock", "open", "use", "key", "turn"]):
        return None

    needed = f"key_{room_id}"
    if needed in state["inventory"]:
        state["flags"][f"unlocked_{room_id}"] = True
        return True, "The key turns—*click*. The door is now unlocked."
    return False, "You tug at the door, but you don’t have the right key yet."


# ---------- movement (engine-owned) ----------

def wants_room_exit(text: str) -> bool:
    t = _wordish(text)
    if "door" in t:
        return True
    if "exit" in t or "leave" in t:
        return True
    if "out of here" in t or "get out" in t or "go through" in t:
        return True
    return False

def try_move(state, user_text: str):
    room = state["room"]
    edges = state["graph"].get(room, [])
    if not edges:
        return None, None
    if not wants_room_exit(user_text):
        return None, None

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


# ---------- ambient inspect (engine-owned) ----------

INSPECT_VERBS = {"look", "examine", "inspect", "read", "observe", "view", "study"}

def detect_inspect_object(spec, user_text: str) -> str | None:
    t = _wordish(user_text)
    words = set(t.split())
    if not (words & INSPECT_VERBS):
        return None

    room_id = spec["room_id"]
    objs = spec["game_view"]["rooms"][room_id]["objects"]
    objs_sorted = sorted(objs, key=lambda s: len(s), reverse=True)
    for o in objs_sorted:
        if _wordish(o) in t:
            return o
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