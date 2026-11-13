import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { safeParse } from "@/design/format";
import { usePresenter } from "@/layout/PresenterMode";

/** Collapsible JSON. Accepts values or JSON strings. Hidden in Presenter Mode. */
export function JsonViewer({ value, defaultOpen = false }: { value: unknown; defaultOpen?: boolean }) {
  const { presenter } = usePresenter();
  const [open, setOpen] = useState(defaultOpen);
  if (presenter) return <span className="text-meta text-text-3">Raw JSON hidden in presenter mode</span>;
  const parsed = typeof value === "string" ? safeParse(value) : value;
  const text = typeof parsed === "string" ? parsed : JSON.stringify(parsed, null, 2);
  const summary = typeof parsed === "object" && parsed !== null
    ? Array.isArray(parsed) ? `[${parsed.length}]` : `{ ${Object.keys(parsed).slice(0, 4).join(", ")}${Object.keys(parsed).length > 4 ? ", …" : ""} }`
    : text;
  return (
    <div className="font-mono text-mono">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="inline-flex items-center gap-1 text-left text-text-2 hover:text-text">
        <ChevronRight aria-hidden className={`size-3.5 transition-transform duration-150 ${open ? "rotate-90" : ""}`} />
        <span className="truncate">{summary}</span>
      </button>
      {open ? <pre className="mt-1 overflow-auto rounded-sm bg-surface-2 p-2 text-mono">{text}</pre> : null}
    </div>
  );
}
