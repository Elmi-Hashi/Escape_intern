import json
from .config import client, MODEL
from .prompts import JUDGE_PROMPT, NARRATOR_PROMPT, TOOL_SELECTOR_PROMPT
from .util import to_jsonable, safe_json_parse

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