function isUnlocked(connection, completed) {
  const requiredFlags = Object.entries(connection.requires_flags || {});
  if (requiredFlags.length === 0) return true;
  return requiredFlags.every(([flag, value]) => (value ? completed.includes(flag) : !completed.includes(flag)));
}

export default function RoomMap({ currentRoom, rooms = [], connections = [], completed = [], visitedRooms = [] }) {
  const visibleRooms = rooms.length > 0 ? rooms : [{ id: currentRoom || "room_0", label: "Current Room" }];
  const visited = new Set(visitedRooms || []);

  return (
    <div className="w-40 shrink-0 flex flex-col items-center py-6 gap-1 border-r border-stone-800 bg-stone-950/60 overflow-y-auto">
      <p className="text-stone-500 text-[10px] uppercase tracking-widest mb-4">Map</p>

      {visibleRooms.map((room, i) => {
        const isCurrent = room.id === currentRoom;
        const wasVisited = visited.has(room.id) || isCurrent;
        const outgoing = connections.find((c) => c.from === room.id && c.direction !== "back");
        const unlocked = outgoing ? isUnlocked(outgoing, completed) : true;

        return (
          <div key={room.id} className="flex flex-col items-center w-full px-3">
            <div
              className={`
                w-full text-center rounded-lg border px-2 py-2 text-xs transition-all duration-300
                ${isCurrent
                  ? "border-amber-600 bg-amber-900/30 text-amber-200 shadow-[0_0_12px_rgba(180,120,40,0.3)]"
                  : wasVisited
                    ? "border-stone-700 bg-stone-900/40 text-stone-300"
                    : "border-stone-800/50 bg-transparent text-stone-600 opacity-60"
                }
              `}
            >
              <div className="text-base mb-0.5">{isCurrent ? "🕯" : wasVisited ? "🗝" : "⬛"}</div>
              <div className="font-semibold tracking-wide">{room.label}</div>
              {isCurrent && <div className="text-[9px] text-amber-600 uppercase tracking-widest mt-0.5">you are here</div>}
            </div>

            {i < visibleRooms.length - 1 && (
              <div className="flex flex-col items-center my-1 gap-0.5">
                <div className="w-px h-3 bg-stone-700" />
                <div className={`text-sm transition-colors duration-300 ${unlocked ? "text-emerald-600" : "text-red-900"}`}>
                  {unlocked ? "🔓" : "🔒"}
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
