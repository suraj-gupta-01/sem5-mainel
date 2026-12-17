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
    <Tooltip content="Policy epoch: rises on every grant, revoke or quarantine; cached decisions from older epochs are dropped">
      <span tabIndex={0} data-testid="epoch-pill"
        className={cn("inline-flex h-6 items-center rounded-xs px-1.5 text-meta text-text-2 transition-colors duration-200",
          flash ? "bg-info-soft" : "bg-transparent")}>
        Policy epoch&nbsp;<span className="tabular text-text">{epoch ?? "n/a"}</span>
      </span>
    </Tooltip>
  );
}
