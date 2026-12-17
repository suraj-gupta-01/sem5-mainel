import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { source } from "@/api/endpoints";
import type { AskResponse, AuditDecision } from "@/api/types";
import { MonoId } from "@/components/MonoId";
import { ReasonBadge } from "@/components/ReasonBadge";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { formatMs } from "@/design/format";
import { answerParts, GATES, latestPerChunk, stoppedAt, type Stage } from "./stages";

const REFUSALS: Record<string, string> = {
  model_not_found: "The documents this user may read do not answer it.",
  no_authorized_context: "No document this user may read matched the question.",
  low_retrieval_score: "Nothing this user may read was close enough to the question.",
  no_valid_citation: "The draft cited nothing it was given, so it was withheld.",
};

function refusalSentence(reason: string | null): string {
  if (!reason) return "Refused.";
  return REFUSALS[reason] ?? `Refused: ${reason.replace(/_/g, " ")}.`;
}

/** The answer as the user receives it, with numbered citations that open their source. */
export function AnswerBlock({ r }: { r: AskResponse }) {
  const ids = r.citations.map((c) => c.chunk_id);
  const [open, setOpen] = useState<string | null>(ids[0] ?? null);
  return (
    <section aria-labelledby="answer-h" className="rounded-lg border border-border p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="answer-h" className="text-section font-semibold">Answer</h2>
        <span className="text-meta text-text-2">{r.model} · prompt {r.prompt_version}</span>
      </div>
      {r.refused ? (
        <p className="mt-3 text-section text-text">
          {r.answer} <span className="text-text-2">{refusalSentence(r.refusal_reason)}</span>
        </p>
      ) : (
        <p className="mt-3 text-section leading-7 text-text">
          {answerParts(r.answer, ids).map((p, i) => p.kind === "text" ? <span key={i}>{p.text}</span> : (
            <button key={i} type="button" onClick={() => setOpen(p.chunkId)} aria-label={`Show source ${p.n}`}
              className="mx-0.5 rounded-xs px-1 align-[1px] text-meta font-medium text-accent hover:bg-accent-soft">
              [{p.n}]
            </button>
          ))}
        </p>
      )}
      {r.freshness_warnings.length > 0 ? (
        <p className="mt-2 text-meta text-warn">{r.freshness_warnings.join(" ")}</p>
      ) : null}
      {r.citations.length > 0 ? (
        <ol className="mt-5 flex flex-col">
          {r.citations.map((c, i) => (
            <li key={c.chunk_id} className="border-t border-rule py-3">
              <button type="button" className="flex w-full items-start gap-3 text-left" aria-expanded={open === c.chunk_id}
                onClick={() => setOpen(open === c.chunk_id ? null : c.chunk_id)}>
                <span className="w-6 shrink-0 text-ui tabular text-accent">[{i + 1}]</span>
                <span className="min-w-0 flex-1">
                  <span className="block text-ui text-text">{c.title}</span>
                  <span className="mt-0.5 block text-meta text-text-2">
                    {c.doc_type} · revision {c.revision}{c.superseded ? " · superseded" : ""}{c.review_overdue ? " · review overdue" : ""} · <MonoId value={c.chunk_id} muted />
                  </span>
                </span>
              </button>
              {open === c.chunk_id ? <SourceText chunkId={c.chunk_id} /> : null}
            </li>
          ))}
        </ol>
      ) : null}
    </section>
  );
}

function SourceText({ chunkId }: { chunkId: string }) {
  const q = useQuery({ queryKey: ["source", chunkId], queryFn: () => source(chunkId), retry: false });
  if (q.isPending) return <div className="ml-9 mt-2"><Skeleton className="h-16 w-full" /></div>;
  if (q.error) return <p className="ml-9 mt-2 text-meta text-text-2">Could not load the source. It was checked against the registry again and refused.</p>;
  return (
    <blockquote className="ml-9 mt-2 rounded-sm bg-surface-2 px-3 py-2 text-ui leading-6 text-text">
      {q.data.text}
      <footer className="mt-1 text-meta text-text-2">Loaded from the content store after a fresh registry check, not from the index.</footer>
    </blockquote>
  );
}

/** The signature element: the candidate funnel, one bar per gate, the dropped candidates named by reason. */
export function Funnel({ stages, timings }: { stages: Stage[]; timings: AskResponse["timings_ms"] }) {
  const max = Math.max(1, stages[0]?.count ?? 1);
  return (
    <ol className="flex flex-col">
      {stages.map((s, i) => {
        const dropped = Object.entries(s.dropped);
        return (
          <li key={s.id} className="py-2.5">
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-ui text-text">{s.label}</span>
              <span className="text-section tabular text-text">{s.count}</span>
            </div>
            <div className="mt-1.5 h-1.5 rounded-full bg-rule">
              <div className="h-1.5 rounded-full" style={{ width: `${(s.count / max) * 100}%`, background: i === 0 ? "var(--chart-base)" : "var(--chart-1)" }} />
            </div>
            {dropped.length > 0 ? (
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-meta text-text-2">
                Withheld {dropped.reduce((n, [, c]) => n + c, 0)}: {dropped.map(([code, n]) => <ReasonBadge key={code} code={code} count={n} />)}
              </div>
            ) : null}
          </li>
        );
      })}
      <li className="mt-2 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 border-t border-rule pt-3 text-meta text-text-2 tabular">
        <span>Read policy epoch</span><span className="text-right">{formatMs(timings.epoch)}</span>
        <span>Search the index</span><span className="text-right">{formatMs(timings.search)}</span>
        <span>Authorize and bind</span><span className="text-right">{formatMs((timings.decide ?? 0) + (timings.fetch ?? 0))}</span>
        <span>Generate and check citations</span><span className="text-right">{formatMs((timings.generate ?? 0) + (timings.cite_check ?? 0))}</span>
        <span className="text-text">Total</span><span className="text-right text-text">{formatMs(timings.total)}</span>
      </li>
    </ol>
  );
}

function fate(d: AuditDecision, r: AskResponse): string {
  const gate = stoppedAt(d);
  if (gate) return `Stopped at ${GATES.find((g) => g.id === gate)?.short.toLowerCase()}`;
  if (r.citations.some((c) => c.chunk_id === d.chunk_id)) return "Cited";
  if (r.context.includes(d.chunk_id)) return "Given to the model";
  return "Allowed, beyond the top k";
}

/** Every candidate, allowed or not. Denied rows show ids and reasons only: their text never leaves the gateway. */
export function Candidates({ decisions, r }: { decisions: AuditDecision[]; r: AskResponse }) {
  const rows = latestPerChunk(decisions.filter((d) => d.system === "P"));
  return (
    <Table>
      <THead>
        <TR>
          <TH>Chunk</TH><TH className="max-[767px]:hidden">Document</TH><TH>Decision</TH><TH>What happened</TH><TH className="max-[899px]:hidden">Detail</TH><TH className="text-right max-[767px]:hidden">Epoch</TH>
        </TR>
      </THead>
      <TBody>
        {rows.map((d) => (
          <TR key={d.chunk_id}>
            <TD className="whitespace-nowrap"><MonoId value={d.chunk_id} /></TD>
            <TD className="max-[767px]:hidden"><MonoId value={d.doc_id ?? "—"} muted /></TD>
            <TD><ReasonBadge code={d.reason} /></TD>
            <TD className="text-ui">{fate(d, r)}</TD>
            <TD className="max-w-[280px] truncate text-meta text-text-2 max-[899px]:hidden" title={d.detail}>{d.detail || "—"}</TD>
            <TD className="text-right tabular text-text-2 max-[767px]:hidden">{d.epoch ?? "—"}</TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}
