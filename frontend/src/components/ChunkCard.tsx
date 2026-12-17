import { useLayoutEffect, useRef, useState } from "react";
import type { QueryChunk } from "@/api/types";
import { MonoId } from "./MonoId";
import { cn } from "./ui/cn";

/** Released text: inside the enforcement boundary (a "Released" label in --ok). */
export function ChunkCard({ chunk }: { chunk: QueryChunk }) {
  const [open, setOpen] = useState(false);
  const [clamped, setClamped] = useState(false);
  const ref = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (el && !open) setClamped(el.scrollHeight > el.clientHeight + 1);
  }, [chunk.text, open]);
  return (
    <article className="rounded-xl bg-surface-2 p-4">
      <header className="mb-2 flex flex-wrap items-center gap-3">
        <span className="inline-flex items-center gap-1.5 text-meta font-medium text-ok"><span aria-hidden className="size-1.5 rounded-full bg-ok" />Released</span>
        <MonoId value={chunk.doc_id} copy />
        <MonoId value={chunk.chunk_id} muted />
        <span className="ml-auto font-mono text-mono text-text-2 tabular">score {chunk.score.toFixed(3)}</span>
      </header>
      <p ref={ref} className={cn("whitespace-pre-wrap text-ui", !open && "line-clamp-6")}>{chunk.text}</p>
      {clamped || open ? (
        <button type="button" className="mt-1 text-meta font-medium text-accent hover:underline" onClick={() => setOpen(!open)}>
          {open ? "Show less" : "Show more"}
        </button>
      ) : null}
    </article>
  );
}
