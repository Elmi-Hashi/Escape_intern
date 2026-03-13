/**
 * WinScreen — full-screen overlay shown when the player escapes.
 * Props:
 *   turn {number} - how many turns it took to escape
 */
export default function WinScreen({ turn }) {
  return (
    <div className="fixed inset-0 bg-stone-950/95 flex flex-col items-center justify-center z-50 text-center px-8">
      <p className="text-amber-600 text-5xl mb-6">🗝</p>
      <h1 className="text-amber-200 text-3xl font-bold tracking-widest uppercase mb-3">
        You Escaped
      </h1>
      <p className="text-stone-400 text-sm mb-8">
        Cold air rushes up from below. Freedom, at last.
        <br />
        <span className="text-stone-500">Completed in {turn} turn{turn !== 1 ? "s" : ""}.</span>
      </p>
      <button
        onClick={() => window.location.reload()}
        className="
          px-6 py-2 text-xs uppercase tracking-widest rounded
          border border-amber-800 text-amber-400
          hover:bg-amber-900/40 hover:text-amber-200
          transition-colors duration-200 cursor-pointer
        "
      >
        Play Again
      </button>
    </div>
  );
}
