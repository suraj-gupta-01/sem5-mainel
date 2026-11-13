import type { SystemName } from "@/api/types";
import { isSystemName, SYSTEMS } from "@/design/systems";
import { cn } from "./ui/cn";
import { Tooltip } from "./ui/tooltip";

export function SystemChip({ system }: { system: SystemName | string }) {
  const spec = isSystemName(system) ? SYSTEMS[system] : null;
  return (
    <Tooltip content={spec?.name ?? system}>
      <span tabIndex={0} data-system={system}
        className={cn("inline-flex h-6 min-w-8 items-center justify-center rounded-sm border px-1.5 font-mono text-mono font-medium",
          spec?.primary ? "border-primary bg-primary text-white" : "border-border-strong bg-surface text-text-2")}>
        {system}
      </span>
    </Tooltip>
  );
}
