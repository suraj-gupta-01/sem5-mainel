import { useMutation } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import { devFault } from "@/api/endpoints";
import { useDevState, useInvalidatePolicyViews } from "@/api/queries";
import { Button } from "@/components/ui/button";

export function FaultBanner() {
  const { data } = useDevState();
  const invalidate = useInvalidatePolicyViews();
  const clear = useMutation({ mutationFn: () => devFault({ type: "registry", mode: "none" }), onSuccess: invalidate });
  const mode = data?.registry_fault.mode;
  if (!mode || mode === "none") return null;
  return (
    <div role="status" className="flex items-center gap-3 border-b px-6 py-2 text-ui"
      style={{ background: "var(--warn-soft)", borderColor: "var(--warn)", color: "var(--text)" }}>
      <TriangleAlert aria-hidden className="size-4 text-warn" />
      <span>Fault injected: registry <span className="font-mono text-mono font-medium">{mode}</span>.</span>
      {data.registry_fault.latency_ms > 0 ? (
        <span className="text-meta text-text-2">Latency <span className="font-mono">{data.registry_fault.latency_ms} ms</span></span>
      ) : null}
      <Button size="sm" className="ml-auto" disabled={clear.isPending} onClick={() => clear.mutate()}>Clear</Button>
    </div>
  );
}
