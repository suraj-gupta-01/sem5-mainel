# Changelog

Format: [Keep a Changelog](https://keepachangelog.com); commits follow Conventional Commits.

## [Unreleased] — Console: the whole workflow on screen

### Added
- Ask and trace (`frontend/src/pages/Ask.tsx`): `/v1/ask` answers with numbered citations that open the
  source text (fetched after a fresh registry check), beside "Path of this answer": the candidate funnel
  from the untrusted index through the registry record, signed hint, access list and content binding
  gates to the model and the citations, with every withheld candidate named by reason. "Try to break it"
  relabels another tenant's copy of the cited document in the index, or takes the registry down, then
  asks again, so the deny, the quarantine and the fail-closed path can be seen live.
- Evaluation (`frontend/src/pages/Evaluation.tsx`): the committed `results/v1` study read at build time;
  every total is summed from the rows and asserted against `summary.json`.
- Integrity: ledger check for one document (chain, signatures, agreement, signed history) and a
  ledger-wide check, next to the quarantine queue.
- `/as/<user>?to=<page>` dev-only deep link that signs in as a demo persona.
- The dev demo backend anchors to the hash-chain ledger by default (`AUTHZ_RAG_LEDGER=none|fabric` overrides).

### Changed
- Visual system: "framed sheet" (taste-skill app style, seed 1890238406); IBM Plex Sans and Mono
  bundled locally; colour only on data and status; tenant identity tints without violet.
- Groq client retries dropped connections and TLS errors as well as 429 and 5xx.

### Fixed
- Production build rendered a blank page: the hand-written chunk map split React across two chunks
  that imported each other. Chunks are now split by package path.

## Phase 4: evaluation and continuous improvement (L8)

### Added
- Security evaluation (L8.3, `security_eval.py`): fault plans F1-F5 at 1%, 5% and 10% of a seeded
  5-factory corpus (120 documents, 60 with canaries), the same corruption and queries for P, B1, B2,
  B3 and a fail-open B3; leaks judged by the independent oracle and canaries; rule-of-three and
  Clopper-Pearson 95% bounds; F7 (registry edited outside the API) with and without the ledger reconciler.
- Ablations of P (HMAC, late binding, auto-quarantine, decision cache, strong vs bounded T in
  {0, 100, 1000} ms) and measured revocation latency for P and B3.
- Golden set v2 (L8.1): 154 questions, 24% unanswerable (`eval/make_golden_v2.py`).
- Retrieval metrics (L8.2): nDCG@10 and MRR@10 on the gateway ranking, a perfect-isolation oracle
  ranking, and the utility cost of security (oracle recall@5 minus P recall@5).
- Generation metrics in the RAGAS style (`judge.py`): faithfulness, answer relevance, context precision
  and recall, by an LLM judge (`--judge llm`) or labelled lexical proxies offline.
- F6 prompt-injection results in the same report.
- One-command study (L8.6): `python -m authz_rag.experiment --config eval/experiment.toml`; manifest with
  seed, config hash, corpus snapshot hash, golden-set hash, git commit.
- Gates (L8.4): `eval/gates.toml` (P leaks, injection success, recall floor and 2-point regression
  against `results/release`, refusal accuracy, valid citations, LLM-judged faithfulness, p95 latency,
  ledger reconciliation) and a CI job that also enforces 85% line coverage on the security core.
- Review queue (L8.5): users may attach their question to feedback; their tenant admin reviews it
  (`/v1/feedback/queue`, `/v1/feedback/{id}/review`); accepted items become golden questions
  (`/v1/golden/candidates`) only for documents the asker may read. The platform operator sees no tenant text.
- Paper draft with results (`docs/paper/draft.md`).

## [Phase 3] — ledger and operations (L7)

### Added
- Ownership ledger (PRD section 7, L5.6): `LedgerAdapter` with `anchor`, `history`, `verify`; hash-chain
  adapter with daily Merkle root; hashes only on chain (salted doc ref, ACL hash, content hash).
- Endorsement: Ed25519 signatures checked by the ledger; register/revise/grant need owner tenant +
  platform, reassign needs old owner + new owner + platform.
- Asymmetric commit: grant, register and reassign are anchored before they take effect (202 queued when
  the ledger is down); revoke, retire, quarantine and recover apply at once and are anchored later.
- Compare-and-swap transitions: every event names the attested state it starts from and the ledger refuses
  any other, so a registry edited outside the API cannot be laundered by a later change (409).
- Ledger reconciler (F7): after each change and on demand; mismatch quarantines with reason `LEDGER`;
  recovery is blocked while the registry and ledger disagree.
- `GET /v1/ledger/verify/{doc_id}`, `GET /v1/ledger/root/{day}`, `POST /v1/ledger/reconcile`; `/v1/policy/*`.
- DPDP erasure helper: deleting a document's salt unlinks its on-chain history.
- Hyperledger Fabric: TypeScript chaincode (same endorsement and transition rules), Node gateway bridge,
  `FabricLedger` adapter, `ledger/fabric/network.sh`; deployed as chaincode-as-a-service (peers need no Docker
  socket) and verified live on a Fabric 2.5.10 test network.
- Observability (L7.1-L7.3): one trace per answer with spans rewrite, retrieve, authorize, bind, rerank,
  prompt build, generate, cite-check (OTLP export); text-free JSON answer log; Prometheus metrics for
  canary leaks, denies by reason, 503s, latency, cache hits, quarantines, refusals, empty retrievals,
  thumbs, tokens, cost, faithfulness, ledger mismatches; `/metrics`; `POST /v1/feedback`.
- Alerts (L7.4): canary leak, TAMPER/MISMATCH, ledger mismatch, 503s, faithfulness, refusals, empty
  retrievals, p95 latency; Alertmanager routing; Grafana dashboard (12 panels).
- Blue-green index (L3.4): queries go through an alias; `POST /v1/index/rebuild` fills a new build from the
  trusted stores, checks it and swaps atomically; `POST /v1/index/rollback`.
- Deployment: Dockerfile; Compose profiles `dev` and `staging`; Qdrant server support; settings from
  `AUTHZ_RAG_*` variables with `_FILE` secrets; `versions.yaml`; `docs/runbooks.md`.
- CI: chaincode tests and deploy-config validation jobs.

### Changed
- Every Qdrant collection is an alias over a physical build (`chunks` → `chunks__0`); rebuild old local indexes.
- New dependencies: `prometheus-client`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`.

## [Phase 2] — retrieval and governance (L4-L6)

### Added
- Hybrid retrieval (L4.1, L3.7): BM25 as Qdrant sparse vectors (IDF modifier) in the same collection as
  the dense vectors; reciprocal rank fusion over point ids. `Settings.hybrid` (default on).
- Adaptive over-fetch (L4.3): the gateway doubles the candidate limit while fewer than k chunks survive
  authorization, up to `k * overfetch_max`; decisions are audited once, for the final set.
- Reranker (L4.2) on the authorized set only: `reranker="ce:BAAI/bge-reranker-base"`, plus a source
  authority feature (L5.5). Off by default (see NOT_DONE for the measurement).
- Metadata filters on `/v1/ask` (L4.4), applied after ALLOW from trusted metadata: they narrow, never widen.
- Metadata extraction at ingest (L2.5): doc type, draft flag, revision, effective and review dates, owner
  department, equipment ids. Plain-text uploads take their first sentence as title.
- Immutable revision history (L5.1, L2.8): `revisions` and `revision_chunks`; a re-upload with changed
  content bumps the revision, an unchanged re-upload keeps it, and reusing a revision id for different
  content is rejected. Only the current revision is retrievable (L5.2);
  `GET /v1/documents/{id}/revisions[/{rev}]` serves history after a registry check.
- Source view `GET /v1/sources/{chunk_id}` (L5.3): chunk and neighbours, 404 when not readable.
- Freshness (L5.4): citations carry `review_due` and `review_overdue`; answers carry `freshness_warnings`.
- Duplicate detection within a tenant (L2.4): SHA-256 of normalized text and 64-permutation MinHash
  (Jaccard ≥ 0.9); `/v1/ingest` returns 409 with `duplicate_of:<doc>`.
- PII (L2.6, L6.6): Aadhaar, PAN, email and phone; per-tenant `mask` (default), `block` or `off`; answers
  are masked; audit stores counts only.
- Prompt-injection defence (L6.5): instruction-like sentences are flagged at ingest and redacted in the
  prompt copy (layout kept); `authz_rag.injection_eval` with 54 planted attacks.
- Evaluation: golden set v1 (120 items, `eval/make_golden_v1.py`), lexical faithfulness, golden CLI flags
  `--corpus --reranker --no-hybrid`, results for four retrieval configs in `results/`.

### Changed
- Qdrant collections use named vectors (`dense`, `bm25`); existing local indexes must be rebuilt.
- Stub generator scores sentences on question words the chunk title does not already match.
- Access-denied golden items name a `protected_doc`; answering from other readable documents is correct.

## [Phase 1] — RAG MVP (L1-L3)

### Added
- `POST /v1/ask`: answer, citations (doc id, title, revision, section, page), refusal flag and reason,
  request id, prompt version, model, index build id, policy epoch; `stream=true` sends SSE tokens with
  citations only in the final `done` event (L1.1, L1.6).
- Versioned prompt `prompts/answer-v1.txt`; retrieved text is escaped and wrapped as data (L1.3, L6.5).
- Citation post-check: ids outside the released set are dropped; an answer with no valid citation, or a
  model `NOT_FOUND`, becomes a refusal (L1.4, L1.5).
- LLM adapters behind one interface: `stub` (deterministic, tests/CI), `groq` (`GROQ_API_KEY`), `ollama`
  (local) via `Settings.llm_provider` (L1.7).
- Parsers for PDF, DOCX, XLSX, TXT, Markdown with page and heading positions; NFC, de-hyphenation,
  header/footer removal, tables to Markdown; optional Tesseract OCR (`.[ocr]`) (L2.1-L2.3).
- `POST /v1/ingest` file upload (owner from the registry, admin only).
- Structure-aware chunker: one chunk per numbered SOP step, tables whole, ~300 tokens with 15% overlap;
  context header (title, section, revision) prepended before embedding; `index_build_id` (L3.1-L3.4).
- The PRD's 3 sample documents (`prd_corpus.py`), golden set v0 (`eval/golden_v0.jsonl`, 27 questions),
  runner `python -m authz_rag.golden` / `make golden`, baseline in `results/golden_v0_baseline.json`.

### Fixed
- Cross-tenant grants were unreachable: the index pre-filter hint (`tenant_id == own tenant`) excluded
  documents shared from another tenant. The hint now also names docs the registry lists as shared with
  the user (`PolicyRegistry.shared_with`); every candidate is still re-authorized (L4.3).

### Not done
- See `docs/NOT_DONE.md`.

## Phase 0: harden the core

### Security
- Ed25519 replaces HMAC for index hints; the signed message now binds `chunk_id|doc_id|tenant|policy_version`
  (PRD L6.2). Gateway and reconciler hold only the public key (`Verifier`).
- `Settings(env != "dev")` refuses the default signing seed and token key (defect 5, L6.3).
- `/ingest` requires the `admin` role of the owning tenant; `platform_admin` can no longer upload tenant
  content (defect 2, L6.4).

### Fixed
- Re-ingesting a shorter document no longer quarantines it: stale index points are deleted before
  content is replaced (defect 1, L2.8; revision bump follows with L5.1 in Phase 2).
- Bounded mode with T = 0 behaves as strong; bounded timing uses `time.perf_counter()` (defect 3).
- Wrong-typed payload fields are treated as missing (fail closed); bad `/policy/grant|revoke|reassign`
  input returns 404/422 instead of 500; reassign to an empty ACL is rejected (defect 4).
- `owners_at_versions` issues one SQL query instead of one per (doc, version) pair (defect 6).

### Changed
- `Settings.hmac_key` renamed to `signing_seed`; `Signer.sign/verify` take `chunk_id` first.
- Ablation `test_f2_ablation_no_late_binding_leaks` now disables signatures too, since chunk-bound
  signatures also catch forged chunk→doc bindings.
- New dependency: `cryptography>=42`.
