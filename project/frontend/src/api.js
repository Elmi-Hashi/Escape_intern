const BASE_URL = "/api";

async function fetchJson(path, body) {
  const response = await fetch(`${BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });

  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw new Error(`Server error: ${response.status} ${text}`);
  }

  return response.json();
}

export function startGame(sessionId) {
  return fetchJson("/start", { session_id: sessionId });
}

export function sendTurn(sessionId, playerText) {
  return fetchJson("/turn", {
    session_id: sessionId,
    player_text: playerText,
  });
}
