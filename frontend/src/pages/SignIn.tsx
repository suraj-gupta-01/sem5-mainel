import { useMutation } from "@tanstack/react-query";
import { KeyRound, Users } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { devToken } from "@/api/endpoints";
import { useDevMode, useDevUsers } from "@/api/queries";
import type { DevUser } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EmptyState } from "@/components/EmptyState";
import { DataError, ErrorCallout } from "@/components/ErrorCallout";
import { TenantChip } from "@/components/TenantChip";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { SkeletonRows } from "@/components/ui/skeleton";

function PasteToken() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [token, setToken] = useState("");
  const m = useMutation({ mutationFn: (t: string) => signIn(t), onSuccess: () => navigate("/ask") });
  return (
    <Card className="mx-auto max-w-[480px]">
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); m.mutate(token.trim()); }}>
        <Label htmlFor="token">Bearer token</Label>
        <Input id="token" className="font-mono text-mono" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" />
        {m.error ? <ErrorCallout error={m.error} /> : null}
        <Button type="submit" variant="primary" disabled={!token.trim() || m.isPending}><KeyRound aria-hidden />Sign in</Button>
      </form>
    </Card>
  );
}

function PersonaGrid() {
  const users = useDevUsers();
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const m = useMutation({
    mutationFn: async (u: DevUser) => signIn(await devToken(u.user_id)),
    onSuccess: () => navigate("/ask"),
  });
  if (users.isPending) return <SkeletonRows rows={6} />;
  if (users.error) return <DataError error={users.error} onRetry={() => void users.refetch()} />;
  if (users.data.length === 0) return <EmptyState icon={Users} title="No users seeded" hint="Reset the demo world from the System page." />;
  const byTenant = new Map<string, DevUser[]>();
  for (const u of users.data) byTenant.set(u.tenant_id, [...(byTenant.get(u.tenant_id) ?? []), u]);
  return (
    <div className="flex flex-col gap-6">
      {m.error ? <ErrorCallout error={m.error} /> : null}
      {[...byTenant.entries()].map(([tenant, list]) => (
        <section key={tenant}>
          <h2 className="mb-2 text-section font-semibold"><TenantChip tenant={tenant} /></h2>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-3">
            {list.map((u) => (
              <button key={u.user_id} type="button" disabled={m.isPending} onClick={() => m.mutate(u)}
                className="flex flex-col items-start gap-1 rounded-lg border border-l-2 border-border bg-surface p-4 text-left transition-colors duration-150 hover:border-primary hover:bg-primary-soft disabled:opacity-60">
                <span className="font-mono text-mono font-medium">{u.user_id}</span>
                <span className="text-meta text-text-2">{u.role}{u.department ? ` · ${u.department}` : ""}</span>
              </button>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

export function SignIn() {
  const dev = useDevMode();
  return (
    <div className="min-h-screen bg-bg">
      <div className="mx-auto max-w-[960px] p-6 pt-12">
        <h1 className="text-page font-semibold">AuthZ Integrity Console</h1>
        <p className="mb-6 mt-1 text-ui text-text-2">
          {dev === "off" ? "Paste a bearer token to sign in." : "Choose a persona. Every query runs with that user's identity."}
        </p>
        {dev === "unknown" ? <SkeletonRows rows={6} /> : dev === "on" ? <PersonaGrid /> : <PasteToken />}
      </div>
    </div>
  );
}

/** Dev-only deep link: /as/<user_id>?to=/evaluation signs in as a demo persona and opens the page.
 * It needs the dev token endpoint, so it does nothing on a production backend. */
export function AsPersona() {
  const { userId = "" } = useParams();
  const [params] = useSearchParams();
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const started = useRef(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const to = params.get("to") ?? "/ask";
    devToken(userId).then(signIn).then(() => navigate(to.startsWith("/") ? to : "/ask", { replace: true }), setError);
  }, [userId, params, signIn, navigate]);
  return <div className="p-6">{error ? <ErrorCallout error={error} /> : <p className="text-ui text-text-2">Signing in as {userId}</p>}</div>;
}
