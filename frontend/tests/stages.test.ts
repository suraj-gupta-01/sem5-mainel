import { describe, expect, it } from "vitest";
import type { AskResponse, AuditDecision } from "@/api/types";
import { answerParts, funnel, stoppedAt } from "@/trace/stages";

const dec = (id: number, chunk: string, decision: "ALLOW" | "DENY", reason: string, detail = ""): AuditDecision => ({
  id, ts: 0, request_id: "r", system: "P", user_id: "f2_eng", tenant_id: "F2", chunk_id: chunk, doc_id: chunk.slice(0, 7),
  decision, reason: reason as AuditDecision["reason"], epoch: 1, detail,
});

const answer = (context: string[], cited: string[]): AskResponse => ({
  request_id: "r", answer: "", refused: false, refusal_reason: null, prompt_version: "v", model: "m",
  index_build_id: null, policy_epoch: 1, timings_ms: { total: 1 }, usage: {}, freshness_warnings: [], reranker: "none",
  context, citations: cited.map((c) => ({ chunk_id: c, doc_id: c.slice(0, 7), title: "", revision: "1", section: "",
    page: null, superseded: false, review_due: null, review_overdue: false, doc_type: "manual", draft: false })),
});

describe("stoppedAt", () => {
  it("places each refusal at the gate that makes it", () => {
    expect(stoppedAt(dec(1, "a", "ALLOW", "ALLOW"))).toBeNull();
    expect(stoppedAt(dec(1, "a", "DENY", "POLICY"))).toBe("acl");
    expect(stoppedAt(dec(1, "a", "DENY", "TAMPER", "bad_signature"))).toBe("hint");
    expect(stoppedAt(dec(1, "a", "DENY", "MISMATCH", "tenant_hint=F1 registry_owner=F2"))).toBe("hint");
    expect(stoppedAt(dec(1, "a", "DENY", "MISMATCH", "chunk_doc_binding"))).toBe("binding");
    expect(stoppedAt(dec(1, "a", "DENY", "MISSING", "no_registry_record"))).toBe("registry");
    expect(stoppedAt(dec(1, "a", "DENY", "MISSING", "chunk_not_in_content_store"))).toBe("binding");
    expect(stoppedAt(dec(1, "a", "DENY", "QUARANTINED"))).toBe("registry");
    expect(stoppedAt(dec(1, "a", "DENY", "QUARANTINED", "sibling_integrity_violation"))).toBe("binding");
  });
});

describe("funnel", () => {
  it("counts survivors per gate, keeps the last decision per chunk, and ends at the citations", () => {
    const d = [
      dec(1, "F2-D000-c000", "ALLOW", "ALLOW"),
      dec(2, "F2-D001-c000", "DENY", "TAMPER", "bad_signature"),
      dec(3, "F1-D000-c000", "DENY", "POLICY"),
      dec(4, "F2-D002-c000", "DENY", "POLICY"),
      dec(5, "F2-D002-c000", "ALLOW", "ALLOW"),          // a second search re-decided it
      { ...dec(6, "F2-D009-c000", "DENY", "POLICY"), system: "B1" },  // other systems are ignored
    ];
    const s = funnel(d, answer(["F2-D000-c000", "F2-D002-c000"], ["F2-D000-c000"]));
    expect(s.map((x) => x.count)).toEqual([4, 4, 3, 2, 2, 2, 1]);
    expect(s[2].dropped).toEqual({ TAMPER: 1 });
    expect(s[3].dropped).toEqual({ POLICY: 1 });
  });
});

describe("answerParts", () => {
  it("numbers citation markers by the citation list and leaves unknown brackets as text", () => {
    const p = answerParts("Torque is 368 Nm. [F2-D000-c000] See [note].", ["F2-D000-c000"]);
    expect(p).toEqual([
      { kind: "text", text: "Torque is 368 Nm. " },
      { kind: "cite", n: 1, chunkId: "F2-D000-c000" },
      { kind: "text", text: " See [note]." },
    ]);
  });
});
