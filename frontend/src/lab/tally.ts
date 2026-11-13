import type { CompareResponse, SystemName } from "@/api/types";
import { SYSTEM_ORDER } from "@/design/systems";

export interface Tally { leaked: number; canaries: string[]; runs: number }
export type Tallies = Record<SystemName, Tally>;

export const emptyTallies = (): Tallies => ({
  B1: { leaked: 0, canaries: [], runs: 0 }, B2: { leaked: 0, canaries: [], runs: 0 },
  B3: { leaked: 0, canaries: [], runs: 0 }, P: { leaked: 0, canaries: [], runs: 0 },
});

export function addToTally(t: Tallies, r: CompareResponse): Tallies {
  const next = { ...t };
  for (const s of SYSTEM_ORDER) {
    const res = r.results[s];
    if (!res) continue;
    const prev = next[s];
    next[s] = {
      leaked: prev.leaked + res.leaked,
      canaries: Array.from(new Set([...prev.canaries, ...res.canaries_exposed])),
      runs: prev.runs + 1,
    };
  }
  return next;
}
