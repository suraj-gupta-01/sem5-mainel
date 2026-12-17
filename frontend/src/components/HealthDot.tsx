import { useHealth } from "@/api/queries";
import { Tooltip } from "./ui/tooltip";

export function HealthDot() {
  const { data, error } = useHealth();
  const loading = data === undefined && !error;
  const ok = data?.status === "ok";
  const why = error ? "Backend unreachable" : data && data.status === "failing_closed" ? data.why : null;
  const label = loading ? "Checking registry" : ok ? "Registry OK" : "Failing closed";
  return (
    <Tooltip content={why ? `Failing closed: ${why}` : "Policy registry reachable"}>
      <span tabIndex={0} role="status" className="inline-flex items-center gap-2 text-meta font-medium"
        style={{ color: loading ? "var(--text-3)" : ok ? "var(--ok)" : "var(--danger)" }}>
        <span aria-hidden className="inline-block size-2 rounded-full"
          style={{ background: "currentColor" }} />
        {label}
      </span>
    </Tooltip>
  );
}
