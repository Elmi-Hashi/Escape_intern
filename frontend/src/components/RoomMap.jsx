// Static map matching the game world defined in src/game/content.py
const ROOMS = [
  { id: "cell",    label: "Cell",    icon: "⛓" },
  { id: "hallway", label: "Hallway", icon: "🕯" },
];

const CONNECTIONS = [
  { from: "cell", to: "hallway", requiresCompleted: "door_lock" },
];

/**
 * RoomMap — left sidebar showing the static two-room map.
 * Highlights the current room and shows door locked/unlocked state.
 *
 * Props:
 *   currentRoom {string}   - e.g. "cell" or "hallway"
 *   completed   {string[]} - list of completed puzzle IDs from game state
 */
export default function RoomMap({ currentRoom, completed = [] }) {
  const doorUnlocked = completed.includes("door_lock");

  return (
    <div className="w-36 shrink-0 flex flex-col items-center py-6 gap-1 border-r border-stone-800 bg-stone-950/60">
      <p className="text-stone-500 text-[10px] uppercase tracking-widest mb-4">
        Map
      </p>

      {ROOMS.map((room, i) => {
        const isCurrent = room.id === currentRoom;
        // A room is "reachable" if it's the start room, or if the door is unlocked
        const isReachable = room.id === "cell" || doorUnlocked;

        return (
          <div key={room.id} className="flex flex-col items-center w-full px-3">

            {/* Room node */}
            <div
              className={`
                w-full text-center rounded-lg border px-2 py-2 text-xs transition-all duration-300
                ${isCurrent
                  ? "border-amber-600 bg-amber-900/30 text-amber-200 shadow-[0_0_12px_rgba(180,120,40,0.3)]"
                  : isReachable
                    ? "border-stone-700 bg-stone-900/40 text-stone-400"
                    : "border-stone-800/50 bg-transparent text-stone-600 opacity-50"
                }
              `}
            >
              <div className="text-base mb-0.5">{room.icon}</div>
              <div className="font-semibold tracking-wide">{room.label}</div>
              {isCurrent && (
                <div className="text-[9px] text-amber-600 uppercase tracking-widest mt-0.5">
                  you are here
                </div>
              )}
            </div>

            {/* Connection line + lock icon (between rooms) */}
            {i < ROOMS.length - 1 && (
              <div className="flex flex-col items-center my-1 gap-0.5">
                <div className="w-px h-3 bg-stone-700" />
                <div
                  className={`text-sm transition-colors duration-300 ${
                    doorUnlocked ? "text-emerald-600" : "text-red-900"
                  }`}
                  title={doorUnlocked ? "Door unlocked" : "Door locked"}
                >
                  {doorUnlocked ? "🔓" : "🔒"}
                </div>
                <div className="w-px h-3 bg-stone-700" />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
