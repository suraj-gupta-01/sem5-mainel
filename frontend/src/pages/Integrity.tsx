import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { isApiError } from "@/api/client";
import { devReindex, ledgerReconcile, ledgerVerify, reconcile, recover } from "@/api/endpoints";
import { useDevMode, useDevState, useDocuments, useInvalidatePolicyViews, useQuarantine } from "@/api/queries";
import type { LedgerReconcileReport, LedgerVerify, ReconcileReport } from "@/api/types";
import { EmptyState } from "@/components/EmptyState";
import { DataError, ErrorCallout } from "@/components/ErrorCallout";
import { KeyValue } from "@/components/KeyValue";
import { MonoId } from "@/components/MonoId";
import { ReasonBadge } from "@/components/ReasonBadge";
import { TenantChip } from "@/components/TenantChip";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Tooltip } from "@/components/ui/tooltip";
import { errorText } from "@/design/errors";
import { absoluteTime, relativeTime, safeParse, toKeyValueItems } from "@/design/format";
import { Page, PageHeader } from "@/layout/AppShell";

/** The screen's one question: is any document blocked or out of step with the signed ledger, and what fixes it? */
export function Integrity() {
  const q = useQuarantine();
  const dev = useDevMode();
  const devState = useDevState();
  const invalidate = useInvalidatePolicyViews();
  const [index, setIndex] = useState<{ report: ReconcileReport; at: number } | null>(null);
  const [ledger, setLedger] = useState<{ report: LedgerReconcileReport; at: number } | null>(null);
  const onErr = (e: Error) => toast.error(errorText(e).title, { description: errorText(e).detail ?? undefined });

  const recoverM = useMutation({
    mutationFn: (docId: string) => recover(docId),
    onSuccess: async (r) => {
      if (r.outcome === "restored") toast.success(`${r.doc_id} restored from the trusted stores`);
      else toast.warning(`${r.doc_id}: ${r.outcome.replace(/_/g, " ")}`);
      await invalidate();
    },
    onError: onErr,
  });
  const indexM = useMutation({
    mutationFn: reconcile,
    onSuccess: async (report) => { setIndex({ report, at: Date.now() / 1000 }); await invalidate(); },
  });
  const ledgerM = useMutation({
    mutationFn: ledgerReconcile,
    onSuccess: async (report) => { setLedger({ report, at: Date.now() / 1000 }); await invalidate(); },
    onError: onErr,
  });
  const reindexM = useMutation({
    mutationFn: devReindex,
    onSuccess: async (k) => { toast.success(`Reindex queue processed, ${k} chunk${k === 1 ? "" : "s"} refreshed`); await invalidate(); },
    onError: onErr,
  });

  const open = q.data?.length ?? 0;
  const indexViolations = index ? Object.values(index.report.integrity_violations).reduce((k, ids) => k + (ids?.length ?? 0), 0) : null;

  return (
    <Page>
      <PageHeader title="Integrity"
        description={q.data === undefined ? "Documents whose stored labels disagree with the registry or the ledger stay blocked until recovered."
          : open === 0 ? "Nothing is quarantined. Every document the gateway has checked agrees with the registry."
            : `${open} document${open === 1 ? " is" : "s are"} quarantined and blocked for every user until recovered.`}
        action={<>
          {dev === "on" ? <Button disabled={reindexM.isPending} onClick={() => reindexM.mutate()}>Process reindex queue</Button> : null}
          <Button disabled={indexM.isPending} onClick={() => indexM.mutate()}>Check the index</Button>
          <Button variant="primary" disabled={ledgerM.isPending} onClick={() => ledgerM.mutate()}>Check against the ledger</Button>
        </>} />

      <section aria-label="Integrity status" className="mb-6 grid rounded-lg border border-border min-[900px]:grid-cols-4">
        <Stat label="Quarantined now" value={q.data === undefined ? "—" : String(open)} bad={open > 0} />
        <Stat label="Waiting to be reindexed" value={devState.data ? String(devState.data.counts.reindex_queue) : "—"} />
        <Stat label="Index check" value={indexViolations === null ? "—" : `${indexViolations} violation${indexViolations === 1 ? "" : "s"}`}
          note={index ? <>{index.report.scanned} chunks · <When at={index.at} /></> : "Not run this session"} bad={(indexViolations ?? 0) > 0} />
        <Stat label="Ledger check" value={ledger ? (ledger.report.ledger_unavailable ? "Unavailable" : `${ledger.report.mismatched.length} mismatched`) : "—"}
          note={ledger ? <>{ledger.report.scanned} documents · <When at={ledger.at} /></> : "Not run this session"}
          bad={!!ledger && (ledger.report.mismatched.length > 0 || ledger.report.ledger_unavailable)} />
      </section>

      {indexM.error ? <div className="mb-4"><ErrorCallout error={indexM.error} onRetry={() => indexM.mutate()} /></div> : null}
      {index && indexViolations ? <Violations report={index.report} /> : null}

      <div className="flex flex-col gap-6">
        <section aria-labelledby="q-h">
          <h2 id="q-h" className="mb-2 text-section font-semibold">Quarantine queue</h2>
          {q.isPending ? <SkeletonRows rows={4} /> : q.error ? <DataError error={q.error} onRetry={() => void q.refetch()} /> :
            q.data.length === 0 ? (
              <EmptyState title="Nothing is quarantined."
                hint="Relabel a document from Ask and trace, or edit the registry outside the API and run the ledger check, to see one arrive." />
            ) : (
              <Table>
                <THead><TR><TH>Document</TH><TH>Reason</TH><TH>Index said</TH><TH>Registry says</TH><TH>Detected</TH><TH><span className="sr-only">Action</span></TH></TR></THead>
                <TBody>
                  {q.data.map((row) => (
                    <TR key={row.q_id}>
                      <TD><MonoId value={row.doc_id} copy /></TD>
                      <TD><ReasonBadge code={row.reason} /></TD>
                      <TD><KeyValue items={toKeyValueItems(safeParse(row.observed))} /></TD>
                      <TD><KeyValue items={toKeyValueItems(safeParse(row.expected))} /></TD>
                      <TD className="text-meta text-text-2"><When at={row.detected_at} /></TD>
                      <TD className="text-right"><Button size="sm" disabled={recoverM.isPending} onClick={() => recoverM.mutate(row.doc_id)}>Recover</Button></TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
        </section>
        <LedgerPanel suggested={q.data?.[0]?.doc_id} />
      </div>
    </Page>
  );
}

function When({ at }: { at: number }) {
  return <Tooltip content={absoluteTime(at)}><span tabIndex={0}>{relativeTime(at)}</span></Tooltip>;
}

function Stat({ label, value, note, bad = false }: { label: string; value: string; note?: React.ReactNode; bad?: boolean }) {
  return (
    <div className="border-border p-4 max-[899px]:border-t max-[899px]:first:border-t-0 min-[900px]:border-l min-[900px]:first:border-l-0">
      <div className="text-meta text-text-2">{label}</div>
      <div className="mt-1 text-[1.714rem] leading-8 tabular" style={{ color: bad ? "var(--danger)" : "var(--text)" }}>{value}</div>
      {note ? <div className="mt-0.5 text-meta text-text-2">{note}</div> : null}
    </div>
  );
}

function Violations({ report }: { report: ReconcileReport }) {
  const rows = Object.entries(report.integrity_violations).filter((e): e is [string, string[]] => (e[1]?.length ?? 0) > 0);
  return (
    <ul className="mb-6 flex flex-col gap-2 rounded-lg bg-danger-soft px-4 py-3">
      {rows.map(([reason, ids]) => (
        <li key={reason} className="flex flex-wrap items-center gap-2 text-ui">
          <ReasonBadge code={reason} count={ids.length} />
          {ids.map((id) => <MonoId key={id} value={id} />)}
        </li>
      ))}
    </ul>
  );
}

/** One document's ledger: does the registry agree with the signed history, and who signed each change? */
function LedgerPanel({ suggested }: { suggested?: string }) {
  const docs = useDocuments();
  const [picked, setPicked] = useState<string | null>(null);
  const docId = picked ?? suggested ?? docs.data?.[0]?.doc_id ?? null;
  const v = useQuery({ queryKey: ["ledger", docId], queryFn: () => ledgerVerify(docId ?? ""), enabled: !!docId, retry: false });
  return (
    <section aria-labelledby="l-h" className="rounded-lg border border-border p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="l-h" className="text-section font-semibold">Ledger for one document</h2>
        {docs.data && docId ? (
          <Select ariaLabel="Document" className="h-8 w-48" mono value={docId} onChange={setPicked}
            options={docs.data.map((d) => ({ value: d.doc_id, label: d.doc_id }))} />
        ) : null}
      </div>
      {!docId ? <p className="text-ui text-text-2">No documents are registered.</p>
        : v.isPending ? <SkeletonRows rows={4} />
          : v.error ? (isApiError(v.error) && v.error.status === 404
            ? <p className="text-ui text-text-2">This backend runs without a ledger. Start it with AUTHZ_RAG_LEDGER=hashchain or fabric.</p>
            : <DataError error={v.error} onRetry={() => void v.refetch()} />)
            : <LedgerView v={v.data} />}
    </section>
  );
}

function LedgerView({ v }: { v: LedgerVerify }) {
  const checks: [string, boolean][] = [
    ["Hash chain unbroken", v.chain_ok], ["Every event signed by its parties", v.signatures_ok], ["Registry agrees with the ledger", v.agrees],
  ];
  return (
    <div className="grid gap-x-10 gap-y-5 min-[1000px]:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      <div>
      <p className="text-ui">
        {v.agrees && v.chain_ok && v.signatures_ok
          ? <>The registry's record of <span className="font-mono">{v.doc_id}</span> matches its signed history on the {v.ledger === "fabric" ? "Fabric" : "hash-chain"} ledger.</>
          : <span className="text-danger">The registry and the ledger disagree about <span className="font-mono">{v.doc_id}</span>. The gateway quarantines it on the next check.</span>}
      </p>
      <ul className="mt-3 flex flex-col gap-1.5">
        {checks.map(([label, ok]) => (
          <li key={label} className="flex items-center justify-between text-ui">
            <span className="text-text-2">{label}</span>
            <span className="rounded-xs px-1.5 text-meta font-medium" style={ok ? { color: "var(--ok)", background: "var(--ok-soft)" } : { color: "var(--danger)", background: "var(--danger-soft)" }}>{ok ? "Yes" : "No"}</span>
          </li>
        ))}
      </ul>
      {Object.keys(v.diff).length > 0 ? (
        <dl className="mt-3 grid grid-cols-[auto_1fr_1fr] gap-x-3 text-meta">
          <dt className="text-text-2">Field</dt><dd className="text-text-2">Registry</dd><dd className="text-text-2">Ledger</dd>
          {Object.entries(v.diff).map(([k, [a, b]]) => (
            <div key={k} className="contents"><dt>{k}</dt><dd className="break-all font-mono">{String(a)}</dd><dd className="break-all font-mono">{String(b)}</dd></div>
          ))}
        </dl>
      ) : null}
      </div>
      <div>
      <h3 className="text-ui font-medium">Signed history, newest first</h3>
      <ol className="mt-1">
        {v.history.slice().reverse().map((e, i) => (
          <li key={`${e.ts}-${i}`} className="border-t border-rule py-2.5 first:border-t-0">
            <div className="flex items-baseline justify-between gap-2 text-ui">
              <span className="first-letter:uppercase">{e.event} · policy v<span className="tabular">{e.policy_version}</span></span>
              <span className="text-ui tabular text-text-2">epoch {e.epoch}</span>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-1.5 text-ui text-text-2">
              Owner <TenantChip tenant={e.owner_tenant} label={false} /> · signed by {e.signers.map(([who]) => who.replace("tenant:", "tenant ")).join(" and ")}
            </div>
            <div className="mt-0.5 text-ui text-text-2">Access list hash <MonoId value={e.acl_hash} muted /></div>
          </li>
        ))}
      </ol>
      </div>
    </div>
  );
}
