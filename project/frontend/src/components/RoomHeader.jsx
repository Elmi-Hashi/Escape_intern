export default function RoomHeader({ room, turn, setting }) {
  const roomLabel = room
    ? room.charAt(0).toUpperCase() + room.slice(1).replace(/_/g, " ")
    : "???";

  return (
    <div className="flex items-center justify-between px-6 py-3 border-b border-amber-900/40 bg-stone-950/80 gap-4">
      <div className="flex items-center gap-2 min-w-0">
        <span className="text-amber-600 text-lg">⛓</span>
        <div className="min-w-0">
          <div className="text-amber-200 font-semibold tracking-widest uppercase text-sm truncate">{roomLabel}</div>
          {setting && <div className="text-stone-500 text-[11px] truncate">{setting}</div>}
        </div>
      </div>
      <span className="text-stone-500 text-xs tracking-wider shrink-0">Turn {turn ?? 0}</span>
    </div>
  );
}
