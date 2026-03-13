from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional
from uuid import uuid4

import re

from fastapi import FastAPI


def _clean_item_name(name: str) -> str:
    """key_room_0 → 'key', route_token_room_1 → 'route token'"""
    return re.sub(r"_room_\d+(_branch)?", "", name).replace("_", " ").strip()
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from escape_room.util import default_state, apply_patch, to_jsonable, log_turn
from escape_room.config import MCP_SERVER_URL, MCP_IMAGE_ENABLED
from escape_room.image_client import ImageMCPClient
from escape_room.procgen import (
    init_story_once,
    ensure_run_graph,
    pregenerate_all_rooms,
    get_room_spec,
    build_room_scoped_payload,
)
from escape_room.intent import interpret_intent
from escape_room.llm_api import call_judge, call_narrator, call_tool_selector, call_intent_parser
from escape_room.engine import (
    DEV_MODE,
    dev_parse_command,
    dev_handle_command,
    engine_try_unlock_door,
    try_move_from_intent,
    detect_inspect_object,
    tool_stations_in_current_room,
    build_tool_candidates_from_stations,
    retrieve_top_k_tool_candidates,
    station_allows_tool,
    apply_autofill_for_known_tool_puzzles,
    run_tool,
    validate_patch,
    award_item_to_state,
)

ROOM_COUNT = 2
SESSIONS: Dict[str, Dict[str, Any]] = {}
# Keys: "room:{session_id}:{room_id}" and "item:{session_id}:{item_name}"
IMAGE_CACHE: Dict[str, dict] = {}

app = FastAPI(title="Escape Room Server")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class StartIn(BaseModel):
    session_id: Optional[str] = None


class TurnIn(BaseModel):
    session_id: Optional[str] = None
    player_text: str


class GameOut(BaseModel):
    session_id: str
    narration: str
    options: List[str]
    judge: dict
    state: dict
    escaped: bool
    ui: dict


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/debug/image-cache")
def debug_image_cache():
    return {
        k: {
            "status": v.get("status"),
            "error": v.get("error"),
            "has_image": bool(v.get("image_data")),
        }
        for k, v in IMAGE_CACHE.items()
    }


# ──────────────────────────────────────────────
# Image generation background tasks + endpoints
# ──────────────────────────────────────────────

async def _gen_room_image(session_id: str, room_id: str, description: str, objects: list, theme: str):
    key = f"room:{session_id}:{room_id}"
    IMAGE_CACHE[key] = {"status": "pending", "image_data": None, "error": None}
    try:
        async with asyncio.timeout(150):
            async with ImageMCPClient(MCP_SERVER_URL) as client:
                result = await client.generate_room_image(
                    room_name=room_id.replace("_", " "),
                    room_description=description[:300],
                    theme=theme or "dark fantasy",
                    objects=objects[:6],
                    width=768,
                    height=512,
                )
        if result.get("error"):
            IMAGE_CACHE[key] = {"status": "error", "error": result["error"]}
        else:
            IMAGE_CACHE[key] = {"status": "ready", "image_data": result.get("image_data")}
    except BaseException as e:
        IMAGE_CACHE[key] = {"status": "error", "error": str(e)}


async def _gen_item_image(session_id: str, item_name: str, theme: str):
    key = f"item:{session_id}:{item_name}"
    IMAGE_CACHE[key] = {"status": "pending", "image_data": None, "error": None}
    try:
        async with asyncio.timeout(150):
            async with ImageMCPClient(MCP_SERVER_URL) as client:
                result = await client.generate_item_image(
                    item_name=_clean_item_name(item_name),
                    theme=theme or "dark fantasy",
                    width=256,
                    height=256,
                )
        if result.get("error"):
            IMAGE_CACHE[key] = {"status": "error", "error": result["error"]}
        else:
            IMAGE_CACHE[key] = {"status": "ready", "image_data": result.get("image_data")}
    except BaseException as e:
        IMAGE_CACHE[key] = {"status": "error", "error": str(e)}


@app.get("/room-image/{session_id}/{room_id}")
def get_room_image(session_id: str, room_id: str):
    return IMAGE_CACHE.get(f"room:{session_id}:{room_id}") or {"status": "not_started"}


@app.get("/item-image/{session_id}/{item_name}")
def get_item_image(session_id: str, item_name: str):
    return IMAGE_CACHE.get(f"item:{session_id}:{item_name}") or {"status": "not_started"}


def room_label(room_id: str) -> str:
    if room_id == "outside":
        return "Outside"
    return room_id.replace("_", " ").title()


def completed_flags(state: dict) -> List[str]:
    return sorted([k for k, v in (state.get("flags") or {}).items() if v])


def build_ui_payload(state: dict, spec: dict | None = None, scoped_view: dict | None = None) -> dict:
    if spec is None or scoped_view is None:
        spec, scoped_view, _ = build_room_scoped_payload(state)

    graph = state.get("graph") or {}
    ordered_rooms = []
    seen = set()
    for room_id in sorted(graph.keys()):
        if room_id == state.get("exit_room"):
            continue
        if room_id not in seen:
            ordered_rooms.append({"id": room_id, "label": room_label(room_id)})
            seen.add(room_id)
    if state.get("exit_room") and state["exit_room"] not in seen:
        ordered_rooms.append({"id": state["exit_room"], "label": room_label(state["exit_room"])})

    connections = []
    for from_room, edges in graph.items():
        if from_room == state.get("exit_room"):
            continue
        for edge in edges:
            to_room = edge.get("to")
            if not to_room:
                continue
            connections.append(
                {
                    "from": from_room,
                    "to": to_room,
                    "direction": edge.get("direction"),
                    "requires_flags": edge.get("requires_flags") or {},
                    "requires_items": edge.get("requires_items") or [],
                }
            )

    room_objects = (scoped_view.get("room") or {}).get("objects") or []
    exits = scoped_view.get("exits") or []
    suggestions: List[str] = []
    if room_objects:
        suggestions.append(f"inspect {room_objects[0]}")
    if len(room_objects) > 1:
        suggestions.append(f"inspect {room_objects[1]}")
    if any((e.get("direction") == "forward") for e in exits):
        suggestions.append("go forward")
    if any((e.get("direction") == "side") for e in exits):
        suggestions.append("enter side room")
    if any((e.get("direction") == "back") for e in exits):
        suggestions.append("go back")
    for item in state.get("inventory") or []:
        suggestions.append(f"use {item}")
        break

    deduped = []
    for s in suggestions:
        if s not in deduped:
            deduped.append(s)

    return {
        "map": {"rooms": ordered_rooms, "connections": connections},
        "room_description": (scoped_view.get("room") or {}).get("description", ""),
        "room_objects": room_objects,
        "completed": completed_flags(state),
        "visited_rooms": sorted(list(state.get("visited_rooms") or [])),
        "suggestions": deduped[:6],
    }


def build_opening_text(state: dict) -> str:
    spec, scoped_view, _ = build_room_scoped_payload(state)
    room_desc = (scoped_view.get("room") or {}).get("description", "")
    parts = []
    if state.get("run_title"):
        parts.append(state["run_title"])
    if state.get("run_premise"):
        parts.append(state["run_premise"])
    if state.get("run_goal"):
        parts.append(state["run_goal"])
    if room_desc:
        parts.append(room_desc)
    return "\n\n".join(parts)


def compose_terminal_narration(
    *,
    room_description: str | None = None,
    game_text: str | None = None,
    result_text: str | None = None,
    dev_text: str | None = None,
    escaped: bool = False,
) -> str:
    parts: List[str] = []
    if dev_text:
        parts.append(f"[DEV] {dev_text}")
    if room_description:
        parts.append(room_description)
    if game_text:
        parts.append(f"Game: {game_text}")
    if result_text and result_text != game_text:
        parts.append(f"Result: {result_text}")
    if escaped:
        parts.append("🎉 You escape!")
    return "\n\n".join([p for p in parts if p])


def init_session() -> dict:
    state = default_state()
    init_story_once(state, room_count=ROOM_COUNT)
    ensure_run_graph(state, length=ROOM_COUNT)
    pregenerate_all_rooms(state, room_count=ROOM_COUNT)
    state.setdefault("visited_rooms", set()).add(state["room"])
    spec, scoped_view, _ = build_room_scoped_payload(state)
    state["opening_text"] = build_opening_text(state)
    state["ui"] = build_ui_payload(state, spec, scoped_view)
    return state


def get_or_create_session(session_id: Optional[str]) -> tuple[str, dict]:
    sid = session_id or f"player-{uuid4().hex[:10]}"
    if sid not in SESSIONS:
        SESSIONS[sid] = init_session()
    return sid, SESSIONS[sid]


@app.post("/start", response_model=GameOut)
async def start(payload: StartIn):
    session_id, state = get_or_create_session(payload.session_id)
    spec, scoped_view, _ = build_room_scoped_payload(state)
    ui = build_ui_payload(state, spec, scoped_view)
    state["ui"] = ui
    SESSIONS[session_id] = state

    # Pre-generate images for ALL rooms and ALL items before gameplay begins.
    # All tasks fire in parallel so /start returns immediately.
    if MCP_IMAGE_ENABLED:
        theme = state.get("run_setting") or "dark fantasy"
        for room_id in [r for r in state.get("graph", {}) if r != state.get("exit_room")]:
            room_spec = state.get("room_cache", {}).get(room_id, {})
            room_view = room_spec.get("game_view", {}).get("rooms", {}).get(room_id, {})
            desc = room_view.get("description", "")
            objs = room_view.get("objects", [])
            asyncio.create_task(_gen_room_image(session_id, room_id, desc, objs, theme))
        for item_name in state.get("items_catalog", []):
            asyncio.create_task(_gen_item_image(session_id, item_name, theme))

    return GameOut(
        session_id=session_id,
        narration=state.get("opening_text") or ui["room_description"],
        options=ui["suggestions"],
        judge={},
        state=to_jsonable(state),
        escaped=bool(state.get("flags", {}).get("escaped")),
        ui=to_jsonable(ui),
    )


def _norm_answer_text(text: str) -> str:
    text = (text or "").strip().lower()

    prefixes = [
        "the answer is ",
        "answer is ",
        "my answer is ",
        "the answer's ",
        "answer ",
        "it's ",
        "it is ",
    ]
    for prefix in prefixes:
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
            break

    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _room_objects(spec: dict) -> list[str]:
    room_id = spec.get("room_id")
    return list(((spec.get("game_view") or {}).get("rooms", {}).get(room_id, {}).get("objects", [])) or [])


def _match_room_object_local(spec: dict, text: str) -> str | None:
    t = _norm_answer_text(text)
    objs = sorted(_room_objects(spec), key=lambda s: len(s), reverse=True)
    for o in objs:
        if _norm_answer_text(o) in t:
            return o
    words = set(t.split())
    stop = {"the", "a", "an", "to", "of", "and", "in", "on", "at", "with", "from", "my", "your"}
    best = None
    best_score = 0
    for o in objs:
        ow = set(_norm_answer_text(o).split()) - stop
        score = len((words - stop) & ow)
        if score > best_score:
            best = o
            best_score = score
    return best if best_score >= 1 else None


def try_resolve_intro_answer(spec: dict, state: dict, user_text: str) -> dict | None:
    room_id = state["room"]
    pid = f"{room_id}__intro"
    puzzle = (spec.get("puzzles_truth") or {}).get(pid)
    if not puzzle or puzzle.get("type") not in {"answer_match", "pattern_match"}:
        return None

    guess = _norm_answer_text(user_text)
    if not guess:
        return None

    accepted = {
        _norm_answer_text(ans)
        for ans in (puzzle.get("answers") or [])
        if isinstance(ans, str) and ans.strip()
    }
    if not accepted:
        return None

    if guess in accepted:
        return {
            "verdict": "correct",
            "gm_result_text": puzzle.get("success_text") or "That answer fits.",
            "state_update": puzzle.get("on_success_patch") or {},
            "award_item": puzzle.get("award_item"),
            "reason_private": f"Deterministic intro answer match for {pid}.",
            "needs_tool": False,
        }

    prefixes = ("answer", "it is", "it's", "the answer")
    if any(guess.startswith(p) for p in prefixes) or len(guess.split()) <= 3:
        return {
            "verdict": "incorrect",
            "gm_result_text": puzzle.get("fail_text") or "That doesn't fit.",
            "state_update": {},
            "award_item": None,
            "reason_private": f"Deterministic intro answer mismatch for {pid}.",
            "needs_tool": False,
        }
    return None


def _text_has_any(text: str, options: list[str]) -> bool:
    t = _norm_answer_text(text)
    return any(opt in t for opt in options)




def try_resolve_tool_step(spec: dict, state: dict, obj: str, tool: str, tool_output: dict) -> dict | None:
    room_id = state["room"]
    puzzle = (spec.get("puzzles_truth") or {}).get(f"{room_id}__cipher")
    if not puzzle or puzzle.get("type") != "tool_required":
        return None
    if puzzle.get("tool") != tool or _norm_answer_text(puzzle.get("station_object", "")) != _norm_answer_text(obj):
        return None

    missing = [k for k, v in (puzzle.get("requires_flags") or {}).items() if state.get("flags", {}).get(k) != v]
    if missing:
        return {
            "verdict": "partial",
            "gm_result_text": "The encoded line is still hard to place. The clue at the room's information source should come first.",
            "state_update": {},
            "award_item": None,
            "reason_private": f"Tool used before prerequisites for {room_id} cipher.",
            "needs_tool": False,
        }

    plaintext = _norm_answer_text((tool_output or {}).get("plaintext", ""))
    expected = _norm_answer_text(puzzle.get("expects_plaintext", ""))
    if plaintext == expected:
        return {
            "verdict": "correct",
            "gm_result_text": puzzle.get("success_text") or "The writing finally makes sense.",
            "state_update": puzzle.get("on_success_patch") or {},
            "award_item": None,
            "reason_private": f"Deterministic tool success for {room_id} cipher.",
            "needs_tool": False,
        }

    return {
        "verdict": "incorrect",
        "gm_result_text": puzzle.get("fail_text") or "It still looks wrong.",
        "state_update": {},
        "award_item": None,
        "reason_private": f"Deterministic tool mismatch for {room_id} cipher.",
        "needs_tool": False,
    }
def try_resolve_manual_room_step(spec: dict, state: dict, user_text: str, action: dict) -> dict | None:
    room_id = state["room"]
    puzzles_truth = spec.get("puzzles_truth") or {}
    guessed_obj = action.get("object") or action.get("target") or _match_room_object_local(spec, user_text)
    guessed_obj = guessed_obj or ""
    text_norm = _norm_answer_text(user_text)

    mechanic = puzzles_truth.get(f"{room_id}__mechanic")
    if mechanic and guessed_obj and _norm_answer_text(mechanic.get("requires_object", "")) == _norm_answer_text(guessed_obj):
        missing = [k for k, v in (mechanic.get("requires_flags") or {}).items() if state.get("flags", {}).get(k) != v]
        if any(v in text_norm for v in mechanic.get("verbs", [])) or action.get("type") in {"interact", "inspect"}:
            if missing:
                return {
                    "verdict": "partial",
                    "gm_result_text": mechanic.get("fail_text") or "The mechanism resists random tinkering.",
                    "state_update": {},
                    "award_item": None,
                    "reason_private": f"Mechanic attempted before prerequisites for {room_id}.",
                    "needs_tool": False,
                }
            return {
                "verdict": "correct",
                "gm_result_text": mechanic.get("success_text") or "Something shifts nearby.",
                "state_update": mechanic.get("on_success_patch") or {},
                "award_item": mechanic.get("award_item"),
                "reason_private": f"Deterministic mechanic interaction for {room_id}.",
                "needs_tool": False,
            }

    cache = puzzles_truth.get(f"{room_id}__cache")
    if cache and guessed_obj and _norm_answer_text(cache.get("requires_object", "")) == _norm_answer_text(guessed_obj):
        if _text_has_any(user_text, ["search", "open", "look in", "inspect", "check", "examine"]):
            missing = [k for k, v in (cache.get("requires_flags") or {}).items() if state.get("flags", {}).get(k) != v]
            if missing:
                return {
                    "verdict": "partial",
                    "gm_result_text": cache.get("fail_text") or "You don't find anything new.",
                    "state_update": {},
                    "award_item": None,
                    "reason_private": f"Cache attempted before prerequisites for {room_id}.",
                    "needs_tool": False,
                }
            once_flag = cache.get("once_flag")
            if once_flag and state.get("flags", {}).get(once_flag):
                return {
                    "verdict": "partial",
                    "gm_result_text": "You've already taken the important item from there.",
                    "state_update": {},
                    "award_item": None,
                    "reason_private": f"Cache already collected for {room_id}.",
                    "needs_tool": False,
                }
            return {
                "verdict": "correct",
                "gm_result_text": cache.get("success_text") or "You find something hidden inside.",
                "state_update": cache.get("on_success_patch") or {},
                "award_item": cache.get("reveal_item") or cache.get("award_item"),
                "reason_private": f"Deterministic cache reveal for {room_id}.",
                "needs_tool": False,
            }

    return None


@app.post("/turn", response_model=GameOut)
def turn(payload: TurnIn):
    session_id, state = get_or_create_session(payload.session_id)
    original_text = payload.player_text.strip()
    user_text = original_text

    judge: dict[str, Any] = {}
    narr: dict[str, Any] = {}
    final_narration = ""

    # Match main.py: dev commands are handled before turn increment and before any LLM work.
    if DEV_MODE:
        parsed = dev_parse_command(user_text)
        if parsed:
            handled, msg = dev_handle_command(
                state,
                parsed,
                get_room_spec_fn=get_room_spec,
                ensure_graph_fn=ensure_run_graph,
                graph_len=ROOM_COUNT,
            )
            if handled:
                state.setdefault("visited_rooms", set()).add(state["room"])

                if state["room"] != state["exit_room"]:
                    spec, scoped_view, _ = build_room_scoped_payload(state)
                    room_desc = (scoped_view.get("room") or {}).get("description", "")
                    final_narration = compose_terminal_narration(dev_text=msg, room_description=room_desc)
                    ui = build_ui_payload(state, spec, scoped_view)
                else:
                    final_narration = compose_terminal_narration(dev_text=msg, escaped=bool(state["flags"].get("escaped")))
                    ui = {
                        "map": {"rooms": [{"id": state["exit_room"], "label": room_label(state["exit_room"])}], "connections": []},
                        "room_description": "",
                        "room_objects": [],
                        "completed": completed_flags(state),
                        "visited_rooms": sorted(list(state.get("visited_rooms") or [])),
                        "suggestions": [],
                    }

                state["ui"] = ui
                SESSIONS[session_id] = state
                return GameOut(
                    session_id=session_id,
                    narration=final_narration,
                    options=(ui.get("suggestions") or [])[:6],
                    judge={},
                    state=to_jsonable(state),
                    escaped=bool(state.get("flags", {}).get("escaped")),
                    ui=to_jsonable(ui),
                )

    # Match main.py: turn increments only for real gameplay turns.
    state["turn"] += 1

    spec, scoped_view, scoped_truth = build_room_scoped_payload(state)

    intent_json = call_intent_parser(state, scoped_view, user_text)
    action = interpret_intent(intent_json)

    # Match main.py normalization before engine handling.
    if action["type"] == "move":
        if action.get("direction") == "forward":
            user_text = "go forward"
        elif action.get("direction") == "back":
            user_text = "go back"
    elif action["type"] == "inspect":
        obj = action.get("object")
        if obj:
            user_text = f"inspect {obj}"
    elif action["type"] == "interact":
        obj = action.get("object")
        if obj:
            user_text = f"interact with {obj}"
    elif action["type"] == "use":
        item = action.get("item")
        target = action.get("target")
        if item and target:
            user_text = f"use {item} on {target}"

    spec, scoped_view, scoped_truth = build_room_scoped_payload(state)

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
        spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
        narr = call_narrator(state, scoped_view, user_text, judge, engine_event_text=msg)
        final_narration = compose_terminal_narration(
            game_text=narr.get("narration"),
            result_text=judge.get("gm_result_text"),
        )
    else:
        moved, move_text, to_room = try_move_from_intent(state, action)

        if moved is True:
            from_room = state["room"]
            state["room"] = to_room
            state["current_room"] = to_room
            state.setdefault("visited_rooms", set()).add(to_room)

            if to_room == state["exit_room"]:
                state["flags"]["escaped"] = True
                judge = {
                    "verdict": "correct",
                    "gm_result_text": move_text,
                    "state_update": {},
                    "award_item": None,
                    "reason_private": f"Engine movement applied from {from_room} to {to_room}.",
                    "needs_tool": False,
                }
                narr = {"narration": move_text, "options": []}
                final_narration = compose_terminal_narration(
                    game_text=move_text,
                    result_text=move_text,
                    escaped=True,
                )
            else:
                spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
                judge = {
                    "verdict": "partial",
                    "gm_result_text": move_text,
                    "state_update": {},
                    "award_item": None,
                    "reason_private": f"Engine movement applied from {from_room} to {to_room}.",
                    "needs_tool": False,
                }
                narr = call_narrator(state, scoped_view, user_text, judge, engine_event_text=move_text)
                room_desc = (scoped_view.get("room") or {}).get("description", "")
                final_narration = compose_terminal_narration(
                    room_description=room_desc,
                    game_text=narr.get("narration"),
                    result_text=judge.get("gm_result_text"),
                )

        elif moved is False:
            judge = {
                "verdict": "incorrect",
                "gm_result_text": move_text,
                "state_update": {},
                "award_item": None,
                "reason_private": "Engine movement blocked.",
                "needs_tool": False,
            }
            narr = call_narrator(state, scoped_view, user_text, judge, engine_event_text=move_text)
            final_narration = compose_terminal_narration(
                game_text=narr.get("narration"),
                result_text=judge.get("gm_result_text"),
            )

        else:
            deterministic = None
            if action.get("type") == "answer" or user_text.strip().lower().startswith(("answer", "the answer", "it is", "it's")):
                answer_text = action.get("answer_value") or user_text
                deterministic = try_resolve_intro_answer(spec, state, answer_text)

            if deterministic is None:
                deterministic = try_resolve_manual_room_step(spec, state, user_text, action)

            if deterministic is not None:
                judge = deterministic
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
                    judge = {**judge, "verdict": "invalid", "gm_result_text": judge.get("gm_result_text") or "That doesn't seem to work.", "reason_private": f"Deterministic state update rejected: {e}"}
                spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
                narr = call_narrator(state, scoped_view, user_text, judge)
            else:
                inspected_obj = detect_inspect_object(spec, user_text)
                if inspected_obj is not None:
                    judge = {
                        "verdict": "partial",
                        "gm_result_text": f"You take a closer look at the {inspected_obj}.",
                        "state_update": {},
                        "award_item": None,
                        "reason_private": "Engine ambient inspect.",
                        "needs_tool": False,
                    }
                    narr = call_narrator(
                        state,
                        scoped_view,
                        user_text,
                        judge,
                        engine_event_text=f"Player inspects: {inspected_obj}",
                    )
                else:
                    judge = call_judge(state, scoped_view, scoped_truth, user_text)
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
                            "needs_tool": False,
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
                                "needs_tool": False,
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
                                    "needs_tool": False,
                                }
                            else:
                                tool_args = selection.get("args") or {}
                                tool_args = apply_autofill_for_known_tool_puzzles(spec, obj, tool, tool_args)
                                tool_output = run_tool(tool, tool_args)
                                tool_ctx = {
                                    "tool_station_object": obj,
                                    "tool_used": tool,
                                    "tool_args": tool_args,
                                    "tool_output": tool_output,
                                }
                                judge = try_resolve_tool_step(spec, state, obj, tool, tool_output)
                                if judge is None:
                                    judge = call_judge(state, scoped_view, scoped_truth, user_text, tool_ctx=tool_ctx)
                                judge["tool_station_object"] = obj
                                judge["tool_used"] = tool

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
                    judge = {
                        **judge,
                        "verdict": "invalid",
                        "gm_result_text": judge.get("gm_result_text") or "That doesn't seem to work.",
                        "reason_private": f"Judge state update rejected: {e}",
                    }

                spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
                narr = call_narrator(state, scoped_view, user_text, judge)

            final_narration = compose_terminal_narration(
                game_text=narr.get("narration"),
                result_text=judge.get("gm_result_text"),
                escaped=bool(state.get("flags", {}).get("escaped")),
            )

    state.setdefault("visited_rooms", set()).add(state["room"])

    if not state.get("flags", {}).get("escaped"):
        spec, scoped_view, _ = build_room_scoped_payload(state)
        ui = build_ui_payload(state, spec, scoped_view)
    else:
        ui = {
            "map": {"rooms": [{"id": state["exit_room"], "label": room_label(state["exit_room"])}], "connections": []},
            "room_description": "",
            "room_objects": [],
            "completed": completed_flags(state),
            "visited_rooms": sorted(list(state.get("visited_rooms") or [])),
            "suggestions": [],
        }

    state["ui"] = ui
    SESSIONS[session_id] = state

    log_turn(
        {
            "turn": state["turn"],
            "player_input": user_text,
            "room": state["room"],
            "setting": state.get("run_setting"),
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
            },
        }
    )

    return GameOut(
        session_id=session_id,
        narration=final_narration,
        options=(narr.get("options") or ui["suggestions"] or [])[:6],
        judge={
            "verdict": judge.get("verdict"),
            "gm_result_text": judge.get("gm_result_text"),
            "award_item": judge.get("award_item"),
            "needs_tool": judge.get("needs_tool"),
            "tool_station_object": judge.get("tool_station_object"),
            "tool_used": judge.get("tool_used"),
        },
        state=to_jsonable(state),
        escaped=bool(state.get("flags", {}).get("escaped")),
        ui=to_jsonable(ui),
    )
