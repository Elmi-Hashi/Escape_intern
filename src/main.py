# src/main.py
import json
from datetime import datetime, timezone
from pathlib import Path

from game.content import GAME_VIEW
from game.state import default_state
from game.engine import available_targets, apply_engine_result
from game.llm import call_judge, call_narrator

LOG_FILE = Path("logs/game_log.json")

def log_turn(entry):
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    if LOG_FILE.exists():
        data = json.loads(LOG_FILE.read_text(encoding="utf-8"))
    else:
        data = {"meta": {"created_at": datetime.now(timezone.utc).isoformat()}, "turns": []}
    data["turns"].append(entry)
    LOG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")

def main():
    state = default_state()

    print("=== ESCAPE ROOM (Judge + Narrator + Engine) ===")
    print("Type 'quit' to exit.\n")
    print(GAME_VIEW["rooms"][state["room"]]["description"])

    while True:
        user_text = input("\nYou: ").strip()
        if user_text.lower() in {"quit", "exit"}:
            break

        state["turn"] += 1

        # 1) compute allowed targets for the judge (prevents wrong-room actions)
        avail = available_targets(state)

        # 2) Judge -> intent (NO patches)
        judge = call_judge(state, user_text, avail)

        # 3) Engine applies deterministically (idempotent + safe)
        engine_result = apply_engine_result(state, judge)

        # 4) Narrator gets consistent state + engine_result
        narr = call_narrator(state, user_text, engine_result)

        # Output
        narration = narr.get("narration") or ""
        if narration:
            print("\nGame:", narration)

        print("\nResult:", engine_result.get("gm_result_text", "Nothing happens."))

        opts = narr.get("options") or []
        if opts:
            print("\nSuggested actions:")
            for i, o in enumerate(opts[:6], 1):
                print(f"  {i}. {o}")

        # Log
        log_turn({
            "turn": state["turn"],
            "player_input": user_text,
            "available_targets": avail,
            "judge": judge,
            "engine_result": engine_result,
            "narrator": narr,
            "state": state,
        })

        # Win condition
        if state.get("won"):
            print("\n🎉 You escape!")
            break

if __name__ == "__main__":
    main()
