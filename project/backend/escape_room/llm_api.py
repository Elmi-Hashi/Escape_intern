import json
import re
from .config import client, MODEL


def _clean_item_ids(text: str) -> str:
    """Replace raw item IDs like key_room_0 with just the base name (key)."""
    return re.sub(r"\b(\w+?)_room_\d+(_branch)?\b", lambda m: m.group(1), text or "")
from .prompts import (
    JUDGE_PROMPT, NARRATOR_PROMPT, TOOL_SELECTOR_PROMPT,
    STORY_DESIGNER_PROMPT, ROOM_DESIGNER_PROMPT, INTENT_PROMPT
)
from .util import to_jsonable, safe_json_parse, build_narrator_state


def call_judge(state, scoped_view, scoped_truth, user_input, tool_ctx=None):
    """
    Judge decides puzzle correctness and outputs a JSON patch + optional award_item.
    scoped_view: the room-scoped GAME_VIEW for the current room
    scoped_truth: the PUZZLE_TRUTH for the current room
    tool_ctx: optional {tool_station_object, tool_used, tool_args, tool_output}
    """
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


def call_intent_parser(state, scoped_view, user_text):
    payload = {
        "CURRENT_ROOM": scoped_view.get("current_room"),
        "EXITS": scoped_view.get("exits", []),
        "ROOM_OBJECTS": (scoped_view.get("room") or {}).get("objects", []),
        "USER_TEXT": user_text,
    }
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": INTENT_PROMPT},
            {"role": "user", "content": json.dumps(to_jsonable(payload))}
        ],
        temperature=0.0,
        max_tokens=250,
    )
    return safe_json_parse(resp.choices[0].message.content)


def call_narrator(state, scoped_view, user_input, judge_result, engine_event_text=""):
    payload = {
        "GAME_VIEW": scoped_view,
        "CURRENT_STATE": build_narrator_state(state),
        "PLAYER_ACTION": user_input,
        "JUDGE_RESULT": {
            "verdict": judge_result.get("verdict"),
            "gm_result_text": _clean_item_ids(judge_result.get("gm_result_text", ""))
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


def call_story_designer(*, seed: int, room_count: int, exit_room_id: str = "outside") -> dict:
    """Generate a story blueprint with freeform setting and per-room intentions."""
    payload = {
        "SEED": seed,
        "ROOM_COUNT": room_count,
        "EXIT_ROOM_ID": exit_room_id,
    }
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": STORY_DESIGNER_PROMPT},
            {"role": "user", "content": json.dumps(to_jsonable(payload))}
        ],
        temperature=0.7,
        max_tokens=900
    )
    return safe_json_parse(resp.choices[0].message.content)


def call_room_designer(
    *,
    story: dict,
    room_id: str,
    subarea_name: str,
    purpose: str,
    constraint: str,
    signature_mechanic: str,
    min_items: int = 6,
    max_items: int = 9,
) -> dict:
    """Generate a structured RoomModel (items + role_tags + affordances)."""
    payload = {
        "SETTING": story.get("setting") or story.get("theme") or "",
        "PREMISE": story.get("premise") or "",
        "GOAL": story.get("goal") or "",
        "ROOM_ID": room_id,
        "SUBAREA_NAME": subarea_name,
        "PURPOSE": purpose,
        "CONSTRAINT": constraint,
        "SIGNATURE_MECHANIC": signature_mechanic,
        "MIN_ITEMS": min_items,
        "MAX_ITEMS": max_items,
    }
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": ROOM_DESIGNER_PROMPT},
            {"role": "user", "content": json.dumps(to_jsonable(payload))}
        ],
        temperature=0.7,
        max_tokens=900
    )
    return safe_json_parse(resp.choices[0].message.content)