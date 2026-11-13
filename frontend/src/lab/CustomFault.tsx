import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { devFault, devToken, listDocuments } from "@/api/endpoints";
import { useDevUsers, useInvalidatePolicyViews } from "@/api/queries";
import type { DropField, FaultRequest, FaultResponse, RegistryFaultMode } from "@/api/types";
import { describeFault } from "./presets";
import { errorText } from "@/design/errors";
import { Accordion } from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { Checkbox, Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";

const MODES: readonly RegistryFaultMode[] = ["none", "down", "timeout", "error", "malformed", "empty"];
const FIELDS: readonly DropField[] = ["tenant_id", "policy_version", "sig", "doc_id"];

/** Doc picker list via a platform token (does not change the signed-in identity). */
function usePlatformDocs() {
  return useQuery({
    queryKey: ["documents", "platform"],
    queryFn: async () => listDocuments(await devToken("platform")),
    staleTime: 10_000,
  });
}

function useTenants(): string[] {
  const users = useDevUsers();
  return Array.from(new Set((users.data ?? []).map((u) => u.tenant_id).filter((t) => t !== "PLATFORM")));
}

export function CustomFault({ onInjected }: { onInjected: (r: FaultResponse) => void }) {
  const invalidate = useInvalidatePolicyViews();
  const tenants = useTenants();
  const docs = usePlatformDocs();
  const docOptions = (docs.data ?? []).map((d) => ({ value: d.doc_id, label: d.doc_id }));
  const tenantOptions = tenants.map((t) => ({ value: t, label: t }));

  const m = useMutation({
    mutationFn: (body: FaultRequest) => devFault(body),
    onSuccess: async (r) => {
      toast.success(describeFault(r));
      onInjected(r);
      await invalidate();
    },
    onError: (e) => toast.error(errorText(e).title, { description: errorText(e).detail ?? undefined }),
  });

  const [owner, setOwner] = useState("F1");
  const [declared, setDeclared] = useState("F2");
  const [bypass, setBypass] = useState(false);
  const [tDoc, setTDoc] = useState("F1-D000");
  const [tTenant, setTTenant] = useState("F2");
  const [dDoc, setDDoc] = useState("F1-D000");
  const [fields, setFields] = useState<DropField[]>(["policy_version"]);
  const [mode, setMode] = useState<RegistryFaultMode>("down");
  const [latency, setLatency] = useState("0");

  const row = "flex flex-col gap-1";
  return (
    <Accordion items={[
      {
        value: "mislabel", title: "Mislabel",
        content: (
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); m.mutate({ type: "mislabel", owner, declared, bypass }); }}>
            <div className="grid grid-cols-2 gap-2">
              <div className={row}><Label>True owner</Label><Select ariaLabel="True owner" mono value={owner} onChange={setOwner} options={tenantOptions} /></div>
              <div className={row}><Label>Declared label</Label><Select ariaLabel="Declared label" mono value={declared} onChange={setDeclared} options={tenantOptions} /></div>
            </div>
            <Checkbox id="cf-bypass" checked={bypass} onChange={setBypass} label="Bypass validation (broken pipeline)" />
            <Button type="submit" size="sm" disabled={m.isPending}>Inject</Button>
          </form>
        ),
      },
      {
        value: "tamper", title: "Tamper tenant tag",
        content: (
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); m.mutate({ type: "tamper", doc_id: tDoc, new_tenant: tTenant }); }}>
            <div className={row}><Label>Document</Label><Select ariaLabel="Document to tamper" mono value={tDoc} onChange={setTDoc} options={docOptions} placeholder="Loading" /></div>
            <div className={row}><Label>New tenant</Label><Select ariaLabel="New tenant" mono value={tTenant} onChange={setTTenant} options={tenantOptions} /></div>
            <Button type="submit" size="sm" disabled={m.isPending}>Inject</Button>
          </form>
        ),
      },
      {
        value: "drop", title: "Drop payload fields",
        content: (
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); m.mutate({ type: "drop_fields", doc_id: dDoc, fields }); }}>
            <div className={row}><Label>Document</Label><Select ariaLabel="Document to corrupt" mono value={dDoc} onChange={setDDoc} options={docOptions} placeholder="Loading" /></div>
            <div className="flex flex-wrap gap-3">
              {FIELDS.map((f) => (
                <Checkbox key={f} id={`cf-f-${f}`} label={f} checked={fields.includes(f)}
                  onChange={(on) => setFields((cur) => (on ? [...cur, f] : cur.filter((x) => x !== f)))} />
              ))}
            </div>
            <Button type="submit" size="sm" disabled={m.isPending || fields.length === 0}>Inject</Button>
          </form>
        ),
      },
      {
        value: "registry", title: "Registry fault",
        content: (
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); m.mutate({ type: "registry", mode, latency_ms: Number(latency) || 0 }); }}>
            <div className="grid grid-cols-2 gap-2">
              <div className={row}><Label>Mode</Label><Select ariaLabel="Registry mode" mono value={mode} onChange={setMode} options={MODES.map((x) => ({ value: x, label: x }))} /></div>
              <div className={row}><Label htmlFor="cf-lat">Latency ms</Label><Input id="cf-lat" type="number" min={0} value={latency} onChange={(e) => setLatency(e.target.value)} /></div>
            </div>
            <Button type="submit" size="sm" disabled={m.isPending}>Apply</Button>
          </form>
        ),
      },
    ]} />
  );
}
