import { tenantColor } from "@/design/tenants";

export function TenantChip({ tenant }: { tenant: string }) {
  const c = tenantColor(tenant);
  const mono = tenant === "PLATFORM" ? "P" : tenant.slice(0, 2);
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className="relative inline-flex size-5 items-center justify-center overflow-hidden rounded-sm font-mono text-meta font-semibold"
        style={{ color: c }}>
        <span className="absolute inset-0" style={{ background: c, opacity: 0.15 }} />
        <span className="relative">{mono}</span>
      </span>
      <span className="font-mono text-mono">{tenant}</span>
    </span>
  );
}
