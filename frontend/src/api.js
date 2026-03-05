const BASE_URL = "http://localhost:8000";

/**
 * Send one turn to the game server.
 * @param {string} sessionId  - unique ID for this player's session
 * @param {string} playerText - what the player typed or clicked
 * @returns {Promise<object>} - the TurnOut response from the server
 */
export async function sendTurn(sessionId, playerText) {
  const response = await fetch(`${BASE_URL}/turn`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, player_text: playerText }),
  });

  if (!response.ok) {
    throw new Error(`Server error: ${response.status}`);
  }

  return response.json();
}
