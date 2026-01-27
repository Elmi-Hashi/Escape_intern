from fastapi import FastAPI
from pydantic import BaseModel
from typing import Optional, Dict, Any
import uuid

from main import (
    default_state,
    call_judge,
    call_narrator,
    validate_patch,
    apply_patch,
    award_item_to_state,
    log_turn,
)

app = FastAPI(title="Escape Room Server")

SESSIONS: Dict[str, Dict[str, Any]] = {}


class TurnIn(BaseModel):
    session_id: Optional[str] = None
    player_text: str


class TurnOut(BaseModel):
    session_id: str
    narration: str
    options: list
    judge: dict
    state: dict
    escaped: bool


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/turn", response_model=TurnOut)
def turn(payload: TurnIn):
    session_id = payload.session_id or "local-demo"

    if session_id not in SESSIONS:
        SESSIONS[session_id] = default_state()

    state = SESSIONS[session_id]
    user_text = payload.player_text.strip()

    state["turn"] += 1

    # ---- JUDGE ----
    judge = call_judge(state, user_text)

    patch = judge.get("state_update", {}) or {}
    try:
        validate_patch(patch)
        state = apply_patch(state, patch)

        award_item = judge.get("award_item")
        if award_item:
            item_patch = award_item_to_state(state, award_item)
            validate_patch(item_patch)
            state = apply_patch(state, item_patch)

    except Exception as e:
        judge = {
            "verdict": "invalid",
            "gm_result_text": "",
            "state_update": {},
            "award_item": None,
            "reason_private": str(e),
        }

    # ---- NARRATOR ----
    narr = call_narrator(state, user_text, judge)

    # ---- LOG ----
    log_turn({
        "turn": state["turn"],
        "player_input": user_text,
        "judge": judge,
        "narrator": narr,
        "state": state
    })

    escaped = bool(state["flags"].get("escaped"))

    SESSIONS[session_id] = state

    return TurnOut(
        session_id=session_id,
        narration=str(narr.get("narration", "")),
        options=narr.get("options", []) or [],
        judge={
            "verdict": judge.get("verdict"),
            "gm_result_text": judge.get("gm_result_text"),
        },
        state=state,
        escaped=escaped,
    )
