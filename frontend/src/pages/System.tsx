import { useMutation, useQueryClient } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { isApiError } from "@/api/client";
import { devConfig, devFault, devReset, getMe } from "@/api/endpoints";
import { useDevState, useHealth, useInvalidatePolicyViews } from "@/api/queries";
import type { ConfigPatch, DevState, RegistryFaultMode } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { DataError } from "@/components/ErrorCallout";
import { errorText } from "@/design/errors";
import { HealthDot } from "@/components/HealthDot";
import { Button } from "@/components/ui/button";
import { Card, SectionTitle } from "@/components/ui/card";
import { cn } from "@/components/ui/cn";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { useLabSession } from "@/lab/Scoreboard";
import { Page, PageHeader } from "@/layout/AppShell";

const MODES: readonly RegistryFaultMode[] = ["none", "down", "timeout", "error", "malformed", "empty"];

type BoolKey = "hmac_enabled" | "auto_quarantine" | "decision_cache" | "sync_refresh";
const SWITCHES: { key: BoolKey; label: string; hint: string }[] = [
  { key: "hmac_enabled", label: "HMAC signatures", hint: "Sign auth attributes in the index; off = ablation" },
  { key: "auto_quarantine", label: "Auto-quarantine", hint: "Isolate documents on integrity violations" },
  { key: "decision_cache", label: "Decision cache", hint: "Cache P decisions keyed by epoch" },
  { key: "sync_refresh", label: "Sync refresh", hint: "Refresh index hints synchronously on policy change" },
];

function NumberField({ id, label, value, min, max, step, onCommit }: {
  id: string; label: string; value: number; min: number; max: number; step?: number; onCommit: (n: number) => void;
}) {
  const [draft, setDraft] = useState(String(value));
  const [seen, setSeen] = useState(value);
  if (seen !== value) { setSeen(value); setDraft(String(value)); }
  const commit = () => {
    const n = Number(draft);
    if (Number.isFinite(n) && n >= min && n <= max && n !== value) onCommit(n);
    else setDraft(String(value));
  };
  return (
    <div className="flex items-center justify-between gap-3">
      <Label htmlFor={id} className="text-ui text-text">{label} <span className="text-meta text-text-3">({min} to {max})</span></Label>
      <Input id={id} type="number" min={min} max={max} step={step ?? 1} className="w-24 font-mono text-mono tabular" value={draft}
        onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />
    </div>
  );
}

function ConfigCard({ state }: { state: DevState }) {
  const invalidate = useInvalidatePolicyViews();
  const m = useMutation({
    mutationFn: (p: ConfigPatch) => devConfig(p),
    onSuccess: async () => { toast.success("Config updated"); await invalidate(); },
    onError: (e) => toast.error(errorText(e).title, { description: errorText(e).detail ?? undefined }),
  });
  const c = state.config;
  return (
    <Card>
      <SectionTitle>Configuration</SectionTitle>
      <div className="flex flex-col gap-3">
        {SWITCHES.map((s) => (
          <div key={s.key} className="flex items-center justify-between gap-3">
            <div><Label htmlFor={`cfg-${s.key}`} className="text-ui text-text">{s.label}</Label><p className="text-meta text-text-3">{s.hint}</p></div>
            <Switch id={`cfg-${s.key}`} checked={c[s.key]} disabled={m.isPending} onChange={(v) => m.mutate({ [s.key]: v })} />
          </div>
        ))}
        <NumberField id="cfg-overfetch" label="Overfetch" value={c.overfetch} min={1} max={10} onCommit={(n) => m.mutate({ overfetch: n })} />
        <NumberField id="cfg-k" label="K" value={c.k} min={1} max={20} onCommit={(n) => m.mutate({ k: n })} />
        <NumberField id="cfg-ttl" label="B3 cache TTL s" value={c.b3_ttl_s} min={0} max={3600} step={0.5} onCommit={(n) => m.mutate({ b3_ttl_s: n })} />
        <div className="flex items-center justify-between gap-3">
          <Label className="text-ui text-text">B3 on registry error</Label>
          <Select ariaLabel="B3 on registry error" mono className="w-48" value={c.b3_on_error}
            onChange={(v) => m.mutate({ b3_on_error: v })} options={[{ value: "deny", label: "deny" }, { value: "fallback_metadata", label: "fallback_metadata" }]} />
        </div>
      </div>
      <div className="mt-4 border-t border-border pt-3">
        <h3 className="mb-2 text-meta font-medium text-text-2">Read-only</h3>
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 font-mono text-mono">
          <dt className="text-text-3">consistency_mode</dt><dd>{c.consistency_mode}</dd>
          <dt className="text-text-3">staleness_ms</dt><dd className="tabular">{c.staleness_ms}</dd>
          <dt className="text-text-3">late_binding</dt><dd>{String(c.late_binding)}</dd>
          <dt className="text-text-3">embedder</dt><dd>{c.embedder}</dd>
        </dl>
      </div>
    </Card>
  );
}

function RegistryFaultCard({ state }: { state: DevState }) {
  const invalidate = useInvalidatePolicyViews();
  const [latency, setLatency] = useState(String(state.registry_fault.latency_ms));
  const m = useMutation({
    mutationFn: (mode: RegistryFaultMode) => devFault({ type: "registry", mode, latency_ms: Number(latency) || 0 }),
    onSuccess: async (_r, mode) => { toast.success(`Registry fault: ${mode}`); await invalidate(); },
    onError: (e) => toast.error(errorText(e).title),
  });
  const current = state.registry_fault.mode;
  return (
    <Card>
      <SectionTitle action={<HealthDot />}>Registry fault</SectionTitle>
      <div role="radiogroup" aria-label="Registry fault mode" className="inline-flex flex-wrap overflow-hidden rounded-sm border border-border-strong">
        {MODES.map((mode) => (
          <button key={mode} type="button" role="radio" aria-checked={current === mode} disabled={m.isPending}
            onClick={() => m.mutate(mode)}
            className={cn("h-9 border-r border-border-strong px-3 font-mono text-mono last:border-r-0",
              current === mode ? (mode === "none" ? "bg-primary text-white" : "bg-danger text-white") : "bg-surface text-text-2 hover:bg-surface-2")}>
            {mode}
          </button>
        ))}
      </div>
      <div className="mt-3 flex items-center gap-2">
        <Label htmlFor="lat">Latency ms</Label>
        <Input id="lat" type="number" min={0} className="w-24 font-mono text-mono" value={latency} onChange={(e) => setLatency(e.target.value)} />
        <span className="text-meta text-text-3">Applied with the next mode change</span>
      </div>
    </Card>
  );
}

function Counters({ state }: { state: DevState }) {
  const items: [string, number][] = [
    ["Documents", state.counts.documents], ["Chunks", state.counts.chunks], ["Open quarantine", state.counts.open_quarantine],
    ["Reindex queue", state.counts.reindex_queue], ["Cache hits", state.cache.hits], ["Cache misses", state.cache.misses],
  ];
  return (
    <Card>
      <SectionTitle>Counters</SectionTitle>
      <div className="grid grid-cols-3 gap-4">
        {items.map(([l, n]) => <div key={l}><div className="text-big font-semibold tabular">{n}</div><div className="text-meta text-text-2">{l}</div></div>)}
      </div>
    </Card>
  );
}

function DangerZone() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { token, signOut } = useAuth();
  const { resetScoreboard } = useLabSession();
  const [open, setOpen] = useState(false);
  const m = useMutation({
    mutationFn: devReset,
    onSuccess: async () => {
      qc.clear();
      resetScoreboard();
      setOpen(false);
      try {
        if (token) await getMe(token);
        toast.success("Demo world reset");
      } catch (e) {
        if (isApiError(e) && e.code === "UNAUTHORIZED") { signOut(); navigate("/signin"); }
      }
    },
    onError: (e) => toast.error(errorText(e).title),
  });
  return (
    <Card className="border-danger">
      <SectionTitle>Danger zone</SectionTitle>
      <div className="flex items-center justify-between gap-4">
        <p className="text-ui text-text-2">Rebuild the seeded 3-factory world: clears faults, quarantine, audit, config and the session scoreboard.</p>
        <Button variant="danger-outline" onClick={() => setOpen(true)}><RotateCcw aria-hidden />Reset demo world</Button>
      </div>
      <ConfirmDialog open={open} onOpenChange={setOpen} danger title="Reset demo world"
        body="Every fault, policy change, quarantine entry and audit record is discarded." confirmLabel="Reset"
        busy={m.isPending} onConfirm={() => m.mutate()} />
    </Card>
  );
}

export function System() {
  const state = useDevState();
  const health = useHealth();
  return (
    <Page>
      <PageHeader title="System" description="Ablation switches, registry outage simulator and demo reset."
        action={health.data?.status === "ok" ? <span className="font-mono text-mono text-text-2">/health ok · epoch #{health.data.epoch}</span> : undefined} />
      {state.isPending ? <SkeletonRows rows={8} /> : state.error ? <DataError error={state.error} onRetry={() => void state.refetch()} /> :
        state.data === null ? null : (
          <div className="grid grid-cols-2 gap-4">
            <ConfigCard state={state.data} />
            <div className="flex flex-col gap-4">
              <RegistryFaultCard state={state.data} />
              <Counters state={state.data} />
            </div>
            <div className="col-span-2"><DangerZone /></div>
          </div>
        )}
    </Page>
  );
}
