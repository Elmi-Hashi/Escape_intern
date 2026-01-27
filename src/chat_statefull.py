from openai import OpenAI

client = OpenAI()

print("Stateful chat (previous_response_id). Type 'exit' to quit.\n")

previous_response_id = None
system_instructions = "You are a helpful assistant."

while True:
    user_text = input("You: ").strip()
    if user_text.lower() in {"exit", "quit"}:
        break
    if not user_text:
        continue

    kwargs = {
        "model": "gpt-4o-mini",
        "input": user_text,
        "instructions": system_instructions,
    }

    # Chain to keep conversation state
    if previous_response_id:
        kwargs["previous_response_id"] = previous_response_id

    resp = client.responses.create(**kwargs)

    print(f"Bot: {resp.output_text}\n")

    # Save id for next turn
    previous_response_id = resp.id

