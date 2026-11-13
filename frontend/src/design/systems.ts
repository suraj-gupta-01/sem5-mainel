import type { SystemName } from "@/api/types";

/** DESIGN.md §2.3. Order is always B1 · B2 · B3 · P. */
export const SYSTEM_ORDER: readonly SystemName[] = ["B1", "B2", "B3", "P"];

export const SYSTEMS: Record<SystemName, { name: string; primary: boolean }> = {
  B1: { name: "Shared index + metadata filter", primary: false },
  B2: { name: "Separate collection per tenant", primary: false },
  B3: { name: "Shared index + naive registry check", primary: false },
  P: { name: "Authorization-integrity layer (ours)", primary: true },
};

export function isSystemName(v: string): v is SystemName {
  return (SYSTEM_ORDER as readonly string[]).includes(v);
}
