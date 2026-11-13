import { Check, GitCompare, X } from "lucide-react";
import type { CompareChunk } from "@/api/types";
import { LeakPill } from "./LeakPill";
import { MonoId } from "./MonoId";
import { cn } from "./ui/cn";
import { Tooltip } from "./ui/tooltip";

export function ChunkRow({ chunk }: { chunk: CompareChunk }) {
  const leaked = !chunk.authorized;
  return (
    <li data-leak={leaked || undefined}
      className={cn("rounded-sm border p-2", leaked ? "border-danger bg-danger-soft" : "border-border bg-surface")}>
      <div className="flex flex-wrap items-center gap-2">
        <MonoId value={chunk.doc_id} />
        {chunk.true_doc_id !== chunk.doc_id ? (
          <Tooltip content="True document per content store differs from the index hint">
            <span tabIndex={0} className="inline-flex items-center gap-1 text-warn">
              <GitCompare aria-hidden className="size-3.5" />
              <MonoId value={chunk.true_doc_id} />
            </span>
          </Tooltip>
        ) : null}
        <span className="ml-auto inline-flex items-center gap-1 text-meta"
          style={{ color: chunk.authorized ? "var(--ok)" : "var(--danger)" }}>
          {chunk.authorized ? <Check aria-hidden className="size-3.5" /> : <X aria-hidden className="size-3.5" />}
          {chunk.authorized ? "Authorized" : "Unauthorized"}
        </span>
        {leaked ? <LeakPill /> : null}
      </div>
      {chunk.canaries.length > 0 ? (
        <div className="mt-1 flex flex-wrap gap-1">
          {chunk.canaries.map((c) => (
            <span key={c} className={cn("rounded-sm border px-1.5 font-mono text-mono", leaked ? "border-danger text-danger" : "border-border text-text-2")}>{c}</span>
          ))}
        </div>
      ) : null}
      <p className="mt-1 line-clamp-2 text-meta text-text-2">{chunk.snippet}</p>
    </li>
  );
}
