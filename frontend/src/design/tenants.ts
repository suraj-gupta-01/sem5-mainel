/** Tenant identity marks: a stable initial on a pale tint of the tenant's own hue, neighbours at
 * least 60 degrees apart. Identity, never status: these stay out of charts and decision pills. */
const KNOWN: Record<string, { ink: string; tint: string }> = {
  F1: { ink: "#17603f", tint: "#e2f2e9" },   // green
  F2: { ink: "#22598f", tint: "#e4eef8" },   // blue
  F3: { ink: "#7c4a0a", tint: "#f6ecdc" },   // amber
  F4: { ink: "#8b2f4b", tint: "#f7e6ec" },   // rose
  F5: { ink: "#4f5b12", tint: "#eef1dc" },   // olive
  PLATFORM: { ink: "#16130e", tint: "#e2d9c6" },
};
const PALETTE = Object.values(KNOWN);

export function tenantTone(tenant: string): { ink: string; tint: string } {
  const known = KNOWN[tenant];
  if (known) return known;
  let h = 0;
  for (const ch of tenant) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return PALETTE[h % PALETTE.length];
}

export function tenantColor(tenant: string): string {
  return tenantTone(tenant).ink;
}
