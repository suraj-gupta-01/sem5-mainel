import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

export function EmptyState({ icon: Icon, title, hint }: { icon: LucideIcon; title: string; hint?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-border-strong bg-surface p-8 text-center">
      <Icon aria-hidden className="size-5 text-text-3" strokeWidth={1.75} />
      <p className="text-ui font-medium">{title}</p>
      {hint ? <p className="max-w-md text-meta text-text-2">{hint}</p> : null}
    </div>
  );
}
