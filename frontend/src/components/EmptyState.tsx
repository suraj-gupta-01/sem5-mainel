import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

/** An empty block keeps its frame and says one sentence. `icon` is accepted for old call sites and not drawn. */
export function EmptyState({ title, hint }: { icon?: LucideIcon; title: string; hint?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-border-strong px-4 py-3">
      <p className="text-ui text-text">{title}</p>
      {hint ? <p className="mt-0.5 text-meta text-text-2">{hint}</p> : null}
    </div>
  );
}
