import { useMutation } from "@tanstack/react-query";
import { MessageSquareText, Search, SearchX } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { isApiError } from "@/api/client";
import { query } from "@/api/endpoints";
import { useDevMode } from "@/api/queries";
import type { QueryRequest } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { ChunkCard } from "@/components/ChunkCard";
import { EmptyState } from "@/components/EmptyState";
import { EpochPill } from "@/components/EpochPill";
import { ErrorCallout } from "@/components/ErrorCallout";
import { FailClosedPanel } from "@/components/FailClosedPanel";
import { DeniedBadges } from "@/components/ReasonBadge";
import { TimingBar } from "@/components/TimingBar";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMs } from "@/design/format";
import { deniedSentence } from "@/design/reason";
import { Page, PageHeader } from "@/layout/AppShell";

const K_OPTIONS = Array.from({ length: 20 }, (_, i) => ({ value: String(i + 1), label: String(i + 1) }));

export function Ask() {
  const { subject } = useAuth();
  const dev = useDevMode();
  const [q, setQ] = useState("hydraulic press torque");
  const [k, setK] = useState("5");
  const m = useMutation({ mutationFn: (body: QueryRequest) => query(body) });
  const submit = () => { if (q.trim()) m.mutate({ query: q.trim(), k: Number(k) }); };

  const data = m.data;
  const deniedTotal = data ? Object.values(data.denied).reduce((n, c) => n + (c ?? 0), 0) : 0;

  return (
    <Page>
      <PageHeader title="Ask" description={`Query as ${subject?.user_id ?? "—"}. Only documents this user may see are released.`} />
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <Input aria-label="Query" className="h-10 flex-1 text-section" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about equipment, procedures, specifications" />
        <Select ariaLabel="K" className="h-10 w-20" value={k} onChange={setK} options={K_OPTIONS} />
        <Button type="submit" variant="primary" className="h-10" disabled={!q.trim() || m.isPending}><Search aria-hidden />Ask</Button>
      </form>

      <div className="mt-6 flex flex-col gap-4">
        {m.isPending ? (
          <div role="status" aria-label="Loading" className="flex flex-col gap-3">
            <Skeleton className="h-10 w-full" />
            {[0, 1, 2].map((i) => <Skeleton key={i} className="h-28 w-full" />)}
          </div>
        ) : m.error ? (
          isApiError(m.error) && m.error.code === "AUTHZ_UNAVAILABLE"
            ? <FailClosedPanel onRetry={submit} />
            : <ErrorCallout error={m.error} onRetry={submit} />
        ) : data ? (
          <>
            <Card className="flex flex-wrap items-center gap-3 py-3">
              <span className="text-ui"><span className="font-semibold tabular">released {data.chunks.length}</span></span>
              <span className="text-text-3">·</span>
              <DeniedBadges denied={data.denied} />
              <span className="text-text-3">·</span>
              <EpochPill epoch={data.epoch} />
              <span className="text-text-3">·</span>
              <span className="text-meta text-text-2">total <span className="font-mono tabular text-text">{formatMs(data.timings_ms.total)}</span></span>
              {dev === "on" ? (
                <Link to={`/audit?request_id=${encodeURIComponent(data.request_id)}`} className="ml-auto text-meta font-medium text-primary hover:underline">
                  View decisions
                </Link>
              ) : null}
            </Card>
            {deniedSentence(data.denied) ? <p className="text-ui text-text-2">{deniedSentence(data.denied)}</p> : null}
            <Card><TimingBar timings={data.timings_ms} /></Card>
            {data.chunks.length === 0 ? (
              <EmptyState icon={SearchX} title={deniedTotal > 0 ? `No authorized results. ${deniedTotal} candidates were denied.` : "No results"}
                hint={deniedTotal > 0 ? "Denied candidates never leave the enforcement boundary." : "Try different terms."} />
            ) : (
              <div className="flex flex-col gap-3">{data.chunks.map((c) => <ChunkCard key={c.chunk_id} chunk={c} />)}</div>
            )}
          </>
        ) : (
          <EmptyState icon={MessageSquareText} title="Ask a question"
            hint="Results show only chunks re-authorized against the policy registry. Denied candidates are counted, never shown." />
        )}
      </div>
    </Page>
  );
}
