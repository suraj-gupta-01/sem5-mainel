import type { AskResponse, AuditDecision } from "@/api/types";

/** The gates every candidate passes through, in the order the gateway applies them
 * (engine.check_integrity, then the ACL, then late content binding in gateway._authorize). */
export const GATES = [
  { id: "registry", label: "Registry has an active record", short: "Registry record" },
  { id: "hint", label: "Signed hint matches the registry", short: "Signed hint" },
  { id: "acl", label: "Access list admits this user", short: "Access list" },
  { id: "binding", label: "Content store binds chunk to document", short: "Content binding" },
] as const;

export type GateId = (typeof GATES)[number]["id"];

/** The gate where a decision stopped its candidate, or null when the candidate was allowed. */
export function stoppedAt(d: Pick<AuditDecision, "decision" | "reason" | "detail">): GateId | null {
  if (d.decision === "ALLOW") return null;
  const detail = d.detail ?? "";
  switch (d.reason) {
    case "POLICY":
      return "acl";
    case "TAMPER":
    case "STALE":
      return "hint";
    case "MISMATCH":
      return detail === "chunk_doc_binding" ? "binding" : "hint";
    case "MISSING":
      if (detail === "chunk_not_in_content_store") return "binding";
      return detail === "payload_incomplete" ? "hint" : "registry";
    case "QUARANTINED":
      return detail === "sibling_integrity_violation" ? "binding" : "registry";
    default:
      return "registry";            // RETIRED, FAIL_CLOSED and anything unknown stop at the registry
  }
}

export interface Stage { id: string; label: string; count: number; dropped: Record<string, number> }

/** One decision per candidate: the gateway may search twice (adaptive over-fetch); the last decision wins. */
export function latestPerChunk(decisions: AuditDecision[]): AuditDecision[] {
  const byChunk = new Map<string, AuditDecision>();
  for (const d of [...decisions].sort((a, b) => a.id - b.id)) byChunk.set(d.chunk_id, d);
  return [...byChunk.values()];
}

/** The funnel: how many candidates survive each gate, what each gate dropped and why,
 * then how many reached the model and how many the answer cites. */
export function funnel(decisions: AuditDecision[], answer: AskResponse): Stage[] {
  const rows = latestPerChunk(decisions.filter((d) => d.system === "P"));
  const stages: Stage[] = [{ id: "proposed", label: "Proposed by the index (untrusted)", count: rows.length, dropped: {} }];
  let alive = rows;
  for (const g of GATES) {
    const dropped: Record<string, number> = {};
    alive = alive.filter((d) => {
      if (stoppedAt(d) !== g.id) return true;
      dropped[d.reason] = (dropped[d.reason] ?? 0) + 1;
      return false;
    });
    stages.push({ id: g.id, label: g.label, count: alive.length, dropped });
  }
  const cited = new Set(answer.citations.map((c) => c.chunk_id));
  stages.push({ id: "context", label: "Given to the model", count: answer.context.length, dropped: {} });
  stages.push({ id: "cited", label: "Cited in the answer", count: cited.size, dropped: {} });
  return stages;
}

/** Split an answer into text and citation markers: "[F2-D000-c000]" becomes marker 1. */
export type AnswerPart = { kind: "text"; text: string } | { kind: "cite"; n: number; chunkId: string };

export function answerParts(answer: string, citationIds: string[]): AnswerPart[] {
  const parts: AnswerPart[] = [];
  const re = /\[([A-Za-z0-9_.:-]+)\]/g;
  let last = 0;
  for (let m = re.exec(answer); m; m = re.exec(answer)) {
    const i = citationIds.indexOf(m[1]);
    if (i < 0) continue;
    if (m.index > last) parts.push({ kind: "text", text: answer.slice(last, m.index) });
    parts.push({ kind: "cite", n: i + 1, chunkId: m[1] });
    last = m.index + m[0].length;
  }
  if (last < answer.length) parts.push({ kind: "text", text: answer.slice(last) });
  return parts;
}
