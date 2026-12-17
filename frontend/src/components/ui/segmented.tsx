import { cn } from "./cn";

/** A segmented track as wide as its options; the selected option is a white pill. Arrow keys move. */
export function Segmented<T extends string>({ value, onChange, options, label }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: string }[]; label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex h-8 items-center gap-0.5 rounded-sm bg-surface-2 p-0.5"
      onKeyDown={(e) => {
        const i = options.findIndex((o) => o.value === value);
        const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (step) { e.preventDefault(); onChange(options[(i + step + options.length) % options.length].value); }
      }}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value} tabIndex={o.value === value ? 0 : -1}
          onClick={() => onChange(o.value)}
          className={cn("h-7 rounded-xs px-2.5 text-meta transition-colors duration-150",
            o.value === value ? "bg-surface text-text ring-1 ring-border" : "text-text-2 hover:text-text")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
