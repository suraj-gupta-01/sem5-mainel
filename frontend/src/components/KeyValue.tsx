import type { ReactNode } from "react";

export function KeyValue({ items }: { items: { key: string; value: ReactNode }[] }) {
  if (items.length === 0) return <span className="text-meta text-text-3">n/a</span>;
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 font-mono text-mono">
      {items.map((it) => (
        <div key={it.key} className="contents">
          <dt className="text-text-3">{it.key}</dt>
          <dd className="break-all text-text">{it.value}</dd>
        </div>
      ))}
    </dl>
  );
}
