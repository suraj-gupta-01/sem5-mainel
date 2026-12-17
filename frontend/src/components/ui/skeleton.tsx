import { cn } from "./cn";

/** A flat grey bar at the real size of the value it stands for; no shimmer. */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("rounded-xs bg-surface-2", className)} />;
}

export function SkeletonRows({ rows = 5, className }: { rows?: number; className?: string }) {
  return (
    <div role="status" aria-label="Loading" className={cn("flex flex-col gap-2", className)}>
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className="h-9 w-full" />)}
    </div>
  );
}
