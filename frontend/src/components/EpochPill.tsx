import { useEffect, useRef, useState } from "react";
import { cn } from "./ui/cn";
import { Tooltip } from "./ui/tooltip";

export function EpochPill({ epoch }: { epoch: number | null | undefined }) {
  const prev = useRef(epoch);
  const [flash, setFlash] = useState(false);
  useEffect(() => {
    if (prev.current !== undefined && prev.current !== null && epoch !== prev.current) {
      setFlash(true);
      const t = window.setTimeout(() => setFlash(false), 600);
      prev.current = epoch;
      return () => window.clearTimeout(t);
    }
    prev.current = epoch;
    return undefined;
  }, [epoch]);
  return (
    <Tooltip content="Policy epoch: increases on every grant, revoke or quarantine">
      <span tabIndex={0} data-testid="epoch-pill"
        className={cn("inline-flex h-6 items-center rounded-full border border-border px-2 font-mono text-mono text-text-2 transition-colors duration-200",
          flash ? "bg-info-soft" : "bg-surface")}>
        epoch #{epoch ?? "—"}
      </span>
    </Tooltip>
  );
}
