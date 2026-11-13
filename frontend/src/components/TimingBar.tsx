import type { Timings } from "@/api/types";
import { formatMs } from "@/design/format";

const SEGMENTS = [
  { key: "epoch", label: "Epoch check", color: "var(--border-strong)" },
  { key: "search", label: "Vector search", color: "var(--text-3)" },
  { key: "decide", label: "Authorize", color: "var(--primary)" },
  { key: "fetch", label: "Fetch text", color: "var(--text-2)" },
] as const;

export function TimingBar({ timings }: { timings: Partial<Timings> }) {
  const parts = SEGMENTS.map((s) => ({ ...s, ms: timings[s.key] ?? 0 }));
  const sum = parts.reduce((n, p) => n + p.ms, 0);
  return (
    <figure aria-label="Latency breakdown">
      <div className="flex h-3 w-full overflow-hidden rounded-full bg-surface-2">
        {sum > 0 ? parts.map((p) => (
          <div key={p.key} title={`${p.label}: ${formatMs(p.ms)}`} style={{ width: `${(p.ms / sum) * 100}%`, background: p.color }} />
        )) : null}
      </div>
      <figcaption className="mt-2 flex flex-wrap gap-4 text-meta text-text-2">
        {parts.map((p) => (
          <span key={p.key} className="inline-flex items-center gap-1.5">
            <span aria-hidden className="inline-block size-2.5 rounded-sm" style={{ background: p.color }} />
            {p.label} <span className="font-mono tabular text-text">{formatMs(p.ms)}</span>
          </span>
        ))}
        <span className="ml-auto">Total <span className="font-mono tabular text-text">{formatMs(timings.total)}</span></span>
      </figcaption>
    </figure>
  );
}
