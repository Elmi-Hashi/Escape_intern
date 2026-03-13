import { useEffect, useState } from "react";
import { getItemImage } from "../api";

function ItemCard({ sessionId, item }) {
  const [imgSrc, setImgSrc] = useState(null);
  const [pending, setPending] = useState(true);

  useEffect(() => {
    if (!sessionId || !item) return;
    setImgSrc(null);
    setPending(true);
    let cancelled = false;

    const poll = setInterval(async () => {
      try {
        const data = await getItemImage(sessionId, item);
        if (cancelled) return;
        if (data.status === "ready") {
          setImgSrc(data.image_data);
          setPending(false);
          clearInterval(poll);
        } else if (data.status === "error") {
          setPending(false);
          clearInterval(poll);
        }
      } catch {
        setPending(false);
        clearInterval(poll);
      }
    }, 3000);

    return () => {
      cancelled = true;
      clearInterval(poll);
    };
  }, [sessionId, item]);

  return (
    <li className="flex flex-col items-center gap-1">
      <div className="w-16 h-16 rounded border border-amber-900/40 overflow-hidden bg-stone-900 shrink-0">
        {imgSrc ? (
          <img src={imgSrc} alt={item} className="w-full h-full object-cover" />
        ) : (
          <div
            className={`w-full h-full flex items-center justify-center ${
              pending ? "animate-pulse bg-stone-800" : "bg-stone-900"
            }`}
          >
            {!pending && <span className="text-amber-700 text-lg">◆</span>}
          </div>
        )}
      </div>
      <span className="text-amber-200/70 text-xs text-center leading-tight px-1">
        {item.replace(/_/g, " ")}
      </span>
    </li>
  );
}

/**
 * Inventory — right sidebar showing items the player is carrying.
 * Props:
 *   items {string[]}   - item names from game state
 *   sessionId {string} - session ID for image polling
 */
export default function Inventory({ items, sessionId }) {
  return (
    <div className="w-48 shrink-0 border-l border-amber-900/30 bg-stone-950/60 p-4 flex flex-col gap-3">
      <p className="text-stone-500 text-xs uppercase tracking-widest">Inventory</p>

      {items && items.length > 0 ? (
        <ul className="space-y-4">
          {items.map((item, i) => (
            <ItemCard key={i} sessionId={sessionId} item={item} />
          ))}
        </ul>
      ) : (
        <p className="text-stone-600 text-xs italic">Nothing yet.</p>
      )}
    </div>
  );
}
