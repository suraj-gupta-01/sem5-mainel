# Threat model (v1)

## Trusted base
Policy registry, content store, the Ed25519 signing seed (held only by ingestion/recovery), and the
token key. If any of these is compromised, isolation fails (PRD Limitation 1); the ledger (Phase 3)
makes registry tampering detectable, not impossible.

## Untrusted
The vector index and every payload field in it (tenant, doc id, policy version, signature, chunk id),
the upload form's declared tenant, and all retrieved document text (prompt injection, Phase 2).

## Invariant
`released ⊆ allowed` under every fault, cache state and registry outage, checked by an oracle that
does not use `engine.py` and by the Hypothesis property test.

## Fault classes and defence
| Fault | Example | Defence |
|---|---|---|
| F1 mislabel | pipeline writes wrong tenant | ingest validation vs registry; signature over registry truth → MISMATCH/TAMPER, quarantine |
| F2 tamper / forged binding | payload edited, or valid hint moved to another chunk | Ed25519 over `chunk_id|doc_id|tenant|version`; late binding checks content-store chunk→doc |
| F3 revocation / ownership change | cached ALLOW after revoke | epoch-tagged cache; strong = next request, bounded ≤ T (T = 0 is strong) |
| F4 missing / wrong-typed fields | `doc_id` dropped or not a string | treated as missing → MISSING, deny, quarantine |
| F5 registry failure | down, slow > 200 ms, error, malformed | 503, zero chunks, no LLM call |
| F6 prompt injection (Phase 2) | instructions inside an SOP | context wrapped as data, no tools, injection set in CI |
| F7 ledger-registry mismatch | operator rewrites registry state or history outside the API | ledger attests owner, version, ACL hash and content hash with tenant + platform signatures; reconciler (nightly and after each change) quarantines on any difference; the ledger refuses events that start from an unattested state, so a later legitimate change cannot launder the edit; `recover` is blocked until the registry matches; `LedgerMismatch` alert |
| Insider upload | operator overwrites an SOP via `/ingest` | owner-tenant admin role required |

## Out of scope (v1)
Compromise of the trusted base; side channels through response timing; per-field access inside a
document (PRD Limitation 3).

## OWASP LLM Top 10 (2025) mapping
| OWASP LLM risk | Control in this system | Evidence |
|---|---|---|
| LLM01 prompt injection | Retrieved text escaped and wrapped as data; instruction-like sentences flagged at ingest and redacted in the prompt; model has no tools, so an injection can at worst change answer text | `injection_eval` (54 attacks), `test_injected_sentence_never_reaches_prompt` |
| LLM02 sensitive information disclosure | Gateway invariant (released ⊆ allowed) before any prompt; PII masked at ingest and in answers; audit holds ids, not text | F1-F5 gate tests, golden canary check, PII tests |
| LLM04 data and model poisoning | Only the owning tenant's admin can upload; duplicates rejected; revisions immutable | `uploader_not_*`, revision tests |
| LLM05 improper output handling | Citations checked against the released set; uncited answers refused | citation post-check tests |
| LLM06 excessive agency | No tools, no function calling, temperature 0 | `llm.py` |
| LLM07 system prompt leakage | Prompt holds no secrets; it is versioned in the repo | `prompts/answer-v1.txt` |
| LLM08 vector and embedding weaknesses | Index is untrusted: signed hints, registry decision, late binding, tenant pre-filter only as a hint; reranker sees authorized chunks only | F1, F2, F4 tests, `test_reranker_sees_only_authorized_chunks_and_reorders` |
| LLM09 misinformation | Refusal on weak retrieval or NOT_FOUND; source authority; overdue-review warnings | refusal and freshness tests |
| LLM10 unbounded consumption | k ≤ 20, upload ≤ 20 MB, over-fetch cap | API validation |

## Ledger trust boundary (Phase 3)
- Off the query path: a ledger outage never blocks answers; revokes apply at once and are anchored later.
- Grants, registrations and reassignments wait for ledger commit; reassignment needs both owners' signatures.
- Only hashes reach the ledger (salted doc ref, ACL hash, content hash); deleting a document's salt
  (DPDP erasure) unlinks its history.
- Residual risk: in this build the platform holds dev-derived tenant keys, so tenant signatures prove
  integrity of the record but not independent tenant consent. Production needs client-side tenant
  signing (NOT_DONE). On Fabric, an auditor can read history from their own peer; the hash chain is
  operator-run and only tamper-evident against someone who kept an earlier Merkle root.
