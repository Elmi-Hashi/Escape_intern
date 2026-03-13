def _norm(x):
    if x is None:
        return None
    if isinstance(x, str):
        s = x.strip()
        if s.lower() in {"null", "none", ""}:
            return None
        return s
    return None

def interpret_intent(intent_json):
    if not isinstance(intent_json, dict):
        return {"type": "unknown"}

    intent = intent_json.get("intent")

    if intent == "move":
        return {
            "type": "move",
            "direction": intent_json.get("direction", "none"),
            "object": _norm(intent_json.get("object")) or _norm(intent_json.get("target")),
        }

    if intent == "inspect":
        return {"type": "inspect", "object": _norm(intent_json.get("object"))}

    if intent == "interact":
        return {"type": "interact", "object": _norm(intent_json.get("object"))}

    if intent == "use":
        return {
            "type": "use",
            "item": _norm(intent_json.get("object")),
            "target": _norm(intent_json.get("target")),
        }

    if intent == "answer":
        return {"type": "answer"}

    return {"type": "unknown"}