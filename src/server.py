from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, Dict, Any, List

from game.state import default_state
from game.engine import available_targets, apply_engine_result, EngineError
from game.llm import call_judge, call_narrator

app = FastAPI(title="Escape Room Server")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174", "http://localhost:5175"],
    allow_methods=["*"],
    allow_headers=["*"],
)

SESSIONS: Dict[str, Dict[str, Any]] = {}


class TurnIn(BaseModel):
    session_id: Optional[str] = None
    player_text: str


class TurnOut(BaseModel):
    session_id: str
    narration: str
    options: List[str]
    judge: dict
    engine_result: dict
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

    # 1) constrain judge to valid targets in the current room
    avail = available_targets(state)

    # 2) judge returns intent (no state patch)
    judge = call_judge(state, user_text, avail)

    # 3) engine applies deterministically (this mutates state safely)
    try:
        engine_result = apply_engine_result(state, judge)
    except EngineError as e:
        engine_result = {"ok": False, "gm_result_text": "Nothing changes."}
        judge = {
            "verdict": "invalid",
            "intent": judge.get("intent"),
            "target_type": judge.get("target_type"),
            "target_id": judge.get("target_id"),
            "item": judge.get("item"),
            "answer": judge.get("answer"),
            "gm_result_text": judge.get("gm_result_text", ""),
            "reason_private": f"EngineError: {str(e)}",
        }

    # 4) narrator uses the *engine_result* (consistent text) + updated state
    narr = call_narrator(state, user_text, engine_result)

    escaped = bool(state.get("won", False))

    # store back
    SESSIONS[session_id] = state

    return TurnOut(
        session_id=session_id,
        narration=str(narr.get("narration", "")),
        options=narr.get("options", []) or [],
        judge={
            "verdict": judge.get("verdict"),
            "intent": judge.get("intent"),
            "target_type": judge.get("target_type"),
            "target_id": judge.get("target_id"),
            "item": judge.get("item"),
            "answer": judge.get("answer"),
            "judge_text": judge.get("gm_result_text"),  # neutral attempt text
        },
        engine_result=engine_result,
        state=state,
        escaped=escaped
    )