import { useState, useRef } from "react";
import { sendTurn } from "./api";
import RoomHeader from "./components/RoomHeader";
import NarratorBox from "./components/NarratorBox";
import OptionsPanel from "./components/OptionsPanel";
import InputBar from "./components/InputBar";
import Inventory from "./components/Inventory";
import WinScreen from "./components/WinScreen";
import DebugPanel from "./components/DebugPanel";
import RoomMap from "./components/RoomMap";

// A unique session ID for this browser tab, generated once on load.
const SESSION_ID = "player-" + Date.now();

// The opening message shown before the player takes their first turn.
const OPENING_TEXT =
  "You open your eyes. The air is stale, the stone walls cold. " +
  "A thin sliver of torchlight slips under the door. " +
  "You are alone — but perhaps not for long.";

export default function App() {
  // history: array of { text: string, isPlayer: boolean }
  const [history, setHistory] = useState([
    { text: OPENING_TEXT, isPlayer: false },
  ]);
  const [options, setOptions] = useState([]);
  const [gameState, setGameState] = useState({ room: "cell", turn: 0, inventory: [] });
  const [loading, setLoading] = useState(false);
  const [escaped, setEscaped] = useState(false);
  const [error, setError] = useState(null);
  const [lastResponse, setLastResponse] = useState(null);

  // Keep a ref to the session ID so it never changes between renders
  const sessionIdRef = useRef(SESSION_ID);

  async function handlePlayerAction(text) {
    if (loading) return;

    // Immediately show what the player said
    setHistory((prev) => [...prev, { text, isPlayer: true }]);
    setOptions([]);
    setLoading(true);
    setError(null);

    try {
      const data = await sendTurn(sessionIdRef.current, text);

      // Append the narrator's response
      setHistory((prev) => [
        ...prev,
        { text: data.narration, isPlayer: false },
      ]);
      setOptions(data.options || []);
      setGameState(data.state);
      setLastResponse(data);

      if (data.escaped) {
        setEscaped(true);
      }
    } catch (err) {
      setError("The connection to the dungeon was lost. Is the server running?");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="fixed inset-6 flex text-amber-100 overflow-hidden rounded-xl border border-stone-800">

      {/* Left sidebar: room map */}
      <RoomMap currentRoom={gameState.room} completed={gameState.completed || []} />

      {/* Main game column */}
      <div className="flex flex-col flex-1 min-w-0 bg-stone-950 overflow-hidden">

        {/* Top bar: room name + turn */}
        <RoomHeader room={gameState.room} turn={gameState.turn} />

        {/* Scrollable narration history */}
        <NarratorBox history={history} loading={loading} />

        {/* Error banner */}
        {error && (
          <div className="px-6 py-2 bg-red-950/60 border-t border-red-900/50 text-red-400 text-sm">
            {error}
          </div>
        )}

        {/* Suggested action buttons */}
        <OptionsPanel
          options={options}
          onSelect={handlePlayerAction}
          disabled={loading}
        />

        {/* Free-text input */}
        <InputBar onSubmit={handlePlayerAction} disabled={loading} />

        {/* Debug inspector */}
        <DebugPanel data={lastResponse} />
      </div>

      {/* Right sidebar: inventory */}
      <Inventory items={gameState.inventory} />

      {/* Win overlay */}
      {escaped && <WinScreen turn={gameState.turn} />}
    </div>
  );
}
