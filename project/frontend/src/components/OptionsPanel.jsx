/**
 * OptionsPanel — clickable suggested actions from the narrator.
 * Props:
 *   options   {string[]} - list of suggested action strings
 *   onSelect  {function} - called with the option text when clicked
 *   disabled  {boolean}  - disables buttons while loading
 */
export default function OptionsPanel({ options, onSelect, disabled }) {
  if (!options || options.length === 0) return null;

  return (
    <div className="px-6 py-3 border-t border-amber-900/30">
      <p className="text-stone-500 text-xs uppercase tracking-widest mb-2">
        Suggested actions
      </p>
      <div className="flex flex-wrap gap-2">
        {options.map((opt, i) => (
          <button
            key={i}
            onClick={() => onSelect(opt)}
            disabled={disabled}
            className="
              px-3 py-1.5 text-sm rounded
              bg-stone-900 border border-amber-900/50 text-amber-200/80
              hover:bg-amber-900/30 hover:border-amber-600 hover:text-amber-100
              disabled:opacity-40 disabled:cursor-not-allowed
              transition-colors duration-150 cursor-pointer
            "
          >
            {opt}
          </button>
        ))}
      </div>
    </div>
  );
}
