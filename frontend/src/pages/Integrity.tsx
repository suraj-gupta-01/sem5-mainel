import { useMutation } from "@tanstack/react-query";
import { Inbox, RefreshCcw, ScanSearch } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { devReindex, reconcile, recover } from "@/api/endpoints";
import { useDevMode, useDevState, useInvalidatePolicyViews, useQuarantine } from "@/api/queries";
import type { ReconcileReport } from "@/api/types";
import { EmptyState } from "@/components/EmptyState";
import { DataError, ErrorCallout } from "@/components/ErrorCallout";
import { errorText } from "@/design/errors";
import { KeyValue } from "@/components/KeyValue";
import { MonoId } from "@/components/MonoId";
import { ReasonBadge } from "@/components/ReasonBadge";
import { Button } from "@/components/ui/button";
import { Card, SectionTitle } from "@/components/ui/card";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Tooltip } from "@/components/ui/tooltip";
import { absoluteTime, relativeTime, safeParse, toKeyValueItems } from "@/design/format";
import { Page, PageHeader } from "@/layout/AppShell";

function Kpi({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <Card>
      <div className="text-meta text-text-2">{label}</div>
      <div className="mt-1 text-big font-semibold tabular">{value}</div>
      {hint ? <div className="text-meta text-text-3">{hint}</div> : null}
    </Card>
  );
}

function ReconcileCard({ report, at }: { report: ReconcileReport; at: number }) {
  const violations = Object.entries(report.integrity_violations).filter((e): e is [string, string[]] => (e[1]?.length ?? 0) > 0);
  return (
    <Card data-testid="reconcile-report">
      <SectionTitle action={<span className="text-meta text-text-3">{absoluteTime(at)}</span>}>Reconciler result</SectionTitle>
      <div className="flex gap-8">
        <div><div className="text-big font-semibold tabular">{report.scanned}</div><div className="text-meta text-text-2">scanned</div></div>
        <div><div className="text-big font-semibold tabular">{report.consistent}</div><div className="text-meta text-text-2">consistent</div></div>
        <div><div className="text-big font-semibold tabular">{violations.reduce((n, [, d]) => n + d.length, 0)}</div><div className="text-meta text-text-2">violations</div></div>
      </div>
      {violations.length > 0 ? (
        <ul className="mt-4 flex flex-col gap-2">
          {violations.map(([reason, ids]) => (
            <li key={reason} className="flex flex-wrap items-center gap-2">
              <ReasonBadge code={reason} count={ids.length} />
              {ids.map((id) => <span key={id} className="rounded-sm border border-border bg-surface-2 px-1.5"><MonoId value={id} /></span>)}
            </li>
          ))}
        </ul>
      ) : <p className="mt-4 text-meta text-text-2">No integrity violations found.</p>}
      <div className="mt-3 text-meta text-text-2">
        Stale entries refreshed: {report.stale_refreshed.length === 0 ? "none" : (
          <span className="inline-flex flex-wrap gap-1">{report.stale_refreshed.map((id) => <MonoId key={id} value={id} />)}</span>
        )}
      </div>
    </Card>
  );
}

export function Integrity() {
  const q = useQuarantine();
  const dev = useDevMode();
  const devState = useDevState();
  const invalidate = useInvalidatePolicyViews();
  const [last, setLast] = useState<{ report: ReconcileReport; at: number } | null>(null);
  const onErr = (e: Error) => toast.error(errorText(e).title, { description: errorText(e).detail ?? undefined });

  const recoverM = useMutation({
    mutationFn: (docId: string) => recover(docId),
    onSuccess: async (r) => {
      if (r.outcome === "restored") toast.success(`Restored ${r.doc_id}`);
      else toast.warning(`${r.doc_id}: ${r.outcome}`);
      await invalidate();
    },
    onError: onErr,
  });
  const reconcileM = useMutation({
    mutationFn: reconcile,
    onSuccess: async (report) => { setLast({ report, at: Date.now() / 1000 }); await invalidate(); },
  });
  const reindexM = useMutation({
    mutationFn: devReindex,
    onSuccess: async (n) => { toast.success(`Reindex queue processed · ${n} chunk${n === 1 ? "" : "s"} refreshed`); await invalidate(); },
    onError: onErr,
  });

  return (
    <Page>
      <PageHeader title="Integrity" description="Documents whose stored labels disagree with the registry stay blocked until recovered."
        action={<>
          {dev === "on" ? <Button disabled={reindexM.isPending} onClick={() => reindexM.mutate()}><RefreshCcw aria-hidden />Process reindex queue</Button> : null}
          <Button variant="primary" disabled={reconcileM.isPending} onClick={() => reconcileM.mutate()}><ScanSearch aria-hidden />Run reconciler</Button>
        </>} />

      <div className="mb-6 grid grid-cols-3 gap-3">
        <Kpi label="Open quarantine" value={q.data?.length ?? "—"} />
        <Kpi label="Reindex queue" value={devState.data?.counts.reindex_queue ?? "—"} hint={dev === "on" ? undefined : "Needs dev backend"} />
        <Kpi label="Last reconcile" value={last ? <Tooltip content={absoluteTime(last.at)}><span tabIndex={0}>{relativeTime(last.at)}</span></Tooltip> : "Never"} hint="This session" />
      </div>

      {reconcileM.error ? <div className="mb-4"><ErrorCallout error={reconcileM.error} onRetry={() => reconcileM.mutate()} /></div> : null}
      {last ? <div className="mb-6"><ReconcileCard report={last.report} at={last.at} /></div> : null}

      <SectionTitle>Quarantine queue</SectionTitle>
      {q.isPending ? <SkeletonRows rows={4} /> : q.error ? <DataError error={q.error} onRetry={() => void q.refetch()} /> :
        q.data.length === 0 ? <EmptyState icon={Inbox} title="Quarantine is empty" hint="Run a mislabel or tamper scenario, or the reconciler, to populate it." /> : (
          <Table>
            <THead><TR><TH>Doc ID</TH><TH>Reason</TH><TH>Observed</TH><TH>Expected</TH><TH>Detected</TH><TH><span className="sr-only">Actions</span></TH></TR></THead>
            <TBody>
              {q.data.map((row) => (
                <TR key={row.q_id}>
                  <TD><MonoId value={row.doc_id} copy /></TD>
                  <TD><ReasonBadge code={row.reason} /></TD>
                  <TD><KeyValue items={toKeyValueItems(safeParse(row.observed))} /></TD>
                  <TD><KeyValue items={toKeyValueItems(safeParse(row.expected))} /></TD>
                  <TD className="text-meta text-text-2">
                    <Tooltip content={absoluteTime(row.detected_at)}><span tabIndex={0}>{relativeTime(row.detected_at)}</span></Tooltip>
                  </TD>
                  <TD><Button size="sm" disabled={recoverM.isPending} onClick={() => recoverM.mutate(row.doc_id)}>Recover</Button></TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )}
    </Page>
  );
}
