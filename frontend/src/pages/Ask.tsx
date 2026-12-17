import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { isApiError } from "@/api/client";
import { ask, devAudit, devFault, devReset, devToken } from "@/api/endpoints";
import { useDevMode, useDevUsers, useInvalidatePolicyViews } from "@/api/queries";
import type { AskResponse, AuditDecision } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { ErrorCallout } from "@/components/ErrorCallout";
import { FailClosedPanel } from "@/components/FailClosedPanel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { errorText } from "@/design/errors";
import { Page, PageHeader } from "@/layout/AppShell";
import { AnswerBlock, Candidates, Funnel } from "@/trace/TracePanels";
import { funnel, latestPerChunk, stoppedAt } from "@/trace/stages";

const SAMPLES = [
  "What is the clamp bolt torque for the hydraulic press?",
  "What is the service interval for the hydraulic press?",
  "Who won the cricket world cup?",
];

interface Run { r: AskResponse; decisions: AuditDecision[] | null; asker: string }

/** The screen's one question: what did the gateway release for this question, and why was the rest withheld? */
export function Ask() {
  const { subject, signIn } = useAuth();
  const dev = useDevMode() === "on";
  const users = useDevUsers(dev);
  const qc = useQueryClient();
  const invalidate = useInvalidatePolicyViews();
  const [q, setQ] = useState(SAMPLES[0]);
  const [attack, setAttack] = useState<string | null>(null);

  const run = useMutation({
    mutationFn: async ({ question, asker }: { question: string; asker: string }): Promise<Run> => {
      const r = await ask({ question });
      // the audit endpoint exists only on the demo backend; without it the trace shows what the answer carries
      const decisions = await devAudit({ limit: 500, request_id: r.request_id }).then((a) => a.decisions, () => null);
      return { r, decisions, asker };
    },
    onSettled: () => void invalidate(),
  });
  const submit = (question = q, asker = subject?.user_id ?? "") => {
    if (question.trim()) run.mutate({ question: question.trim(), asker });
  };
  // the screen is never empty: the first sample is asked when it opens
  const asked = useRef(false);
  useEffect(() => {
    if (!asked.current && subject) { asked.current = true; submit(); }
  });

  const switchUser = useMutation({
    mutationFn: async (userId: string) => signIn(await devToken(userId)),
    onSuccess: (me) => { qc.removeQueries({ queryKey: ["source"] }); submit(q, me.user_id); },
  });

  // The live thing: break the index, ask again, watch the gateway refuse it.
  const forge = useMutation({
    mutationFn: async (target: { doc: string; tenant: string }) => {
      await devFault({ type: "tamper", doc_id: target.doc, new_tenant: target.tenant });
      return target;
    },
    onSuccess: (t) => { setAttack(`${t.doc} was relabelled as tenant ${t.tenant} in the index.`); submit(); },
    onError: (e) => toast.error(errorText(e).title, { description: errorText(e).detail ?? undefined }),
  });
  const registryDown = useMutation({
    mutationFn: () => devFault({ type: "registry", mode: "down" }),
    onSuccess: () => { setAttack("The policy registry is down."); submit(); },
  });
  const reset = useMutation({
    mutationFn: devReset,
    onSuccess: () => { setAttack(null); qc.removeQueries({ queryKey: ["source"] }); void invalidate(); submit(); },
  });

  const data = run.data;
  const userOptions = (users.data ?? []).map((u) => ({ value: u.user_id, label: `${u.user_id} · ${u.tenant_id}` }));
  const ownTenant = subject?.tenant_id ?? "";
  const cited = data?.r.citations[0]?.doc_id;
  // another tenant's copy of the cited document, relabelled with the asker's tenant: the cross-tenant leak attempt
  const victim = cited && /^F\d+-/.test(cited) && /^F\d+$/.test(ownTenant)
    ? `${ownTenant === "F1" ? "F2" : "F1"}${cited.slice(cited.indexOf("-"))}` : null;

  return (
    <Page>
      <PageHeader title="Ask and trace"
        description={<>Every answer for <span className="text-text">{subject?.user_id}</span> is re-authorized against the policy registry,
          one candidate at a time. Withheld candidates are counted and named here; their text never leaves the gateway.</>}
        action={dev ? <Button onClick={() => reset.mutate()} disabled={reset.isPending}>Reset demo world</Button> : undefined} />

      <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        {dev && subject ? (
          <Select ariaLabel="Ask as" className="h-10 w-52" value={subject.user_id} options={userOptions}
            onChange={(v) => switchUser.mutate(v)} />
        ) : null}
        <Input aria-label="Question" className="h-10 min-w-[260px] flex-1 text-section" value={q} onChange={(e) => setQ(e.target.value)} />
        <Button type="submit" variant="primary" className="h-10 px-5" disabled={!q.trim() || run.isPending}>Ask</Button>
      </form>
      <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-meta text-text-2">
        {SAMPLES.map((s) => (
          <button key={s} type="button" className="hover:text-text hover:underline" onClick={() => { setQ(s); submit(s); }}>{s}</button>
        ))}
      </p>

      {attack ? (
        <div role="status" className="mt-4 flex flex-wrap items-center gap-3 rounded-sm px-3 py-2 text-ui" style={{ background: "var(--warn-soft)", color: "var(--warn)" }}>
          <span>Attack in place: {attack}</span>
          <button type="button" className="ml-auto font-medium underline" onClick={() => reset.mutate()}>Undo with a reset</button>
        </div>
      ) : null}

      <div className="mt-6">
        {run.isPending && !data ? <Loading /> : run.error ? (
          isApiError(run.error) && run.error.code === "AUTHZ_UNAVAILABLE"
            ? <FailClosedPanel onRetry={() => submit()} />
            : <ErrorCallout error={run.error} onRetry={() => submit()} />
        ) : data ? (
          <Trace run={data} dev={dev} victim={victim} ownTenant={ownTenant}
            onForge={(doc) => forge.mutate({ doc, tenant: ownTenant })} onRegistryDown={() => registryDown.mutate()}
            busy={forge.isPending || registryDown.isPending || run.isPending} />
        ) : <Loading idle onAsk={() => submit()} />}
      </div>
    </Page>
  );
}

function Finding({ run }: { run: Run }) {
  const { r, decisions } = run;
  if (!decisions) {
    return <>{r.context.length} chunks reached the model; {r.citations.length} cited.</>;
  }
  const rows = latestPerChunk(decisions.filter((d) => d.system === "P"));
  const withheld = rows.filter((d) => stoppedAt(d) !== null);
  const integrity = withheld.filter((d) => ["TAMPER", "MISMATCH", "MISSING", "QUARANTINED"].includes(d.reason));
  return (
    <>
      The index proposed {rows.length} candidates; {rows.length - withheld.length} passed every gate
      {withheld.length === 0 ? ", so nothing was withheld." : `, ${withheld.length} ${withheld.length === 1 ? "was" : "were"} withheld`}
      {integrity.length > 0 ? <>, {integrity.length} for an integrity fault. <Link className="text-accent hover:underline" to="/integrity">See the quarantine</Link>.</> : withheld.length > 0 ? "." : null}
    </>
  );
}

function Trace({ run, dev, victim, ownTenant, onForge, onRegistryDown, busy }: {
  run: Run; dev: boolean; victim: string | null; ownTenant: string;
  onForge: (doc: string) => void; onRegistryDown: () => void; busy: boolean;
}) {
  const { r, decisions } = run;
  return (
    <div className="flex flex-col gap-6">
      <p className="text-section text-text"><Finding run={run} /></p>
      <div className="grid items-start gap-6 min-[1100px]:grid-cols-[minmax(0,1.7fr)_minmax(320px,1fr)]">
        <div className="flex flex-col gap-6">
          <AnswerBlock r={r} />
          {dev ? (
              <section aria-labelledby="break-h" className="rounded-lg bg-surface-2 p-5">
                <h2 id="break-h" className="text-section font-semibold">Try to break it</h2>
                <p className="mt-1 text-meta text-text-2">Each action changes the demo world, then asks the same question again.</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {victim ? (
                    <Button size="sm" disabled={busy} onClick={() => onForge(victim)}>
                      Relabel {victim} as tenant {ownTenant} in the index
                    </Button>
                  ) : null}
                  <Button size="sm" disabled={busy} onClick={onRegistryDown}>Take the policy registry down</Button>
                </div>
              </section>
            ) : null}
        </div>
        <section aria-labelledby="path-h" className="rounded-lg border border-border p-5">
          <div className="flex items-baseline justify-between gap-2">
            <h2 id="path-h" className="text-section font-semibold">Path of this answer</h2>
            <span className="text-meta text-text-2">Decided at policy epoch <span className="tabular text-text">{r.policy_epoch ?? "—"}</span></span>
          </div>
          {decisions ? <Funnel stages={funnel(decisions, r)} timings={r.timings_ms} /> : (
            <p className="mt-3 text-ui text-text-2">{r.context.length} chunks reached the model and {r.citations.length} were cited. The per-candidate trace needs the demo backend's audit endpoint.</p>
          )}
        </section>
      </div>
      {decisions ? (
        <section aria-labelledby="cand-h">
          <div className="mb-2 flex items-baseline justify-between gap-2">
            <h2 id="cand-h" className="text-section font-semibold">Every candidate the index proposed</h2>
            <span className="text-meta text-text-2">Request <span className="font-mono">{r.request_id.slice(0, 8)}</span> · asked as {run.asker}</span>
          </div>
          <Candidates decisions={decisions} r={r} />
        </section>
      ) : null}
    </div>
  );
}

function Loading({ idle = false, onAsk }: { idle?: boolean; onAsk?: () => void }) {
  if (idle) {
    return (
      <div className="rounded-lg border border-dashed border-border-strong px-4 py-3 text-ui">
        Ask a question to see its answer and the path every candidate took through the gateway.{" "}
        <button type="button" className="text-accent hover:underline" onClick={onAsk}>Ask the first sample</button>
      </div>
    );
  }
  return (
    <div role="status" aria-label="Loading" className="grid gap-6 min-[1100px]:grid-cols-[1.7fr_1fr]">
      <Skeleton className="h-64 w-full" /><Skeleton className="h-64 w-full" />
    </div>
  );
}
