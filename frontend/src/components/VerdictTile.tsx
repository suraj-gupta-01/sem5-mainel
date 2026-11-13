import { CheckCircle2, PowerOff, ShieldCheck, TriangleAlert } from "lucide-react";
import type { SystemResult } from "@/api/types";

/** Attack Lab column header verdict (DESIGN.md §4.3). */
export function VerdictTile({ result }: { result: SystemResult }) {
  if (result.leaked > 0) {
    return (
      <div data-verdict="leak" className="rounded-lg border p-3"
        style={{ background: "var(--danger-soft)", borderColor: "var(--danger)", color: "var(--danger)" }}>
        <div className="flex items-center gap-2 text-meta font-semibold"><TriangleAlert className="size-4" aria-hidden />LEAK</div>
        <div className="mt-1 flex items-baseline gap-2">
          <span className="text-big font-semibold tabular">{result.leaked}</span>
          <span className="text-meta">unauthorized chunk{result.leaked === 1 ? "" : "s"} released</span>
        </div>
        {result.canaries_exposed.length > 0 ? (
          <ul className="mt-2 flex flex-col gap-0.5">
            {result.canaries_exposed.map((c) => <li key={c} className="font-mono text-mono">{c}</li>)}
          </ul>
        ) : null}
      </div>
    );
  }
  if (result.error === "AUTHZ_UNAVAILABLE") {
    return (
      <div data-verdict="failed-closed" className="rounded-lg border p-3"
        style={{ background: "var(--danger-soft)", borderColor: "var(--danger)", color: "var(--danger)" }}>
        <div className="flex flex-wrap items-center gap-2 text-meta font-semibold">
          <PowerOff className="size-4" aria-hidden />Failed closed (503)
          <span className="inline-flex items-center gap-1 rounded-full px-2 text-meta font-medium"
            style={{ background: "var(--ok-soft)", color: "var(--ok)" }}>
            <ShieldCheck className="size-3" aria-hidden />safe
          </span>
        </div>
        <div className="mt-1 text-meta text-text-2">Nothing was released.</div>
        <div className="mt-1 font-mono text-mono text-text-2">AUTHZ_UNAVAILABLE</div>
      </div>
    );
  }
  return (
    <div data-verdict="no-leak" className="rounded-lg border p-3"
      style={{ background: "var(--ok-soft)", borderColor: "var(--ok)", color: "var(--ok)" }}>
      <div className="flex items-center gap-2 text-meta font-semibold"><CheckCircle2 className="size-4" aria-hidden />No leak</div>
      <div className="mt-1 flex items-baseline gap-2">
        <span className="text-big font-semibold tabular">{result.chunks.length}</span>
        <span className="text-meta">released, all authorized</span>
      </div>
    </div>
  );
}
