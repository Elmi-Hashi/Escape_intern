from openai import OpenAI
import os, json
from datetime import datetime, timezone

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# ----------------------------
# 1) Split "view" vs "truth"
# ----------------------------

# SAFE to show to narrator (no solutions)
GAME_VIEW = {
    "rooms": {
        "cell": {
            "description": "A small stone cell. A bed, a desk, a locked door, and a loose brick.",
            "objects": ["bed", "desk", "door", "loose brick", "note"],
        },
        "hallway": {
            "description": "A narrow torchlit hallway. A locked cabinet, a cracked painting, and a metal grate in the floor.",
            "objects": ["cabinet", "painting", "grate", "torch sconce"],
        },
    },

    "puzzles": {
        "door_lock": {
            "description": "A heavy iron door with a simple lock.",
            "hint_small": "Maybe there's a key somewhere nearby.",
            "hint_strong": "You haven't thoroughly checked the loose brick.",
        },
        "loose_brick_cache": {
            "description": "A brick that looks slightly out of place.",
            "hint_small": "Try pulling or prying it.",
            "hint_strong": "It's loose enough to remove with your fingers.",
        },

        "hallway_entry": {
            "description": "Stepping into the hallway feels risky—like something might notice.",
            "hint_small": "Look around before charging ahead.",
            "hint_strong": "Check the torch sconce and the painting first.",
        },
        "cabinet_lock": {
            "description": "A small cabinet with a simple latch and a faint symbol carved into it.",
            "hint_small": "A clue nearby might match that symbol.",
            "hint_strong": "The painting frame has the same symbol pattern.",
        },
        "painting_clue": {
            "description": "A cracked painting whose frame looks recently handled.",
            "hint_small": "The frame might hide something.",
            "hint_strong": "Try inspecting the top edge of the frame.",
        },
        "grate_requires_tool": {
            "description": "A metal grate bolted down tight.",
            "hint_small": "You'll need leverage.",
            "hint_strong": "Something in the cabinet could help.",
        },
        "phrase_riddle": {
            "description": "Faded writing on the wall: 'Speak the one thing that grows when shared.'",
            "hint_small": "Think of ideas, not objects.",
            "hint_strong": "A common answer is 'knowledge'.",
        },

        "final_escape": {
            "description": "The opening beyond the grate looks like it might lead out.",
            "hint_small": "If the grate is open, you might be able to climb down.",
            "hint_strong": "Open the grate first.",
        },

    },

    "items": [
        "rusty_key",
        "note_piece",
        "small_cabinet_key",
        "crowbar",
        "chalk",
    ],
}


# SECRET ground truth: only the Judge sees this (do NOT show to narrator / player)
PUZZLE_TRUTH = {
    "door_lock": {
        "type": "requires_item",
        "requires_items": ["rusty_key"],
        "solved_flag": "door_unlocked",
        "on_success_patch": {"flags": {"door_unlocked": True}},
        "success_text": "The rusty key grinds in the lock… *click*.",
        "fail_text": "The lock won't budge."
    },
    "loose_brick_cache": {
        "type": "reveal_item_once",
        "reveal_item": "rusty_key",
        "once_flag": "found_key",
        "on_success_patch": {
            "flags": {"found_key": True},
            # inventory patch handled in code for safety/merge
        },
        "success_text": "Behind the brick you find a rusty key.",
        "fail_text": "You find nothing else."
    },

    "hallway_entry": {
        "type": "requires_flags",
        "requires_flags": {"door_unlocked": True},
        "on_success_patch": {"room": "hallway"},
        "success_text": "You slip into the hallway beyond the cell door.",
        "fail_text": "The door still holds fast."
    },

    "painting_clue": {
        "type": "inspect_reveals_flag",
        "requires_object": "painting",
        "sets_flag": "saw_symbol_pattern",
        "on_success_patch": {"flags": {"saw_symbol_pattern": True}},
        "success_text": "You find a pattern of symbols carved along the frame.",
        "fail_text": "You don't notice anything new."
    },

    "cabinet_lock": {
        "type": "requires_flags_then_award_item",
        "requires_flags": {"saw_symbol_pattern": True},
        "award_item": "small_cabinet_key",
        "on_success_patch": {"flags": {"cabinet_opened": True}},
        "success_text": "The cabinet latch gives way after you match the symbols.",
        "fail_text": "The cabinet doesn't make sense yet."
    },

    "grate_requires_tool": {
        "type": "use_item_on_object",
        "item": "crowbar",
        "object": "grate",
        "on_success_patch": {"flags": {"grate_open": True}},
        "success_text": "With a screech of metal, the grate pops loose.",
        "fail_text": "You can't shift it by hand."
    },

     "phrase_riddle": {
        "type": "pattern_match",
        "answers": ["knowledge", "an idea", "ideas", "wisdom"],
        "on_success_patch": {"flags": {"wall_riddle_solved": True}},
        "success_text": "The air feels lighter—like something acknowledged your words.",
        "fail_text": "Nothing changes."
    },

    "final_escape": {
        "type": "requires_flags",
        "requires_flags": {"grate_open": True},
        "on_success_patch": {"flags": {"escaped": True}},
        "success_text": "Cold air rushes up from below. You climb down into freedom.",
        "fail_text": "That way isn’t open yet."
    },



}


# Which puzzles are available from which room
PUZZLE_LOCATIONS = {
    "cell": {"door_lock", "loose_brick_cache", "hallway_entry"},
    "hallway": {"painting_clue", "cabinet_lock", "grate_requires_tool", "phrase_riddle", "final_escape"},
}

def get_allowed_puzzles(room: str):
    return PUZZLE_LOCATIONS.get(room, set())

def build_room_scoped_payload(state):
    room = state["room"]
    allowed_puzzles = get_allowed_puzzles(room)

    # Only show the CURRENT room (not all rooms)
    room_view = {
        "description": GAME_VIEW["rooms"][room]["description"],
        "objects": GAME_VIEW["rooms"][room]["objects"],
    }

    # Only show puzzles available in this room
    puzzles_view = {k: v for k, v in GAME_VIEW["puzzles"].items() if k in allowed_puzzles}
    puzzles_truth = {k: v for k, v in PUZZLE_TRUTH.items() if k in allowed_puzzles}

    scoped_game_view = {
        "current_room": room,
        "room": room_view,
        "puzzles": puzzles_view,
        "items": GAME_VIEW["items"],
    }

    return scoped_game_view, puzzles_truth


# ----------------------------
# 2) Two-pass prompts
# ----------------------------

JUDGE_PROMPT = """
You are the Escape Room JUDGE. You are allowed to see the ground truth PUZZLE_TRUTH.

Hard rules:
- You will be given only the CURRENT room view and only puzzles available in that room.
- The player may ONLY interact with objects that exist in the CURRENT room's object list.
- Inventory items may be used anywhere, but ONLY on objects in the CURRENT room.
- If the action targets an object not present in the CURRENT room, verdict MUST be "invalid" and no state changes.

Your job:
- Decide whether PLAYER_ACTION correctly solves or progresses a puzzle, using PUZZLE_TRUTH + CURRENT_STATE.
- You MAY confirm success/failure in-world (clicks, reveals), but you MUST NOT reveal secret answers/codes/passwords.
- Never invent new items/rooms beyond GAME_VIEW.
- Only update state when justified by rules.

Output format (MUST be valid JSON):
{
  "verdict": "correct|incorrect|partial|invalid",
  "gm_result_text": "in-world result (NEVER reveal secret answers/codes)",
  "state_update": { ...partial state patch... },
  "award_item": "item_name_or_null",
  "reason_private": "short internal note (may include secrets; will NOT be shown to player)"
}
"""


NARRATOR_PROMPT = """
You are the Puzzle Master narrator for a text-based Escape Room game.

Hard rules:
- Stay in the game world. No out-of-world explanations.
- Do NOT reveal solutions/codes/passwords unless the player has earned it (and even then, avoid stating the secret explicitly).
- Never invent new items or rooms not listed in GAME_VIEW.
- Always be consistent with CURRENT_STATE and JUDGE_RESULT.

Output format (MUST be valid JSON):
{
  "narration": "what happens (flavor + context)",
  "options": ["3-6 suggested actions"],
  "state_update": {}
}

Note: state_update should usually be {} because the engine already applied the judge's state.
"""

# ----------------------------
# 3) State + helpers28:12


# ----------------------------

def default_state():
    return {
        "room": "cell",
        "inventory": [],
        "solved": [],
       "flags": {
            "found_note": False,
            "found_key": False,
            "door_unlocked": False,
            "hint_level": 0,
            "escaped": False,
            "saw_symbol_pattern": False,
            "cabinet_opened": False,
            "grate_open": False,
            "wall_riddle_solved": False,
        },

        "turn": 0
    }




LOG_FILE = "game_log.json"

def log_turn(entry):
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {
            "meta": {
                "created_at": datetime.now(timezone.utc).isoformat()
            },
            "turns": []
        }

    data["turns"].append(entry)

    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)



def safe_json_parse(text):
    try:
        return json.loads(text)
    except Exception:
        # If model breaks JSON, keep running rather than crashing
        return {"narration": text.strip(), "options": [], "state_update": {}}

def deep_merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            deep_merge(dst[k], v)
        else:
            dst[k] = v
    return dst

def apply_patch(state, patch):
    """
    Deep-merge dict patches; handle inventory explicitly if provided as a full list.
    """
    if not patch:
        return state

    if "inventory" in patch and isinstance(patch["inventory"], list):
        state["inventory"] = patch["inventory"]
        patch = {k: v for k, v in patch.items() if k != "inventory"}

    deep_merge(state, patch)
    return state

def validate_patch(patch):
    if not patch:
        return

    # room validity (only allow known rooms)
    if "room" in patch:
        if patch["room"] not in GAME_VIEW["rooms"]:
            raise ValueError(f"Invalid room: {patch['room']}")

    # inventory validity
    inv = patch.get("inventory")
    if inv is not None:
        for item in inv:
            if item not in GAME_VIEW["items"]:
                raise ValueError(f"Invalid item in inventory: {item}")

    # flags validity
    flags = patch.get("flags")
    if flags is not None:
        for flag in flags.keys():
            if flag not in default_state()["flags"]:
                raise ValueError(f"Invalid flag: {flag}")

def quick_object_guard(state, user_text):
    allowed_objects = set(GAME_VIEW["rooms"][state["room"]]["objects"])
    # naive substring match (good enough for small games)
    mentioned = [obj for obj in allowed_objects if obj.lower() in user_text.lower()]

    # detect mentions of objects from OTHER rooms
    other_objects = set()
    for rname, r in GAME_VIEW["rooms"].items():
        if rname != state["room"]:
            other_objects |= set(r["objects"])

    mentioned_other = [obj for obj in other_objects if obj.lower() in user_text.lower()]
    if mentioned_other and not mentioned:
        return {
            "verdict": "invalid",
            "gm_result_text": "You can’t reach that from here.",
            "state_update": {},
            "award_item": None,
            "reason_private": f"Player referenced other-room object(s): {mentioned_other}"
        }
    return None



def award_item_to_state(state, item):
    if not item:
        return {}
    if item not in GAME_VIEW["items"]:
        raise ValueError(f"Judge tried to award invalid item: {item}")
    if item in state["inventory"]:
        return {}
    return {"inventory": state["inventory"] + [item]}

# ----------------------------
# 4) Two-pass LLM calls
# ----------------------------

def call_judge(state, user_input):
    scoped_view, scoped_truth = build_room_scoped_payload(state)

    payload = {
        "GAME_VIEW": scoped_view,
        "PUZZLE_TRUTH": scoped_truth,
        "CURRENT_STATE": state,
        "PLAYER_ACTION": user_input
    }
    messages = [
        {"role": "system", "content": JUDGE_PROMPT},
        {"role": "user", "content": json.dumps(payload)}
    ]
    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
        temperature=0.1
    )
    return safe_json_parse(resp.choices[0].message.content)

def call_narrator(state, user_input, judge_result):
    scoped_view, _ = build_room_scoped_payload(state)

    payload = {
        "GAME_VIEW": scoped_view,
        "CURRENT_STATE": state,
        "PLAYER_ACTION": user_input,
        "JUDGE_RESULT": {
            "verdict": judge_result.get("verdict"),
            "gm_result_text": judge_result.get("gm_result_text")
        }
    }
    messages = [
        {"role": "system", "content": NARRATOR_PROMPT},
        {"role": "user", "content": json.dumps(payload)}
    ]
    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
        temperature=0.7
    )
    return safe_json_parse(resp.choices[0].message.content)


# ----------------------------
# 5) Main loop
# ----------------------------

def main():
    state = default_state()
    print("=== ESCAPE ROOM (Judge + Narrator) ===")
    print("Type 'quit' to exit.\n")

    print(GAME_VIEW["rooms"][state["room"]]["description"])

    while True:
        user_text = input("\nYou: ").strip()
        if user_text.lower() in {"exit", "quit"}:
            break

        state["turn"] += 1

        guard = quick_object_guard(state, user_text)
        
        if guard:
            judge = guard
        else:
            judge = call_judge(state, user_text)


        # 1) Judge
        #judge = call_judge(state, user_text)

        patch = judge.get("state_update", {}) or {}
        try:
            validate_patch(patch)
            state = apply_patch(state, patch)

            award_item = judge.get("award_item")

            # Normalize common "no item" outputs from LLM
            if award_item in (None, "", "null", "None", "NULL"):
                award_item = None

            if award_item:
                item_patch = award_item_to_state(state, award_item)
                validate_patch(item_patch)
                state = apply_patch(state, item_patch)

        
        

        except Exception as e:
            print("\n[Judge state update rejected:", e, "]")

        print(f"\n[DEBUG] Current room: {state['room']}"),

        # 2) Narrator
        narr = call_narrator(state, user_text, judge)

        # --- SIMPLE LOG ---
        log_turn({
            "turn": state["turn"],
            "player_input": user_text,
            "judge": {
                "verdict": judge.get("verdict"),
                "gm_result_text": judge.get("gm_result_text"),
                "state_update": judge.get("state_update"),
                "award_item": judge.get("award_item"),
                "reason_private": judge.get("reason_private")
            },
            "narrator": {
                "narration": narr.get("narration"),
                "options": narr.get("options")
            },
            "state": state
        })

        # Output
        if narr.get("narration"):
            print("\nGame:", narr["narration"])
        if judge.get("gm_result_text"):
            print("\nResult:", judge["gm_result_text"])

        opts = narr.get("options", []) or []
        if opts:
            print("\nSuggested actions:")
            for i, o in enumerate(opts, 1):
                print(f"  {i}. {o}")

        if state["flags"].get("escaped"):
            print("\n🎉 You escape!")
            break


            

if __name__ == "__main__":
    main()