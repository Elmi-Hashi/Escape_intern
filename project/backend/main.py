from escape_room.util import default_state, apply_patch, log_turn
from escape_room.procgen import ensure_run_graph, init_story_once, get_room_spec, build_room_scoped_payload, pregenerate_all_rooms
from escape_room.engine import (
    engine_try_unlock_door, try_move, detect_inspect_object,
    validate_patch, award_item_to_state,
    tool_stations_in_current_room, build_tool_candidates_from_stations,
    retrieve_top_k_tool_candidates, station_allows_tool,
    apply_autofill_for_known_tool_puzzles, run_tool, try_move_from_intent
)
from escape_room.llm_api import call_judge, call_narrator, call_tool_selector, call_intent_parser

from escape_room.engine import DEV_MODE, dev_parse_command, dev_handle_command
import time
from escape_room.intent import interpret_intent



def end_if_escaped(state):
    if state.get("flags", {}).get("escaped") is True:
        print("\n🎉 You escape!")
        raise SystemExit(0)  # immediate, works even if you were about to 'continue'
    
def show_current_room(state):
    if state["room"] == state["exit_room"]:
        print("\nCold air and open sky. You're out.")
        return
    spec, scoped_view, _ = build_room_scoped_payload(state)
    print("\n" + scoped_view["room"]["description"])


def main():
    
    state = default_state()
    ROOM_COUNT = 3

    init_story_once(state, room_count=ROOM_COUNT)
    ensure_run_graph(state, length=ROOM_COUNT)

    # Pre-generate all rooms before the run starts
    pregenerate_all_rooms(state, room_count=ROOM_COUNT)

    print("=== STORY + ROOMS (Story-designed escape room) ===")
    print(f"(Run setting: {state.get('run_setting')})")
    if state.get("run_title"):
        print(f"Title: {state['run_title']}")
    if state.get("run_premise"):
        print(f"Premise: {state['run_premise']}")
    if state.get("run_goal"):
        print(f"Goal: {state['run_goal']}")
    print("Type 'quit' to exit.\n")

    spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
    print(scoped_view["room"]["description"])

    while True:
        user_text = input("\nYou: ").strip()

        if user_text.lower() in {"quit", "exit"}:
            break

        # DEV MODE: handle commands like :goto 2 before intent parsing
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
                    print("\n[DEV]", msg)

                    if state["room"] != state["exit_room"]:
                        spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
                        print("\n" + scoped_view["room"]["description"])
                    else:
                        print("\nCold air and open sky. You're out.")

                    end_if_escaped(state)
                    continue

        # Build scope before intent parsing
        spec, scoped_view, scoped_truth = build_room_scoped_payload(state)

        # LLM intent parser
        intent_json = call_intent_parser(state, scoped_view, user_text)
        action = interpret_intent(intent_json)

        # Convert intent -> normalized command for the engine
        if action["type"] == "move":
            if action["direction"] == "forward":
                user_text = "go forward"
            elif action["direction"] == "back":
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

        state["turn"] += 1
        spec, scoped_view, scoped_truth = build_room_scoped_payload(state)

        # 0) Engine: door unlocking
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

            print(f"\n[DEBUG] Room: {state['room']}  Turn: {state['turn']}")
            if narr.get("narration"):
                print("\nGame:", narr["narration"])
            if judge.get("gm_result_text"):
                print("\nResult:", judge["gm_result_text"])

            log_turn({
                "turn": state["turn"],
                "player_input": user_text,
                "room": state["room"],
                "setting": state.get("run_setting"),
                "judge": {k: judge.get(k) for k in ["verdict", "gm_result_text", "state_update", "award_item", "needs_tool"]},
                "narrator": {"narration": narr.get("narration")},
                "state": {"seed": state["seed"], "room": state["room"], "inventory": state["inventory"], "flags": state["flags"]},
            })

            if state["flags"].get("escaped"):
                print("\n🎉 You escape!")
                break

            continue

        # 1) Engine: movement
        moved, move_text, to_room = try_move_from_intent(state, action)

        if moved is True:
            from_room = state["room"]
            state["room"] = to_room

            if to_room == state["exit_room"]:
                state["flags"]["escaped"] = True
                print(f"\nGame: {move_text}")
                print(f"\nResult: {move_text}")
                print("\n🎉 You escape!")
                break

            time.sleep(1)
            show_current_room(state)
            spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
            judge = {
                "verdict": "partial",
                "gm_result_text": move_text,
                "state_update": {},
                "award_item": None,
                "reason_private": f"Engine movement applied from {from_room} to {to_room}.",
                "needs_tool": False
            }
            narr = call_narrator(state, scoped_view, user_text, judge, engine_event_text=move_text)

        elif moved is False:
            judge = {
                "verdict": "incorrect",
                "gm_result_text": move_text,
                "state_update": {},
                "award_item": None,
                "reason_private": "Engine movement blocked.",
                "needs_tool": False
            }
            narr = call_narrator(state, scoped_view, user_text, judge, engine_event_text=move_text)

        else:
            # 2) Engine: ambient inspect
            inspected_obj = detect_inspect_object(spec, user_text)
            if inspected_obj is not None:
                judge = {
                    "verdict": "partial",
                    "gm_result_text": f"You take a closer look at the {inspected_obj}.",
                    "state_update": {},
                    "award_item": None,
                    "reason_private": "Engine ambient inspect.",
                    "needs_tool": False
                }
                narr = call_narrator(
                    state,
                    scoped_view,
                    user_text,
                    judge,
                    engine_event_text=f"Player inspects: {inspected_obj}"
                )

            else:
                # 3) LLM judge
                judge = call_judge(state, scoped_view, scoped_truth, user_text)

                # 4) Tools if needed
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
                            "needs_tool": False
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
                                "needs_tool": False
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
                                    "needs_tool": False
                                }
                            else:
                                tool_args = selection.get("args") or {}
                                tool_args = apply_autofill_for_known_tool_puzzles(spec, obj, tool, tool_args)
                                tool_output = run_tool(tool, tool_args)

                                tool_ctx = {
                                    "tool_station_object": obj,
                                    "tool_used": tool,
                                    "tool_args": tool_args,
                                    "tool_output": tool_output
                                }
                                judge = call_judge(state, scoped_view, scoped_truth, user_text, tool_ctx=tool_ctx)
                                judge["tool_station_object"] = obj
                                judge["tool_used"] = tool

                # 5) Apply judge patch + award
                patch = judge.get("state_update", {}) or {}
                try:
                    validate_patch(state, spec, patch)
                    state = apply_patch(state, patch)

                    end_if_escaped(state)

                    award_item = judge.get("award_item")
                    if award_item in (None, "", "null", "None", "NULL"):
                        award_item = None
                    if award_item:
                        state = apply_patch(state, award_item_to_state(state, spec, award_item))

                except Exception as e:
                    print("\n[Judge state update rejected:", e, "]")

                spec, scoped_view, scoped_truth = build_room_scoped_payload(state)
                narr = call_narrator(state, scoped_view, user_text, judge)

        # Output + log
        print(f"\n[DEBUG] Room: {state['room']}  Turn: {state['turn']}")

        log_turn({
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
                "flags": state["flags"]
            },
        })

        if narr.get("narration"):
            print("\nGame:", narr["narration"])
        if judge.get("gm_result_text"):
            print("\nResult:", judge["gm_result_text"])

        if state["flags"].get("escaped"):
            print("\n🎉 You escape!")
            break


if __name__ == "__main__":
    main()