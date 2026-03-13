import { useState } from "react";

/**
 * DebugPanel — collapsible inspector for the raw TurnOut API response.
 * Props:
 *   data {object|null} - the last full response from POST /turn
 */
export default function DebugPanel({ data }) {
  const [open, setOpen] = useState(false);

  return (
    <div className="border-t border-stone-800 bg-stone-950/80 text-xs font-mono">
      {/* Toggle button */}
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between px-4 py-1.5 text-stone-500 hover:text-stone-300 hover:bg-stone-900/40 transition-colors cursor-pointer"
      >
        <span className="uppercase tracking-widest text-[10px]">
          TurnOut inspector
        </span>
        <span>{open ? "▲" : "▼"}</span>
      </button>

      {/* Raw JSON */}
      {open && (
        <pre className="overflow-auto max-h-64 px-4 py-3 text-green-400/80 bg-black/40 leading-relaxed whitespace-pre-wrap break-all">
          {data ? JSON.stringify(data, null, 2) : "No response yet."}
        </pre>
      )}
    </div>
  );
}
