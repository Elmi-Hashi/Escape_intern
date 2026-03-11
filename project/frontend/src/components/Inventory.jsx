/**
 * Inventory — sidebar showing items the player is currently carrying.
 * Props:
 *   items {string[]} - list of item names from game state
 */
export default function Inventory({ items }) {
  return (
    <div className="w-48 shrink-0 border-l border-amber-900/30 bg-stone-950/60 p-4 flex flex-col gap-3">
      <p className="text-stone-500 text-xs uppercase tracking-widest">
        Inventory
      </p>

      {items && items.length > 0 ? (
        <ul className="space-y-2">
          {items.map((item, i) => (
            <li
              key={i}
              className="flex items-center gap-2 text-amber-200/70 text-sm"
            >
              <span className="text-amber-700 text-xs">◆</span>
              {item.replace(/_/g, " ")}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-stone-600 text-xs italic">Nothing yet.</p>
      )}
    </div>
  );
}
