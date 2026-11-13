import { AlertTriangle } from "lucide-react";

export function LeakPill() {
  return (
    <span className="inline-flex h-5 items-center gap-1 rounded-full bg-danger px-2 text-meta font-semibold text-white">
      <AlertTriangle aria-hidden className="size-3" />
      LEAK
    </span>
  );
}
