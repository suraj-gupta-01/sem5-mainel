import { reasonSpec, TONES } from "@/design/reason";
import { Tooltip } from "./ui/tooltip";

export function ReasonBadge({ code, count }: { code: string; count?: number }) {
  const spec = reasonSpec(code);
  const tone = TONES[spec.tone];
  const Icon = spec.icon;
  return (
    <Tooltip content={<span><span className="font-mono">{spec.code}</span> · {spec.meaning}</span>}>
      <span data-reason={spec.code} data-tone={spec.tone} tabIndex={0}
        className="inline-flex h-6 items-center gap-1 rounded-full border px-2 text-meta font-medium"
        style={{ color: tone.fg, background: tone.bg, borderColor: tone.fg }}>
        <Icon aria-hidden className="size-3.5" strokeWidth={1.75} />
        {spec.label}
        {count !== undefined ? <span className="tabular">×{count}</span> : null}
      </span>
    </Tooltip>
  );
}

export function DeniedBadges({ denied }: { denied: Partial<Record<string, number>> }) {
  const entries = Object.entries(denied).filter((e): e is [string, number] => (e[1] ?? 0) > 0);
  if (entries.length === 0) return <span className="text-meta text-text-3">None denied</span>;
  return (
    <span className="inline-flex flex-wrap gap-1">
      {entries.map(([code, n]) => <ReasonBadge key={code} code={code} count={n} />)}
    </span>
  );
}
