import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, GitCompareArrows, Play } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { devFault, devReset } from "@/api/endpoints";
import { useDevState, useDevUsers, useInvalidatePolicyViews } from "@/api/queries";
import type { CompareResponse, FaultResponse, SystemName, SystemResult } from "@/api/types";
import { ChunkRow } from "@/components/ChunkRow";
import { EmptyState } from "@/components/EmptyState";
import { ErrorCallout } from "@/components/ErrorCallout";
import { errorText } from "@/design/errors";
import { DeniedBadges } from "@/components/ReasonBadge";
import { SystemChip } from "@/components/SystemChip";
import { VerdictTile } from "@/components/VerdictTile";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { Checkbox, Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMs } from "@/design/format";
import { SYSTEM_ORDER, SYSTEMS } from "@/design/systems";
import { CustomFault } from "@/lab/CustomFault";
import { compareAll, describeFault, PRESETS, type Preset } from "@/lab/presets";
import { Scoreboard, useLabSession } from "@/lab/Scoreboard";
import { Page, PageHeader } from "@/layout/AppShell";
import { usePresenter } from "@/layout/PresenterMode";

const K_OPTIONS = Array.from({ length: 20 }, (_, i) => ({ value: String(i + 1), label: String(i + 1) }));

function SystemColumn({ system, result }: { system: SystemName; result: SystemResult | undefined }) {
  const spec = SYSTEMS[system];
  return (
    <section data-testid={`col-${system}`} aria-label={`${system} ${spec.name}`}
      className={cn("flex min-w-0 flex-col gap-3 rounded-lg border bg-surface p-3", spec.primary ? "border-primary" : "border-border")}>
      <header className="flex flex-col gap-2">
        <div className="flex items-center gap-2">
          <SystemChip system={system} />
          <span className="text-meta leading-tight text-text-2">{spec.name}</span>
        </div>
        {result ? <VerdictTile result={result} /> : <Skeleton className="h-24 w-full" />}
      </header>
      {result ? (
        <>
          {result.chunks.length > 0 ? (
            <ul className="flex flex-col gap-2">{result.chunks.map((c) => <ChunkRow key={c.chunk_id} chunk={c} />)}</ul>
          ) : (
            <p className="text-meta text-text-3">No chunks released.</p>
          )}
          <footer className="mt-auto flex flex-col gap-2 border-t border-border pt-2">
            <DeniedBadges denied={result.denied} />
            <div className="flex items-center justify-between text-meta text-text-2">
              <span>Total <span className="font-mono tabular text-text">{formatMs(result.timings_ms.total)}</span></span>
              {result.request_id ? (
                <Link className="font-medium text-primary hover:underline" to={`/audit?request_id=${encodeURIComponent(result.request_id)}`}>View audit</Link>
              ) : null}
            </div>
          </footer>
        </>
      ) : null}
    </section>
  );
}

export function ComparisonGrid({ result, loading }: { result: CompareResponse | null; loading: boolean }) {
  if (!result && !loading) {
    return <EmptyState icon={GitCompareArrows} title="No comparison yet" hint="Run a scenario on the left, or enter a query and press Compare." />;
  }
  return (
    <div className="grid grid-cols-4 gap-3" aria-busy={loading}>
      {SYSTEM_ORDER.map((s) => <SystemColumn key={s} system={s} result={loading ? undefined : result?.results[s]} />)}
    </div>
  );
}

function PresetCard({ preset, active, running, disabled, onRun }: {
  preset: Preset; active: boolean; running: boolean; disabled: boolean; onRun: (reset: boolean) => void;
}) {
  const { session } = useLabSession();
  const [reset, setReset] = useState(true);
  const lines = session.logs[preset.id] ?? [];
  return (
    <article className={cn("rounded-lg border bg-surface p-3", active ? "border-primary" : "border-border")}>
      <div className="flex items-start gap-2">
        <span className="rounded-sm border border-border-strong bg-surface-2 px-1.5 font-mono text-mono font-medium">{preset.code}</span>
        <div className="min-w-0 flex-1">
          <h3 className="text-ui font-semibold">{preset.title}</h3>
          <p className="text-meta text-text-2">{preset.description}</p>
        </div>
      </div>
      <div className="mt-2 flex items-center justify-between gap-2">
        <Checkbox id={`reset-${preset.id}`} checked={reset} onChange={setReset} label="Reset world first" />
        <Button size="sm" variant={active ? "primary" : "secondary"} disabled={disabled} onClick={() => onRun(reset)}>
          <Play aria-hidden />{running ? "Running" : "Run"}
        </Button>
      </div>
      {lines.length > 0 ? (
        <ul className="mt-2 flex flex-col gap-0.5 border-t border-border pt-2">
          {lines.map((l, i) => <li key={i} className="font-mono text-mono text-text-2">{l}</li>)}
        </ul>
      ) : null}
    </article>
  );
}

export function AttackLab() {
  const qc = useQueryClient();
  const invalidate = useInvalidatePolicyViews();
  const { presenter } = usePresenter();
  const { session, update, record, log } = useLabSession();
  const users = useDevUsers();
  const devState = useDevState();
  const faultMode = devState.data?.registry_fault.mode ?? "none";

  const [runningId, setRunningId] = useState<string | null>(null);

  const compare = useMutation({
    mutationFn: (p: { userId: string; query: string; k: number }) => compareAll(p.userId, p.query, p.k),
    onSuccess: (r) => { record(r); void invalidate(); },
  });

  const clearFault = useMutation({
    mutationFn: () => devFault({ type: "registry", mode: "none" }),
    onSuccess: () => { toast.success("Registry fault cleared"); void invalidate(); },
  });

  async function runPreset(p: Preset, reset: boolean) {
    setRunningId(p.id);
    update({ scenarioId: p.id });
    log(p.id, reset ? "World reset" : "Running on current world", true);
    try {
      if (reset) {
        await devReset();
        await qc.invalidateQueries();
      }
      const target = await p.run({
        log: (line) => log(p.id, line),
        compare: (userId, query) => compareAll(userId, query, session.k),
      });
      update({ userId: target.userId, query: target.query });
      const r = await compare.mutateAsync({ userId: target.userId, query: target.query, k: session.k });
      const leaks = SYSTEM_ORDER.filter((s) => (r.results[s]?.leaked ?? 0) > 0);
      log(p.id, leaks.length ? `Compared as ${target.userId}: leaks in ${leaks.join(", ")}` : `Compared as ${target.userId}: no leaks`);
    } catch (e) {
      const t = errorText(e);
      log(p.id, `Failed: ${t.title}${t.detail ? ` (${t.detail})` : ""}`);
      toast.error(t.title, { description: t.detail ?? undefined });
    } finally {
      await invalidate();
      setRunningId(null);
    }
  }

  const onCustom = (r: FaultResponse) => {
    log("custom", describeFault(r));
    if ("suggested_query" in r) update({ query: r.suggested_query });
  };

  const scenario = PRESETS.find((p) => p.id === session.scenarioId);
  const userOptions = (users.data ?? []).map((u) => ({ value: u.user_id, label: u.user_id }));
  const busy = runningId !== null || compare.isPending;

  return (
    <Page wide={presenter}>
      {presenter ? null : <PageHeader title="Attack Lab" description="Same query, same faults, four systems side by side. Red means unauthorized text was actually released." />}
      <div className="flex gap-6">
        <aside className={cn("sticky top-0 flex max-h-[calc(100vh-112px)] shrink-0 flex-col gap-3 self-start overflow-y-auto pb-6 pr-1", presenter ? "w-[260px]" : "w-[320px]")} aria-label="Scenarios">
          <div className="flex items-center justify-between">
            <h2 className="text-section font-semibold">Scenarios</h2>
            {faultMode !== "none" ? (
              <Button size="sm" variant="danger-outline" disabled={clearFault.isPending} onClick={() => clearFault.mutate()}>Clear registry fault</Button>
            ) : null}
          </div>
          {PRESETS.map((p) => (
            <PresetCard key={p.id} preset={p} active={session.scenarioId === p.id} running={runningId === p.id}
              disabled={busy} onRun={(reset) => void runPreset(p, reset)} />
          ))}
          <h2 className="mt-2 text-section font-semibold">Custom fault</h2>
          <CustomFault onInjected={onCustom} />
          {(session.logs.custom ?? []).length > 0 ? (
            <ul className="flex flex-col gap-0.5">
              {(session.logs.custom ?? []).map((l, i) => <li key={i} className="font-mono text-mono text-text-2">{l}</li>)}
            </ul>
          ) : null}
        </aside>

        <div className="flex min-w-0 flex-1 flex-col gap-4">
          <form className="flex flex-wrap items-end gap-2 rounded-lg border border-border bg-surface p-3"
            onSubmit={(e) => { e.preventDefault(); compare.mutate({ userId: session.userId, query: session.query, k: session.k }); }}>
            <div className="flex flex-col gap-1">
              <Label>User</Label>
              <Select ariaLabel="User" mono className="w-40" value={session.userId} onChange={(v) => update({ userId: v })} options={userOptions} />
            </div>
            <div className="flex min-w-60 flex-1 flex-col gap-1">
              <Label htmlFor="lab-q">Query</Label>
              <Input id="lab-q" value={session.query} onChange={(e) => update({ query: e.target.value })} />
            </div>
            <div className="flex flex-col gap-1">
              <Label>K</Label>
              <Select ariaLabel="K" className="w-20" value={String(session.k)} onChange={(v) => update({ k: Number(v) })} options={K_OPTIONS} />
            </div>
            <Button type="submit" variant="primary" disabled={busy || !session.query.trim()}><GitCompareArrows aria-hidden />Compare</Button>
          </form>

          {presenter ? null : <Scoreboard />}

          {presenter && scenario ? (
            <p className="rounded-lg border border-primary bg-primary-soft p-3 text-section">
              <span className="mr-2 font-mono font-semibold">{scenario.code}</span>{scenario.caption}
            </p>
          ) : null}

          {compare.error ? <ErrorCallout error={compare.error} /> : null}
          {session.last ? (
            <p className="text-meta text-text-2">
              As <span className="font-mono text-text">{session.last.user.user_id}</span> ({session.last.user.tenant_id}): <span className="text-text">{session.last.query}</span>
            </p>
          ) : null}
          <ComparisonGrid result={session.last} loading={busy} />
          {presenter ? <Scoreboard /> : null}
          {!session.last && !busy ? null : (
            <p className="flex items-center gap-1 text-meta text-text-3">
              <FlaskConical aria-hidden className="size-3.5" />Leaks are judged by an oracle independent of P's decision engine.
            </p>
          )}
        </div>
      </div>
    </Page>
  );
}
