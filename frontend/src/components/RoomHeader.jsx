/**
 * RoomHeader — shows the current room name and turn counter at the top.
 * Props:
 *   room  {string}  - current room id (e.g. "cell", "hallway")
 *   turn  {number}  - turn counter from game state
 */
export default function RoomHeader({ room, turn }) {
  const roomLabel = room
    ? room.charAt(0).toUpperCase() + room.slice(1).replace(/_/g, " ")
    : "???";

  return (
    <div className="flex items-center justify-between px-6 py-3 border-b border-amber-900/40 bg-stone-950/80">
      <div className="flex items-center gap-2">
        <span className="text-amber-600 text-lg">⛓</span>
        <span className="text-amber-200 font-semibold tracking-widest uppercase text-sm">
          {roomLabel}
        </span>
      </div>
      <span className="text-stone-500 text-xs tracking-wider">
        Turn {turn ?? 0}
      </span>
    </div>
  );
}
