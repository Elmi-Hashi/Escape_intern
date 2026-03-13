import { useEffect, useRef } from "react";

/**
 * NarratorBox — scrollable history of all narrator messages.
 * Props:
 *   history {Array<{text: string, isPlayer: boolean}>} - message log
 *   loading {boolean} - true while waiting for server response
 */
// Split narrator text on "Game:" and "Result:" to insert line breaks
function formatNarratorText(text) {
  return text
    .replace(/Game:\s+/g, "Game:\n")
    .replace(/\s+Result:/g, "\n\nResult:");
}

export default function NarratorBox({ history, loading }) {
  const bottomRef = useRef(null);

  // Auto-scroll to the latest message whenever history updates
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [history, loading]);

  return (
    <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
      {history.map((entry, i) =>
        entry.isPlayer ? (
          // Player messages appear right-aligned in a muted style
          <div key={i} className="flex justify-end">
            <p className="text-stone-400 italic text-base max-w-lg text-right">
              &gt; {entry.text}
            </p>
          </div>
        ) : (
          // Narrator messages appear left-aligned with amber glow
          <div key={i} className="max-w-2xl">
            <p className="text-amber-100/90 leading-relaxed text-base whitespace-pre-line">
              {formatNarratorText(entry.text)}
            </p>
          </div>
        )
      )}

      {/* Blinking cursor while waiting */}
      {loading && (
        <div className="max-w-2xl">
          <p className="text-amber-700 animate-pulse">▌</p>
        </div>
      )}

      <div ref={bottomRef} />
    </div>
  );
}
