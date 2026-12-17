import { tenantTone } from "@/design/tenants";

/** A tenant as itself: its initials on a pale tint of its own hue. */
export function TenantChip({ tenant, label = true }: { tenant: string; label?: boolean }) {
  const t = tenantTone(tenant);
  const mark = tenant === "PLATFORM" ? "P" : tenant.slice(0, 2);
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className="inline-flex h-5 min-w-5 items-center justify-center rounded-xs px-1 text-meta font-semibold"
        style={{ color: t.ink, background: t.tint }}>
        {mark}
      </span>
      {label ? <span className="text-ui">{tenant === "PLATFORM" ? "Platform" : `Tenant ${tenant}`}</span> : null}
    </span>
  );
}
