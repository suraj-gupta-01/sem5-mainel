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
| F7 ledger-registry mismatch (Phase 3) | operator rewrites registry history | reconciler vs ledger → quarantine + alert |
| Insider upload | operator overwrites an SOP via `/ingest` | owner-tenant admin role required |

## Out of scope (v1)
Compromise of the trusted base; side channels through response timing; per-field access inside a
document (PRD Limitation 3).

## OWASP LLM Top 10 (2025) mapping
LLM01 prompt injection → F6 · LLM02 sensitive disclosure → gateway invariant + PII masking (Phase 2) ·
LLM06 excessive agency → model has no tools · LLM08 vector/embedding weaknesses → F1, F2, F4.
