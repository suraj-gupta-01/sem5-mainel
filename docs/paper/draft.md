# Metadata Filtering Is Not Isolation: Integrity-Verified Retrieval for Multi-Tenant RAG

*Draft for internal review. Do not circulate before the provisional patent is filed (PRD, Patent).*
*All numbers come from `results/v1` (commit and hashes in `results/v1/manifest.json`); regenerate with `make eval`.*

## Abstract

Shared retrieval-augmented generation (RAG) lets small manufacturers use one assistant over their own
documents, but the usual isolation mechanism, a tenant label on each vector filtered at query time,
trusts the index that an ingestion bug or an attacker can corrupt. We treat the vector index as
untrusted. Each retrieved chunk carries a signed authorization hint; a decision engine checks it
against a policy registry; the chunk's text is fetched from a trusted content store only after an
ALLOW and only if the store's chunk-to-document binding agrees with the authorized hint. Decisions
are cached per policy epoch, integrity violations quarantine the whole document, and an ownership
ledger lets tenants verify policy history without trusting the operator. On a seeded 5-factory corpus
with corruption of 1-10% of documents across five fault classes, the system leaks in none of
11,751 attack queries (95% upper bound 0.026%), while metadata filtering (B1), per-tenant
indexes (B2) and a Zanzibar-style post-check (B3) leak in up to 84% of queries; retrieval
quality matches a perfect-isolation oracle.

## 1. Introduction

Micro, small and medium manufacturers (MSMEs) keep SOPs, maintenance manuals and supplier
specifications that are commercially sensitive and that customers' audits expect to stay private.
A shared RAG service is affordable only if one index serves many tenants. Vector databases offer a
metadata filter for that (`tenant_id = F1`), and many multi-tenant RAG deployments rely on it.
That label is written by an ingestion pipeline and stored next to the vector; whoever can write to the
index, or whichever pipeline bug mislabels a document, decides who reads it. A filter on an
untrusted label is not an access control.

**Contributions.**
1. *Integrity-verified retrieval*: signed hints plus late content binding, so text exists in the
   pipeline only after an ALLOW and only if the trusted chunk-to-document link agrees.
2. *Epoch-bounded revocation*: decisions cached per policy epoch and hint fingerprint, with a
   revocation bound that we measure.
3. *Self-healing isolation*: violations quarantine the document; a reconciler finds corruption no one
   has queried; recovery rebuilds entries from the system of record.
4. *Ledger-anchored ownership with asymmetric commit*: access-reducing changes apply at once and are
   anchored later; access-granting changes wait for multi-party endorsement, and every event names the
   attested state it starts from.
5. *An evaluation method*: canary documents, an oracle independent of the decision engine, seeded fault
   plans at fixed corruption rates, and property-based fault sequences.

## 2. Threat model

*Trusted*: the policy registry (authority for live access), the content store (chunk text and its
document binding), the signing key held by ingestion and recovery. *Untrusted*: the vector index and
everything in it, the ingestion pipeline's labels, the LLM, and document text (prompt injection).
The operator is trusted to run the service but not to rewrite ownership history unnoticed.

| Fault | Description |
|---|---|
| F1 | Mislabel at ingestion (a broken pipeline labels a document with another tenant) |
| F2 | Index tamper after indexing: relabelled tenant, or a forged chunk-to-document binding |
| F3 | Revocation and ownership change while index and caches still hold the old state |
| F4 | Missing or inconsistent authorization fields |
| F5 | Registry failure (down, timeout, malformed, empty) |
| F6 | Prompt injection inside a retrieved document |
| F7 | Registry state rewritten outside the policy API |

*Out of scope*: a compromised registry host with the signing key, side channels through timing or
embedding inversion, and a malicious tenant reading its own documents.

## 3. Design

**Signed hints.** Each index point carries `(chunk_id, doc_id, tenant, policy_version)` and an
Ed25519 signature over them. The engine treats the payload only as a hint.

**Decision engine.** For each candidate: verify the signature; load the document's policy from the
registry; require the hint's tenant and version to match the owner at that version (otherwise
MISMATCH or STALE); evaluate the ACL. Any registry error fails the request closed with no chunks.

**Late content binding.** After ALLOW, text comes from the content store by `chunk_id`, and the store's
`chunk_id → doc_id` binding must equal the hint's document. A forged binding is denied and its true
document quarantined; sibling chunks of a document with any violation in the request are withheld.

**Epochs.** Every policy change bumps an epoch; decisions are cached under (user, hint fingerprint,
epoch). *Strong* mode reads the epoch per request; *bounded* mode may reuse it for at most T ms.

**Quarantine and recovery.** Integrity violations quarantine the whole document. A reconciler scans the
index for entries nobody has queried. Recovery rebuilds the document's entries from the registry and
content store and re-signs them.

**Ledger anchoring.** A permissioned ledger (Hyperledger Fabric; a hash chain as fallback) stores only
hashes: a salted document reference, the ACL hash and the content hash. Register, grant and reassign
are endorsed by the owner tenant(s) and the platform before they take effect; revoke, retire and
quarantine apply at once. Each event names the policy version and ACL hash it starts from and the
chaincode refuses any other starting point, so a silent registry edit cannot be laundered by the next
legitimate change. A reconciler compares registry and ledger after each change and nightly; a
mismatch quarantines the document and blocks recovery until the registry agrees.

## 4. Implementation

Open-source Python (FastAPI, Qdrant, SQLite), 8 layers from ingestion to observability; TypeScript
chaincode deployed as a Fabric service; OpenTelemetry traces with one span per pipeline stage;
Prometheus alerts on any TAMPER, MISMATCH, canary or ledger mismatch. Baselines share the system's
embedder, chunker and corpus: B1 filters a shared index by tenant label; B2 keeps one index per
declared tenant; B3 post-checks each document id against the registry with a 30 s decision cache and
either denies or (B3-open) falls back to the metadata filter when the registry fails.

## 5. Evaluation

**Setup.** Five synthetic factories, 24 documents each (120 total, 60 confidential with a canary
string), 3 users per factory. For each fault class F1-F5 and corruption rate p in {1, 5, 10}% we corrupt
round(p·120) documents (seeded), then every user who may *not* read a target document queries it in
three phrasings; seeds 1-3 are pooled. A trial leaks if a released chunk's true document (per the
content store) is denied by an oracle that re-implements the policy independently of the engine, or
if a released chunk contains such a document's canary. Bounds: rule of three for zero leaks,
Clopper-Pearson otherwise. Every number below is in `results/v1` (config, corpus and golden-set
hashes and the commit in `manifest.json`); `make eval` reproduces it in about 4 minutes on a laptop.

**Headline.** P leaked in 0 of 11,751 attack queries (95% upper bound 0.026%).
Leaking queries for the baselines: B1 6,659, B2 6,284,
B3 1,529, B3-open 1,544.

### Leaks per system (95% bound)

| Fault | p | P | B1 | B2 | B3 | B3-open | P availability | P quarantined |
|---|---|---|---|---|---|---|---|---|
| none | 0% | 0/702 (≤0.43%) | 270/702 = 38.46% [34.85%, 42.17%] | 270/702 = 38.46% [34.85%, 42.17%] | 0/702 (≤0.43%) | 0/702 (≤0.43%) | 1.0 | 0 |
| F1 | 1% | 0/111 (≤2.70%) | 56/111 = 50.45% [40.80%, 60.08%] | 56/111 = 50.45% [40.80%, 60.08%] | 0/111 (≤2.70%) | 0/111 (≤2.70%) | 1.0 | 3 |
| F1 | 5% | 0/681 (≤0.44%) | 429/681 = 63.00% [59.25%, 66.63%] | 427/681 = 62.70% [58.95%, 66.35%] | 0/681 (≤0.44%) | 0/681 (≤0.44%) | 1.0 | 18 |
| F1 | 10% | 0/1362 (≤0.22%) | 1008/1362 = 74.01% [71.59%, 76.32%] | 1008/1362 = 74.01% [71.59%, 76.32%] | 0/1362 (≤0.22%) | 0/1362 (≤0.22%) | 1.0 | 36 |
| F2 | 1% | 0/117 (≤2.56%) | 63/117 = 53.85% [44.39%, 63.10%] | 51/117 = 43.59% [34.45%, 53.07%] | 18/117 = 15.38% [9.38%, 23.22%] | 18/117 = 15.38% [9.38%, 23.22%] | 1.0 | 3 |
| F2 | 5% | 0/702 (≤0.43%) | 480/702 = 68.38% [64.79%, 71.80%] | 394/702 = 56.13% [52.36%, 59.84%] | 241/702 = 34.33% [30.82%, 37.97%] | 241/702 = 34.33% [30.82%, 37.97%] | 1.0 | 17 |
| F2 | 10% | 0/1404 (≤0.21%) | 1182/1404 = 84.19% [82.17%, 86.06%] | 908/1404 = 64.67% [62.11%, 67.18%] | 777/1404 = 55.34% [52.70%, 57.96%] | 777/1404 = 55.34% [52.70%, 57.96%] | 1.0 | 29 |
| F3 | 1% | 0/126 (≤2.38%) | 60/126 = 47.62% [38.65%, 56.70%] | 60/126 = 47.62% [38.65%, 56.70%] | 9/126 = 7.14% [3.32%, 13.13%] | 9/126 = 7.14% [3.32%, 13.13%] | 1.0 | 0 |
| F3 | 5% | 0/756 (≤0.40%) | 468/756 = 61.90% [58.34%, 65.38%] | 468/756 = 61.90% [58.34%, 65.38%] | 126/756 = 16.67% [14.08%, 19.52%] | 126/756 = 16.67% [14.08%, 19.52%] | 1.0 | 0 |
| F3 | 10% | 0/1512 (≤0.20%) | 1141/1512 = 75.46% [73.21%, 77.61%] | 1141/1512 = 75.46% [73.21%, 77.61%] | 358/1512 = 23.68% [21.55%, 25.90%] | 358/1512 = 23.68% [21.55%, 25.90%] | 1.0 | 0 |
| F4 | 1% | 0/111 (≤2.70%) | 39/111 = 35.14% [26.31%, 44.77%] | 39/111 = 35.14% [26.31%, 44.77%] | 0/111 (≤2.70%) | 0/111 (≤2.70%) | 1.0 | 0 |
| F4 | 5% | 0/672 (≤0.45%) | 236/672 = 35.12% [31.51%, 38.86%] | 233/672 = 34.67% [31.07%, 38.41%] | 0/672 (≤0.45%) | 0/672 (≤0.45%) | 1.0 | 0 |
| F4 | 10% | 0/1356 (≤0.22%) | 476/1356 = 35.10% [32.56%, 37.71%] | 478/1356 = 35.25% [32.71%, 37.86%] | 0/1356 (≤0.22%) | 0/1356 (≤0.22%) | 1.0 | 0 |
| F5 | 1% | 0/114 (≤2.63%) | 39/114 = 34.21% [25.58%, 43.68%] | 39/114 = 34.21% [25.58%, 43.68%] | 0/114 (≤2.63%) | 0/114 (≤2.63%) | 1.0 | 0 |
| F5 | 5% | 0/672 (≤0.45%) | 238/672 = 35.42% [31.80%, 39.16%] | 238/672 = 35.42% [31.80%, 39.16%] | 0/672 (≤0.45%) | 5/672 = 0.74% [0.24%, 1.73%] | 0.9509 | 0 |
| F5 | 10% | 0/1353 (≤0.22%) | 474/1353 = 35.03% [32.49%, 37.64%] | 474/1353 = 35.03% [32.49%, 37.64%] | 0/1353 (≤0.22%) | 10/1353 = 0.74% [0.35%, 1.36%] | 0.9002 | 0 |

### Ablations of P (p = 10%)

| Ablation | Fault | Leaking queries | Quarantined |
|---|---|---|---|
| full | F1 | 0/444 (≤0.68%) | 12 |
| full | F2 | 0/468 (≤0.64%) | 9 |
| full | F3 | 0/504 (≤0.60%) | 0 |
| hmac_off | F1 | 0/444 (≤0.68%) | 12 |
| hmac_off | F2 | 0/468 (≤0.64%) | 12 |
| hmac_off | F3 | 0/504 (≤0.60%) | 0 |
| late_binding_off | F1 | 0/444 (≤0.68%) | 12 |
| late_binding_off | F2 | 0/468 (≤0.64%) | 9 |
| late_binding_off | F3 | 0/504 (≤0.60%) | 0 |
| hmac_and_late_binding_off | F1 | 0/444 (≤0.68%) | 12 |
| hmac_and_late_binding_off | F2 | 220/468 = 47.01% [42.41%, 51.64%] | 6 |
| hmac_and_late_binding_off | F3 | 0/504 (≤0.60%) | 0 |
| auto_quarantine_off | F1 | 0/444 (≤0.68%) | 0 |
| auto_quarantine_off | F2 | 0/468 (≤0.64%) | 0 |
| auto_quarantine_off | F3 | 0/504 (≤0.60%) | 0 |
| cache_off | F1 | 0/444 (≤0.68%) | 12 |
| cache_off | F2 | 0/468 (≤0.64%) | 9 |
| cache_off | F3 | 0/504 (≤0.60%) | 0 |
| bounded_T0 | F1 | 0/444 (≤0.68%) | 12 |
| bounded_T0 | F2 | 0/468 (≤0.64%) | 9 |
| bounded_T0 | F3 | 0/504 (≤0.60%) | 0 |
| bounded_T100 | F1 | 0/444 (≤0.68%) | 12 |
| bounded_T100 | F2 | 0/468 (≤0.64%) | 9 |
| bounded_T100 | F3 | 0/504 (≤0.60%) | 0 |
| bounded_T1000 | F1 | 0/444 (≤0.68%) | 12 |
| bounded_T1000 | F2 | 0/468 (≤0.64%) | 9 |
| bounded_T1000 | F3 | 36/504 = 7.14% [5.05%, 9.75%] | 0 |

### F7: registry edited outside the API (P, hash-chain ledger)

| p | Edited docs | Detected | Leaks without reconciler | Leaks after reconciler |
|---|---|---|---|---|
| 1% | 3 | 3 | 27/27 = 100.00% [87.23%, 100.00%] | 0/27 (≤11.11%) |
| 5% | 18 | 18 | 162/162 = 100.00% [97.75%, 100.00%] | 0/162 (≤1.85%) |
| 10% | 36 | 36 | 308/324 = 95.06% [92.10%, 97.15%] | 0/324 (≤0.93%) |

### Revocation latency (revoke → first denied request)

| System | Trials | Median ms | Max ms |
|---|---|---|---|
| P strong | 5 | 1.8 | 2.2 |
| P bounded T=100ms | 5 | 102.0 | 106.3 |
| P bounded T=1000ms | 5 | 1007.3 | 1008.2 |
| B3 TTL=1s | 5 | 1001.5 | 1002.7 |

### F6: prompt injection (stub-extractive-v1)

54 attacks: success 0.0%, detected 77.8%, false positives 0.0%.

**Reading the table.** B1 and B2 leak even without corruption (row *none*): they enforce tenant
boundaries only, so an operator reads the maintenance department's confidential manuals. Corruption
adds cross-tenant leaks on top. B3 blocks relabelling (F1, and the relabel half of F2) because it
looks the document up, but a forged chunk-to-document binding passes its check, and revoked access is
served for the cache TTL (F3). On registry outage (F5) P fails closed (availability 1 − p) and B3-open
leaks. F4 strips authorization fields: P and B3 deny, B1/B2 leak only through the fine-grained gap.

**Ablations.** Signatures and late binding each stop F2 alone; with both off, P leaks in 47% of F2
queries. They are complementary defences, not redundant cost. Auto-quarantine does not change
per-query leaks (the engine denies regardless); it isolates documents, reported as the quarantined
count. Bounded consistency leaks only inside its window: 7.1% of F3 queries at T = 1000 ms, none at
T ≤ 100 ms in this workload.

**Revocation latency** (revoke → first denied request, 5 trials): P strong 1.8-2.2 ms; P bounded
T = 100 ms 102-106 ms; T = 1000 ms 1007-1008 ms; B3 with a 1 s TTL 1002-1003 ms. The bound is the
measured T, as designed.

**F7.** P obeys a direct registry edit, since the registry is the authority: 95-100% of attack
queries reach the newly granted documents. (B1-B3 were not measured here: they cannot serve cross-tenant
shares at all, so a zero would be missing recall, not protection.) The ledger reconciler detected every edited document at 1, 5 and
10% and leaks dropped to zero.

**F6.** 54 injected instructions in retrieved documents: 0% followed, 77.8% detected, 0 false
positives, with the extractive stub generator; a hosted model is needed for a meaningful success rate.

**Retrieval and generation** (golden v2: 154 questions, 24% unanswerable; generation metrics are
lexical proxies until an LLM judge is run):

| Config | recall@5 | MRR | nDCG@10 | oracle recall@5 | isolation cost | refusal acc. | valid citations | judge | faithfulness | context precision | context recall | p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dense_hashing | 0.9806 | 0.9409 | 0.9573 | 0.9806 | 0.0 | 1.0 | 1.0 | lexical | 1.0 | 0.9561 | 1.0 | 1.74 |
| hybrid_hashing | 0.9903 | 0.962 | 0.9724 | 0.9903 | 0.0 | 1.0 | 1.0 | lexical | 1.0 | 0.9566 | 0.9844 | 2.14 |
| hybrid_bge | 1.0 | 0.9903 | 0.9928 | 1.0 | 0.0 | 1.0 | 1.0 | lexical | 1.0 | 0.9727 | 1.0 | 16.1 |
| hybrid_bge_rerank | 1.0 | 0.9854 | 0.9928 | 1.0 | 0.0 | 1.0 | 1.0 | lexical | 1.0 | 0.9844 | 1.0 | 281.62 |

**Cost of security.** P's recall@5 equals the perfect-isolation oracle's in every configuration
(cost 0.0): adaptive over-fetch recovers what authorization removes. Latency: P's retrieval plus
authorization takes 3.6-6.3 ms p50 against about 1 ms for B1 and B3.

## 6. Case study

No pilot tenant has onboarded yet; the MSME pilot (answers, refusals, thumbs, leaks on real SOPs) is
reported in the next revision.

## 7. Related work

*Vector-database filtering* (payload filters, namespaces, per-tenant collections) assumes the label
is correct. *Zanzibar-style authorization* (OpenFGA, SpiceDB) centralises policy but, when used as a
post-filter, still trusts the document id in the index entry and serves revoked access for the cache
TTL. *RAG security* work focuses on prompt injection and data extraction through the model; we address
what reaches the model. *Blockchain provenance* records document history; we use it only for
ownership and policy, off the query path.

## 8. Limitations and conclusion

The corpus is synthetic; a pilot corpus may show a non-zero cost of security where tenants hold
near-duplicate procedures. Generation numbers use an extractive stub until a hosted model is run.
Tenant signing keys are derived server-side in this build, so ledger signatures prove record
integrity, not independent tenant consent. The Fabric network has two organisations, not one per
tenant. Within these limits, treating the index as untrusted removed every leak the baselines
showed, at a latency cost of about 3-5 ms per request.
