/** DESIGN.md §2.4. Identification marks only, never status. */
const KNOWN: Record<string, string> = {
  F1: "#0F766E",
  F2: "#9333EA",
  F3: "#C2410C",
  PLATFORM: "#334155",
};
const PALETTE = Object.values(KNOWN);

export function tenantColor(tenant: string): string {
  const known = KNOWN[tenant];
  if (known) return known;
  let h = 0;
  for (const ch of tenant) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return PALETTE[h % PALETTE.length];
}
