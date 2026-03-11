import { useState } from "react";

/**
 * InputBar — free-text input for the player.
 * Props:
 *   onSubmit  {function} - called with the input string when submitted
 *   disabled  {boolean}  - disables input while loading
 */
export default function InputBar({ onSubmit, disabled }) {
  const [value, setValue] = useState("");

  function handleSubmit(e) {
    e.preventDefault();
    const trimmed = value.trim();
    if (!trimmed) return;
    onSubmit(trimmed);
    setValue("");
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="flex items-center gap-3 px-6 py-4 border-t border-amber-900/40 bg-stone-950/60"
    >
      <span className="text-amber-700 text-sm select-none">&gt;</span>
      <input
        type="text"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        disabled={disabled}
        placeholder="What do you do?"
        autoFocus
        className="
          flex-1 bg-transparent border-b border-stone-700
          text-amber-100 placeholder-stone-600
          focus:outline-none focus:border-amber-700
          disabled:opacity-40
          py-1 text-sm transition-colors duration-150
        "
      />
      <button
        type="submit"
        disabled={disabled || !value.trim()}
        className="
          px-4 py-1.5 text-xs uppercase tracking-widest rounded
          bg-amber-900/40 border border-amber-800/60 text-amber-300
          hover:bg-amber-800/60 hover:text-amber-100
          disabled:opacity-30 disabled:cursor-not-allowed
          transition-colors duration-150 cursor-pointer
        "
      >
        Enter
      </button>
    </form>
  );
}
