def interpret_intent(intent_json):
    """
    Convert parsed intent JSON into engine-friendly structure.
    """

    if not isinstance(intent_json, dict):
        return {"type": "unknown"}

    intent = intent_json.get("intent")

    if intent == "move":
        return {
            "type": "move",
            "direction": intent_json.get("direction", "none")
        }

    if intent == "inspect":
        return {
            "type": "inspect",
            "object": intent_json.get("object")
        }

    if intent == "interact":
        return {
            "type": "interact",
            "object": intent_json.get("object")
        }

    if intent == "use":
        return {
            "type": "use",
            "item": intent_json.get("object"),
            "target": intent_json.get("target")
        }

    if intent == "answer":
        return {
            "type": "answer"
        }

    return {"type": "unknown"}