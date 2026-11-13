import { useMutation } from "@tanstack/react-query";
import { FileText, Plus, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { grant, ingest, reassign, revoke } from "@/api/endpoints";
import { useDevUsers, useDevMode, useDocuments, useInvalidatePolicyViews } from "@/api/queries";
import type { AclChange, AclEntry, DocumentRow, IngestOutcome, IngestRequest, PrincipalType } from "@/api/types";
import { isPlatform, useAuth } from "@/auth/useAuth";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { EmptyState } from "@/components/EmptyState";
import { DataError, ErrorCallout } from "@/components/ErrorCallout";
import { errorText } from "@/design/errors";
import { MonoId } from "@/components/MonoId";
import { ReasonBadge } from "@/components/ReasonBadge";
import { TenantChip } from "@/components/TenantChip";
import { Button } from "@/components/ui/button";
import { Dialog, Sheet } from "@/components/ui/dialog";
import { Input, Label, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Page, PageHeader } from "@/layout/AppShell";

const PRINCIPALS: readonly PrincipalType[] = ["tenant", "department", "role", "user"];

function epochToast(epoch: number) {
  toast(`Policy updated · epoch #${epoch}`, { className: "toast-info" });
}

export function AclChip({ entry }: { entry: AclEntry }) {
  return (
    <span className="inline-flex h-6 items-center gap-1 rounded-sm border border-border bg-surface-2 px-1.5 font-mono text-mono">
      <span className="text-text-3">{entry.principal_type}</span>{entry.principal_id}
    </span>
  );
}

function StatusBadge({ status }: { status: DocumentRow["status"] }) {
  if (status === "quarantined") return <ReasonBadge code="QUARANTINED" />;
  if (status === "retired") return <ReasonBadge code="RETIRED" />;
  return (
    <span className="inline-flex h-6 items-center rounded-full border px-2 text-meta font-medium"
      style={{ color: "var(--ok)", background: "var(--ok-soft)", borderColor: "var(--ok)" }}>Active</span>
  );
}

function useTenantOptions() {
  const users = useDevUsers(useDevMode() === "on");
  const docs = useDocuments();
  const set = new Set<string>([...(users.data ?? []).map((u) => u.tenant_id), ...(docs.data ?? []).map((d) => d.owner_tenant)]);
  set.delete("PLATFORM");
  return [...set].sort().map((t) => ({ value: t, label: t }));
}

function AclDrawer({ doc, onClose }: { doc: DocumentRow; onClose: () => void }) {
  const { subject } = useAuth();
  const invalidate = useInvalidatePolicyViews();
  const tenantOptions = useTenantOptions();
  const [pType, setPType] = useState<PrincipalType>("department");
  const [pId, setPId] = useState("");
  const [toRemove, setToRemove] = useState<AclEntry | null>(null);
  const [reassignOpen, setReassignOpen] = useState(false);
  const [newOwner, setNewOwner] = useState("");

  const onDone = async ({ epoch }: { epoch: number }) => { epochToast(epoch); await invalidate(); };
  const onErr = (e: Error) => toast.error(errorText(e).title, { description: errorText(e).detail ?? undefined });

  const grantM = useMutation({ mutationFn: (b: AclChange) => grant(b), onSuccess: async (r) => { await onDone(r); setPId(""); }, onError: onErr });
  const revokeM = useMutation({ mutationFn: (b: AclChange) => revoke(b), onSuccess: async (r) => { await onDone(r); setToRemove(null); }, onError: onErr });
  const reassignM = useMutation({
    mutationFn: (owner: string) => reassign({ doc_id: doc.doc_id, new_owner: owner, acl: [{ doc_id: doc.doc_id, principal_type: "tenant", principal_id: owner }] }),
    onSuccess: async (r) => { await onDone(r); setReassignOpen(false); },
    onError: onErr,
  });

  return (
    <Sheet open onOpenChange={(v) => { if (!v) onClose(); }} title={<MonoId value={doc.doc_id} full />}
      description={<span className="inline-flex items-center gap-2">Owner <TenantChip tenant={doc.owner_tenant} /> · policy v<span className="font-mono">{doc.policy_version}</span></span>}>
      <h3 className="mb-2 text-section font-semibold">Access list</h3>
      {doc.acl.length === 0 ? <p className="text-meta text-text-3">Empty ACL: nobody is permitted.</p> : (
        <ul className="flex flex-col gap-1">
          {doc.acl.map((e) => (
            <li key={`${e.principal_type}:${e.principal_id}`} className="flex items-center justify-between rounded-sm border border-border px-2 py-1">
              <AclChip entry={e} />
              <Button size="icon" variant="ghost" aria-label={`Revoke ${e.principal_type} ${e.principal_id}`} onClick={() => setToRemove(e)}>
                <Trash2 aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      )}

      <form className="mt-4 flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); grantM.mutate({ doc_id: doc.doc_id, principal_type: pType, principal_id: pId.trim() }); }}>
        <h3 className="text-section font-semibold">Grant access</h3>
        <div className="flex gap-2">
          <Select ariaLabel="Principal type" mono className="w-36" value={pType} onChange={setPType} options={PRINCIPALS.map((p) => ({ value: p, label: p }))} />
          <Input aria-label="Principal ID" className="font-mono text-mono" placeholder="F1:maintenance" value={pId} onChange={(e) => setPId(e.target.value)} />
        </div>
        <Button type="submit" variant="primary" disabled={!pId.trim() || grantM.isPending}><Plus aria-hidden />Grant</Button>
      </form>

      {isPlatform(subject?.role) ? (
        <div className="mt-6 border-t border-border pt-4">
          <h3 className="mb-2 text-section font-semibold">Reassign owner</h3>
          <p className="mb-2 text-meta text-text-2">The ACL is replaced with tenant-wide access for the new owner.</p>
          <div className="flex gap-2">
            <Select ariaLabel="New owner" mono className="flex-1" value={newOwner || undefined} onChange={setNewOwner}
              placeholder="Choose tenant" options={tenantOptions.filter((t) => t.value !== doc.owner_tenant)} />
            <Button disabled={!newOwner} onClick={() => setReassignOpen(true)}>Reassign</Button>
          </div>
        </div>
      ) : null}

      <ConfirmDialog open={toRemove !== null} onOpenChange={(v) => { if (!v) setToRemove(null); }} danger
        title="Revoke access"
        body={toRemove ? <>Remove <span className="font-mono">{toRemove.principal_type} {toRemove.principal_id}</span> from <span className="font-mono">{doc.doc_id}</span>. Takes effect on the next query.</> : null}
        confirmLabel="Revoke" busy={revokeM.isPending}
        onConfirm={() => { if (toRemove) revokeM.mutate({ doc_id: doc.doc_id, ...toRemove }); }} />
      <ConfirmDialog open={reassignOpen} onOpenChange={setReassignOpen} danger title="Reassign owner"
        body={<>Move <span className="font-mono">{doc.doc_id}</span> from <span className="font-mono">{doc.owner_tenant}</span> to <span className="font-mono">{newOwner}</span>. Index entries become stale until reindexed.</>}
        confirmLabel="Reassign" busy={reassignM.isPending} onConfirm={() => reassignM.mutate(newOwner)} />
    </Sheet>
  );
}

function UploadDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const { subject } = useAuth();
  const invalidate = useInvalidatePolicyViews();
  const [docId, setDocId] = useState("");
  const [tenant, setTenant] = useState(subject?.tenant_id === "PLATFORM" ? "F1" : subject?.tenant_id ?? "F1");
  const [text, setText] = useState("");
  const [rejected, setRejected] = useState<string | null>(null);
  const tenantOptions = useTenantOptions();
  const m = useMutation({
    mutationFn: (b: IngestRequest) => ingest(b),
    onSuccess: async ({ httpStatus, result }: IngestOutcome) => {
      if (httpStatus === 200) {
        toast.success(`Indexed ${docId} · ${result.chunks} chunk${result.chunks === 1 ? "" : "s"}`);
      } else if (httpStatus === 202) {
        toast(`Quarantined ${docId}`, { description: result.reason ?? undefined, className: "toast-quarantine" });
      } else {
        setRejected(result.reason ?? "rejected");
        return;
      }
      await invalidate();
      onOpenChange(false);
      setDocId(""); setText(""); setRejected(null);
    },
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Upload document" width={560}
      description="The document must already be registered. A label that disagrees with the registry is quarantined."
      footer={<>
        <Button onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button variant="primary" disabled={!docId.trim() || !text.trim() || m.isPending}
          onClick={() => { setRejected(null); m.mutate({ doc_id: docId.trim(), text, declared_tenant: tenant }); }}>
          <Upload aria-hidden />Upload
        </Button>
      </>}>
      <div className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-2">
          <div className="flex flex-col gap-1"><Label htmlFor="up-id">Doc ID</Label>
            <Input id="up-id" className="font-mono text-mono" value={docId} onChange={(e) => setDocId(e.target.value)} placeholder="F2-D000" /></div>
          <div className="flex flex-col gap-1"><Label>Declared tenant</Label>
            <Select ariaLabel="Declared tenant" mono value={tenant} onChange={setTenant} options={tenantOptions} /></div>
        </div>
        <div className="flex flex-col gap-1"><Label htmlFor="up-text">Text</Label>
          <Textarea id="up-text" rows={6} value={text} onChange={(e) => setText(e.target.value)} /></div>
        {rejected ? (
          <div role="alert" className="rounded-sm border p-2 text-meta" style={{ borderColor: "var(--warn)", background: "var(--warn-soft)" }}>
            Rejected: <span className="font-mono">{rejected}</span>
          </div>
        ) : null}
        {m.error ? <ErrorCallout error={m.error} /> : null}
      </div>
    </Dialog>
  );
}

export function Policies() {
  const docs = useDocuments();
  const [selected, setSelected] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const doc = docs.data?.find((d) => d.doc_id === selected) ?? null;

  return (
    <Page>
      <PageHeader title="Policies" description="The registry is the source of truth. Every change bumps the epoch and applies on the next query."
        action={<Button variant="primary" onClick={() => setUploadOpen(true)}><Upload aria-hidden />Upload document</Button>} />
      {docs.isPending ? <SkeletonRows rows={8} /> : docs.error ? <DataError error={docs.error} onRetry={() => void docs.refetch()} /> :
        docs.data.length === 0 ? <EmptyState icon={FileText} title="No documents" hint="Documents registered for your tenant appear here." /> : (
          <Table>
            <THead><TR><TH>Doc ID</TH><TH>Owner</TH><TH>Classification</TH><TH>Policy version</TH><TH>Status</TH><TH>ACL</TH><TH><span className="sr-only">Actions</span></TH></TR></THead>
            <TBody>
              {docs.data.map((d) => (
                <TR key={d.doc_id} className="cursor-pointer hover:bg-surface-2" onClick={() => setSelected(d.doc_id)}>
                  <TD><MonoId value={d.doc_id} copy /></TD>
                  <TD><TenantChip tenant={d.owner_tenant} /></TD>
                  <TD className="text-text-2">{d.classification}</TD>
                  <TD className="font-mono text-mono">{d.policy_version}</TD>
                  <TD><StatusBadge status={d.status} /></TD>
                  <TD><span className="flex flex-wrap gap-1">{d.acl.map((e) => <AclChip key={`${e.principal_type}:${e.principal_id}`} entry={e} />)}</span></TD>
                  <TD><Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); setSelected(d.doc_id); }}>Edit ACL</Button></TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )}
      {doc ? <AclDrawer key={doc.doc_id} doc={doc} onClose={() => setSelected(null)} /> : null}
      <UploadDialog open={uploadOpen} onOpenChange={setUploadOpen} />
    </Page>
  );
}
