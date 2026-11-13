import { useVirtualizer } from "@tanstack/react-virtual";
import { ScrollText, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAudit } from "@/api/queries";
import type { AuditDecision } from "@/api/types";
import { EmptyState } from "@/components/EmptyState";
import { DataError } from "@/components/ErrorCallout";
import { JsonViewer } from "@/components/JsonViewer";
import { MonoId } from "@/components/MonoId";
import { ReasonBadge } from "@/components/ReasonBadge";
import { SystemChip } from "@/components/SystemChip";
import { Button } from "@/components/ui/button";
import { Card, SectionTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Tooltip } from "@/components/ui/tooltip";
import { absoluteTime, relativeTime } from "@/design/format";
import { REASONS } from "@/design/reason";
import { SYSTEM_ORDER } from "@/design/systems";
import { Page, PageHeader } from "@/layout/AppShell";

const ALL = "all";
const COLS = "grid grid-cols-[90px_56px_96px_minmax(140px,1.4fr)_minmax(100px,1fr)_72px_150px_72px_minmax(120px,1fr)] items-center gap-2";
const ROW_H = 40;

function Time({ ts }: { ts: number }) {
  return <Tooltip content={absoluteTime(ts)}><span tabIndex={0} className="text-meta text-text-2">{relativeTime(ts)}</span></Tooltip>;
}

function DecisionsTable({ rows, onRequest }: { rows: AuditDecision[]; onRequest: (id: string) => void }) {
  const parentRef = useRef<HTMLDivElement>(null);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parentRef.current, estimateSize: () => ROW_H, overscan: 12 });
  return (
    <div role="table" aria-label="Decisions" aria-rowcount={rows.length} className="overflow-hidden rounded-lg border border-border bg-surface">
      <div role="row" className={`${COLS} h-9 bg-surface-2 px-3 text-meta font-medium text-text-2`}>
        {["Time", "System", "User", "Chunk ID", "Doc ID", "Decision", "Reason", "Epoch", "Request / detail"].map((h) => (
          <span key={h} role="columnheader">{h}</span>
        ))}
      </div>
      <div ref={parentRef} className="max-h-[480px] overflow-auto">
        <div style={{ height: v.getTotalSize(), position: "relative" }}>
          {v.getVirtualItems().map((item) => {
            const d = rows[item.index];
            return (
              <div role="row" key={d.id} className={`${COLS} absolute left-0 right-0 border-b border-border px-3`}
                style={{ height: ROW_H, transform: `translateY(${item.start}px)` }}>
                <span role="cell"><Time ts={d.ts} /></span>
                <span role="cell"><SystemChip system={d.system} /></span>
                <span role="cell" className="truncate font-mono text-mono">{d.user_id}</span>
                <span role="cell" className="truncate"><MonoId value={d.chunk_id} muted /></span>
                <span role="cell" className="truncate">{d.doc_id ? <MonoId value={d.doc_id} /> : <span className="text-text-3">—</span>}</span>
                <span role="cell" className="text-meta font-medium" style={{ color: d.decision === "ALLOW" ? "var(--ok)" : "var(--text-2)" }}>{d.decision}</span>
                <span role="cell"><ReasonBadge code={d.reason} /></span>
                <span role="cell" className="font-mono text-mono tabular">{d.epoch ?? "—"}</span>
                <span role="cell" className="flex min-w-0 items-center gap-2">
                  <button type="button" className="truncate font-mono text-mono text-primary hover:underline" onClick={() => onRequest(d.request_id)} title="Filter to this request">
                    {d.request_id.slice(0, 8)}
                  </button>
                  <span className="truncate font-mono text-meta text-text-3">{d.detail}</span>
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export function Audit() {
  const [params, setParams] = useSearchParams();
  const requestId = params.get("request_id") ?? "";
  const [draft, setDraft] = useState(requestId);
  const [limit, setLimit] = useState("200");
  const [system, setSystem] = useState(ALL);
  const [decision, setDecision] = useState(ALL);
  const [reason, setReason] = useState(ALL);
  const audit = useAudit({ limit: Number(limit), request_id: requestId || undefined });

  const setRequest = (id: string) => {
    setDraft(id);
    if (id) setParams({ request_id: id }); else setParams({});
  };

  const rows = useMemo(() => (audit.data?.decisions ?? []).filter((d) =>
    (system === ALL || d.system === system) && (decision === ALL || d.decision === decision) && (reason === ALL || d.reason === reason),
  ), [audit.data, system, decision, reason]);

  return (
    <Page>
      <PageHeader title="Audit" description="Every allow and deny decision with its reason." />
      <form className="mb-4 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setRequest(draft.trim()); }}>
        <div className="flex min-w-72 flex-1 flex-col gap-1">
          <Label htmlFor="rid">Request ID</Label>
          <div className="flex gap-1">
            <Input id="rid" className="font-mono text-mono" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="All requests" />
            {requestId ? <Button size="icon" variant="ghost" aria-label="Clear request filter" className="h-9 w-9" onClick={() => setRequest("")}><X aria-hidden /></Button> : null}
          </div>
        </div>
        <div className="flex flex-col gap-1"><Label>System</Label>
          <Select ariaLabel="System" className="w-28" value={system} onChange={setSystem} options={[{ value: ALL, label: "All" }, ...SYSTEM_ORDER.map((s) => ({ value: s, label: s }))]} /></div>
        <div className="flex flex-col gap-1"><Label>Decision</Label>
          <Select ariaLabel="Decision" className="w-28" value={decision} onChange={setDecision} options={[{ value: ALL, label: "All" }, { value: "ALLOW", label: "ALLOW" }, { value: "DENY", label: "DENY" }]} /></div>
        <div className="flex flex-col gap-1"><Label>Reason</Label>
          <Select ariaLabel="Reason" className="w-44" value={reason} onChange={setReason} options={[{ value: ALL, label: "All" }, ...Object.values(REASONS).map((r) => ({ value: r.code, label: r.label }))]} /></div>
        <div className="flex flex-col gap-1"><Label>Limit</Label>
          <Select ariaLabel="Limit" className="w-24" value={limit} onChange={setLimit} options={["50", "200", "500", "2000"].map((n) => ({ value: n, label: n }))} /></div>
        <Button type="submit" variant="primary">Apply</Button>
      </form>

      {audit.isPending ? <SkeletonRows rows={8} /> : audit.error ? <DataError error={audit.error} onRetry={() => void audit.refetch()} /> : (
        <div className="flex flex-col gap-6">
          <section>
            <SectionTitle action={<span className="text-meta text-text-2 tabular">{rows.length} shown</span>}>Decisions</SectionTitle>
            {rows.length === 0 ? <EmptyState icon={ScrollText} title="No decisions match" hint="Run a query on Ask or Attack Lab, or clear the filters." /> :
              <DecisionsTable rows={rows} onRequest={setRequest} />}
          </section>
          <section>
            <SectionTitle>Events</SectionTitle>
            {audit.data.events.length === 0 ? <EmptyState icon={ScrollText} title="No events yet" /> : (
              <Card className="p-0">
                <ul>
                  {audit.data.events.map((ev) => (
                    <li key={ev.id} className="grid grid-cols-[90px_200px_1fr] items-start gap-3 border-b border-border px-3 py-2 last:border-b-0">
                      <Time ts={ev.ts} />
                      <span className="w-fit rounded-sm border border-border bg-surface-2 px-1.5 font-mono text-mono">{ev.kind}</span>
                      <JsonViewer value={ev.payload} />
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </section>
        </div>
      )}
      <p className="sticky bottom-0 mt-6 border-t border-border bg-bg py-2 text-meta text-text-2">Audit never stores document text.</p>
    </Page>
  );
}
