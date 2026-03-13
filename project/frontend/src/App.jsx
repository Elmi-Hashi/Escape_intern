import { useEffect, useRef, useState } from "react";
import { sendTurn, startGame } from "./api";
import RoomHeader from "./components/RoomHeader";
import NarratorBox from "./components/NarratorBox";
import InputBar from "./components/InputBar";
import Inventory from "./components/Inventory";
import WinScreen from "./components/WinScreen";
import DebugPanel from "./components/DebugPanel";
import RoomMap from "./components/RoomMap";
import RoomImage from "./components/RoomImage";

const SESSION_ID = "player-" + Date.now();

export default function App() {
  const [history, setHistory] = useState([]);
  const [options, setOptions] = useState([]);
  const [gameState, setGameState] = useState({ room: "room_0", turn: 0, inventory: [] });
  const [ui, setUi] = useState({ map: { rooms: [], connections: [] }, completed: [], visited_rooms: [] });
  const [loading, setLoading] = useState(true);
  const [escaped, setEscaped] = useState(false);
  const [error, setError] = useState(null);
  const [lastResponse, setLastResponse] = useState(null);
  const sessionIdRef = useRef(SESSION_ID);

  useEffect(() => {
    async function bootstrap() {
      try {
        const data = await startGame(sessionIdRef.current);
        setHistory([{ text: data.narration, isPlayer: false }]);
        setOptions(data.options || []);
        setGameState(data.state || {});
        setUi(data.ui || { map: { rooms: [], connections: [] } });
        setLastResponse(data);
        setEscaped(Boolean(data.escaped));
      } catch (err) {
        setError("The connection to the dungeon was lost. Is the server running?");
      } finally {
        setLoading(false);
      }
    }

    bootstrap();
  }, []);

  async function handlePlayerAction(text) {
    if (loading || !text?.trim()) return;

    setHistory((prev) => [...prev, { text, isPlayer: true }]);
    setOptions([]);
    setLoading(true);
    setError(null);

    try {
      const data = await sendTurn(sessionIdRef.current, text);
      setHistory((prev) => [...prev, { text: data.narration, isPlayer: false }]);
      setOptions(data.options || []);
      setGameState(data.state || {});
      setUi(data.ui || { map: { rooms: [], connections: [] } });
      setLastResponse(data);
      setEscaped(Boolean(data.escaped));
    } catch (err) {
      setError("The connection to the dungeon was lost. Is the server running?");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="fixed inset-6 flex text-amber-100 overflow-hidden rounded-xl border border-stone-800">
      <RoomMap
        currentRoom={gameState.room}
        rooms={ui.map?.rooms || []}
        connections={ui.map?.connections || []}
        completed={ui.completed || []}
        visitedRooms={ui.visited_rooms || []}
      />

      <div className="flex flex-col flex-1 min-w-0 bg-stone-950 overflow-hidden">
        <RoomHeader room={gameState.room} turn={gameState.turn} setting={gameState.run_setting} />
        <RoomImage sessionId={sessionIdRef.current} currentRoom={gameState.room} />
        <NarratorBox history={history} loading={loading} />

        {error && (
          <div className="px-6 py-2 bg-red-950/60 border-t border-red-900/50 text-red-400 text-sm">
            {error}
          </div>
        )}

        <InputBar onSubmit={handlePlayerAction} disabled={loading} />
        <DebugPanel data={lastResponse} />
      </div>

      <Inventory items={gameState.inventory} sessionId={sessionIdRef.current} />
      {escaped && <WinScreen turn={gameState.turn} />}
    </div>
  );
}
