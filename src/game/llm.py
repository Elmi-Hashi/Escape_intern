import json
import os
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

from .prompts import JUDGE_PROMPT, NARRATOR_PROMPT
from .content import GAME_VIEW, TRUTH

load_dotenv(Path(__file__).parent.parent / ".env")

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def safe_json_parse(text: str):
    try:
        return json.loads(text)
    except Exception:
        return {}

def call_judge(state, user_input: str, available):
    payload = {
        "GAME_VIEW": GAME_VIEW,
        "TRUTH": TRUTH,
        "CURRENT_STATE": state,
        "PLAYER_ACTION": user_input,
        "AVAILABLE_TARGETS": available,
    }

    resp = client.chat.completions.create(
        model="gpt-5-mini",
        messages=[
            {"role": "system", "content": JUDGE_PROMPT},
            {"role": "user", "content": json.dumps(payload)},
        ],
    )
    return safe_json_parse(resp.choices[0].message.content)

def call_narrator(state, user_input: str, engine_result: dict):
    payload = {
        "GAME_VIEW": GAME_VIEW,
        "CURRENT_STATE": state,
        "PLAYER_ACTION": user_input,
        "ENGINE_RESULT": engine_result,  # already corrected + consistent
    }

    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": NARRATOR_PROMPT},
            {"role": "user", "content": json.dumps(payload)},
        ],
    )
    return safe_json_parse(resp.choices[0].message.content)
