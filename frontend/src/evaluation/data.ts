/** The committed study (results/v1), read at build time. Every figure on the Evaluation screen is
 * computed here from these rows, never typed in, so the screen cannot drift from the files. */
import manifestJson from "@results/v1/manifest.json";
import securityJson from "@results/v1/security.json";
import summaryJson from "@results/v1/summary.json";

export interface Bound { k: number; n: number; rate: number; lo: number; hi: number; method: string }
export interface LeakRow {
  fault: string; p: number; system: string; n: number; leaks: number; quarantined_docs?: number;
  bound: Bound; availability: number; p50_ms: number; p95_ms: number;
}
export interface AblationRow { ablation: string; fault: string; p: number; n: number; leaks: number; bound: Bound }
export interface RevocationRow { system: string; trials: number; median_ms: number; max_ms: number }
export interface F7Row { p: number; seed: number; targets: number; detected: number; without_reconciler: { P: Bound }; with_reconciler: { P: Bound } }

const security = securityJson as unknown as {
  leaks: LeakRow[]; ablations: AblationRow[]; revocation: RevocationRow[]; f7: F7Row[];
  config: { rates: number[]; seeds: number[]; docs_per_tenant: number; tenants: number; phrasings: number };
};
type Metrics = Record<string, number | string>;
const summary = summaryJson as unknown as {
  retrieval: Record<string, Metrics>; generation: Record<string, Metrics>; performance: Record<string, Metrics>;
  security: { P_leaking_queries: number; P_trials: number; P_upper_bound: number; baseline_leaking_queries: Record<string, number>;
    F6_injection: { attacks: number; success_rate: number; detection_rate: number; false_positive_rate: number; model: string } };
};
export const manifest = manifestJson as { name: string; git_commit: string; git_dirty: boolean; seed: number; started: string; corpus_sha256: string; golden: string };

export const SYSTEMS = ["P", "B3", "B3-open", "B2", "B1"] as const;
export const SYSTEM_NAMES: Record<string, string> = {
  P: "Gateway (this system)",
  B1: "B1 · trusts the index's tenant label",
  B2: "B2 · metadata filter only",
  B3: "B3 · cached ACL check, fails closed",
  "B3-open": "B3 · cached ACL check, fails open",
};
export const FAULTS = ["F1", "F2", "F3", "F4", "F5"] as const;
export const FAULT_NAMES: Record<string, string> = {
  F1: "Mislabelled at ingestion",
  F2: "Index tampered after indexing",
  F3: "Access revoked, index and caches stale",
  F4: "Authorization fields missing",
  F5: "Policy registry failing",
};
export const RATES = security.config.rates;
export const config = security.config;

/** Every query of the study: the clean control run plus F1-F5 at every rate, as summary.json and the paper count them. */
export function totals(system: string): { leaks: number; n: number } {
  return security.leaks.filter((r) => r.system === system)
    .reduce((a, r) => ({ leaks: a.leaks + r.leaks, n: a.n + r.n }), { leaks: 0, n: 0 });
}

/** One fault family for one system, summed over every injection rate and seed. */
export function faultTotal(fault: string, system: string): { leaks: number; n: number } {
  return security.leaks.filter((r) => r.fault === fault && r.system === system)
    .reduce((a, r) => ({ leaks: a.leaks + r.leaks, n: a.n + r.n }), { leaks: 0, n: 0 });
}

export function cell(fault: string, p: number): LeakRow[] {
  return SYSTEMS.map((s) => security.leaks.find((r) => r.fault === fault && r.p === p && r.system === s))
    .filter((r): r is LeakRow => r !== undefined);
}

export const gateway = totals("P");
/** 95% upper bound with zero leaks in n: the rule of three. */
export const gatewayBound = gateway.leaks === 0 ? 3 / gateway.n : summary.security.P_upper_bound;
export const worstBaseline = (["B1", "B2", "B3", "B3-open"] as const)
  .map((s) => ({ system: s, ...totals(s) })).sort((a, b) => b.leaks - a.leaks)[0];

export const ABLATIONS: { id: string; label: string }[] = [
  { id: "full", label: "All defences on" },
  { id: "hmac_off", label: "Signed hints off" },
  { id: "late_binding_off", label: "Late content binding off" },
  { id: "hmac_and_late_binding_off", label: "Both of those off" },
  { id: "auto_quarantine_off", label: "Auto-quarantine off" },
  { id: "cache_off", label: "Decision cache off" },
  { id: "bounded_T100", label: "Bounded staleness, 100 ms" },
  { id: "bounded_T1000", label: "Bounded staleness, 1,000 ms" },
];
export const ABLATION_FAULTS = ["F1", "F2", "F3"] as const;
export function ablation(id: string, fault: string): AblationRow | undefined {
  return security.ablations.find((r) => r.ablation === id && r.fault === fault);
}

export const revocation = security.revocation;

export const f7 = security.f7.reduce((a, r) => ({
  targets: a.targets + r.targets, detected: a.detected + r.detected,
  before: a.before + r.without_reconciler.P.k, beforeN: a.beforeN + r.without_reconciler.P.n,
  after: a.after + r.with_reconciler.P.k,
}), { targets: 0, detected: 0, before: 0, beforeN: 0, after: 0 });

export const injection = summary.security.F6_injection;

export const CONFIGS: { id: string; label: string }[] = [
  { id: "dense_hashing", label: "Dense, hashing embedder" },
  { id: "hybrid_hashing", label: "Hybrid, hashing embedder" },
  { id: "hybrid_bge", label: "Hybrid, BGE embedder" },
  { id: "hybrid_bge_rerank", label: "Hybrid, BGE and reranker" },
];
export const retrieval = summary.retrieval;
export const generation = summary.generation;
export const performance = summary.performance;

export const documents = security.config.docs_per_tenant * security.config.tenants;

// The figures that must agree, checked where they are computed (taste-skill: totals come from the rows).
console.assert(gateway.n === summary.security.P_trials, "gateway trials disagree with summary.json");
console.assert(gateway.leaks === summary.security.P_leaking_queries, "gateway leaks disagree with summary.json");
for (const [s, v] of Object.entries(summary.security.baseline_leaking_queries)) {
  console.assert(totals(s).leaks === v, `${s} leaks disagree with summary.json`);
}
