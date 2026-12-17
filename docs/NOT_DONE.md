# Not done yet

Running list of PRD items that are deferred, partial or blocked, so nothing is silently dropped.
IDs are the PRD's requirement IDs. Update this file at the end of every phase: move finished items to
the CHANGELOG, add new gaps here.

Status: **deferred** = planned for a later phase · **partial** = some of it exists · **blocked** = needs
something from the team or a person outside the repo.

## Carried from Phase 0

| Item | Status | What is missing | Target |
|---|---|---|---|
| L6.3 keys from a secrets manager | partial | Default keys refused outside dev; since Phase 3 keys load from mounted secret files (`AUTHZ_RAG_<KEY>_FILE`, Docker secrets in staging). No direct secrets-manager client, no zero-downtime key rotation | v2 |
| `uv.lock` | stale | `pyproject.toml` gained dependencies; `uv` is not installed on the dev machine, so the lock was not regenerated. Run `uv lock` | Next commit by anyone with `uv` |

## Phase 1 (RAG MVP, L1-L3)

### Partial
| Item | What exists | What is missing |
|---|---|---|
| L1.5 refusal threshold | `refusal_min_score = 0.10`, chosen from hashing-embedder scores on the 3-doc corpus | Calibrate on the full golden set and again for bge embeddings |
| L1.7 hosted/local swap | Groq and Ollama share one OpenAI-compatible adapter; stub used in tests | **Never called live**: no `GROQ_API_KEY` was available. Run `GROQ_API_KEY=... python -m authz_rag.golden --llm groq --out results/golden_v0_groq.json` and record the numbers |
| L2.1 heading positions in PDF | PDF headings are guessed (short line, no closing punctuation) | Font-size based heading detection; PDF tables are read as text, not Markdown |
| L2.2 OCR | Code path: Tesseract via `pytesseract` + `pypdfium2` (`pip install -e ".[ocr]"`), `ocr=true`, mean confidence, low-confidence pages in `review_pages` | **Untested**: Tesseract is not installed on the dev machine; no review queue UI for flagged pages |
| L2.7 validation | Rejects empty text, bad encoding, unsupported format, unknown registry record, non-admin uploader; duplicates since Phase 2 | Missing-metadata check (no revision/owner found) only warns via empty fields, does not reject |
| L3.1 token budget | ~300 tokens, 15% overlap, tokens approximated as words × 4/3 | Real tokenizer count for the pinned embedder |
| L3.3 pinned embedder | Embedder name and dim are part of `index_build_id` | Default is still the offline `hashing` embedder; `BAAI/bge-small-en-v1.5` not pinned in a `versions.yaml`; bge-m3 for Hindi not done |
| L3.4 index versioning | `index_build_id` in every answer; since Phase 3 the index is served through an alias with blue-green rebuild and rollback | Build artifacts are not stored in an artifact registry |
| L8.1 golden set | v0: 27 questions on the 3 PRD documents (18 answerable, 5 access-denied, 3 unanswerable, 1 field-restricted) | ≥150 per corpus, written by two people and cross-checked; second annotator not named (PRD open question) |
| Answer quality | Stub baseline: recall@5 1.00, MRR 0.80, refusal accuracy 1.00, answer accuracy 0.56 (word-overlap stub) | Real LLM baseline (see L1.7) and RAGAS (Phase 2) |

### Deferred
| Item | Target |
|---|---|
| L1.8 multi-turn follow-ups, L1.9 Hindi answers (Should) | v2 |
| L2.9 watch folders / Drive connector, L2.10 figure captions (Should) | v2 |
| L3.6 knowledge graph (Should) | v2 |
| `/v1` prefix for `/query`, `/ingest`, `/quarantine`, `/reconcile` (`/v1/policy/*` done in Phase 3) | v2 |
| Schema migrations: tables exist only via `CREATE IF NOT EXISTS`; an old SQLite file needs a rebuild | v2 (with Postgres) |
| Cost per query: `authz_rag_cost_inr_total` exists, but the ₹ rates per 1k tokens default to 0 until Groq pricing is set in config | when a hosted model is used |

### Known limitations surfaced in Phase 1
- **Field-level restriction** (PRD open question, Limitation 3): an F1 engineer asking for the SH-220 unit price gets ₹1,180, because access is per document. Golden item `g027` tracks it; the fix needs the price moved to its own restricted section or document.
- **Streaming tokens are not citation-checked** until the final `done` event. Clients must render the `done` event's `answer`, not the concatenated tokens.
- ~~Legacy `ingest(text)` path shows the doc id as title~~: fixed in Phase 2 (first sentence becomes the title; revision auto-numbered).

### Non-code items in the Phase 1 roadmap (blocked on the team)
| Item | Owner |
|---|---|
| Interviews with ≥3 MSME owners or quality leads, with quotes and counts | Team |
| Sign one MSME or cluster partner, written data agreement, sample documents | Team |
| Prior-art search (Google Patents, Indian Patent Office); IP cell meeting; decide on repo visibility before the provisional patent | Team + college IP cell |
| Published MSME figures and 2-3 published leak incidents, cited | Team |

## Phase 2 (retrieval and governance, L4-L6)

Recorded results (stub LLM; `results/`): golden v1 = 120 questions over the PRD + 18-doc demo corpus.

| Config | recall@5 | MRR | answer acc | refusal acc | p95 pre-gen | leaks |
|---|---|---|---|---|---|---|
| dense, hashing | 0.977 | 0.929 | 0.709 | 1.00 | 2 ms | 0 |
| hybrid, hashing (CI default) | 0.988 | 0.955 | 0.709 | 1.00 | 2 ms | 0 |
| hybrid, bge-small | 1.000 | 0.988 | 0.721 | 1.00 | 12 ms | 0 |
| hybrid, bge-small + bge-reranker-base | 1.000 | 0.983 | 0.721 | 1.00 | 281 ms | 0 |

Injection set v1 (54 planted attacks, 6 categories): reached LLM context 100%, regex detection 77.8%
(all 12 evasions missed, by design), false positives 0 / 196 clean sentences, success 0% **with the stub**.

### Gate status (PRD: recall@5 ≥ 0.85, faithfulness ≥ 0.90, injection success < 2%)
| Gate | Status |
|---|---|
| recall@5 ≥ 0.85 | **met** on golden v1 in every config (0.977-1.000) |
| faithfulness ≥ 0.90 | **not yet measured meaningfully.** The lexical proxy is 1.00 because the stub copies source sentences; it needs a real LLM run, ideally with an LLM judge. `faithfulness_lexical` is recorded per answer so a Groq run reports it directly |
| injection success < 2% | **not yet measured meaningfully.** An extractive stub cannot follow instructions. Run `GROQ_API_KEY=... python -m authz_rag.injection_eval --llm groq --out results/injection_v1_groq.json`; the 12 evasion attacks (regex misses them) are the real test of the prompt's "excerpts are data" rule |

### Partial
| Item | What exists | What is missing |
|---|---|---|
| L4.2 reranker | `ce:<model>` CrossEncoder on the authorized set + authority feature; bge-reranker-base tested | **Not on by default**: on golden v1 it adds ~270 ms p95 for no recall/MRR gain (MRR 0.988 → 0.983). Re-test on a harder corpus with near-duplicate procedures |
| L5.5 source authority | `AUTHORITY` weights (SOP/policy/spec 1.0, manual 0.8, note 0.2, draft 0.3), applied only inside the reranker | No effect with `reranker=none`; with a conflicting manual vs SOP (golden g001: 267 Nm vs 333 Nm, both readable by f1_eng) the answer depends on retrieval order |
| L5.4 freshness | `review_due` parsed from "Review due: <date>", `review_overdue` on citations, warning in `freshness_warnings` | No expiry of effective dates; no admin report of overdue docs |
| L2.6 PII | Regex scan for email, Aadhaar, PAN, Indian phone; tenant mode `mask` (default) / `block` / `off`; answers masked (L6.6) | Names and addresses (needs NER); no tenant-admin endpoint to change the mode (registry method only) |
| L6.5 injection | Regex flags at ingest (`doc_meta.injection_flags`), redaction in the prompt copy, delimiter escaping, prompt rule | Evasions (spaced letters, Hindi, "note to AI" phrasing) pass the regex; a classifier (e.g. a prompt-injection model) is the next step. No ablation run with redaction off |
| L4.4 filters | `filters={"doc_type", "equipment"}` on `/v1/ask`, applied after ALLOW using trusted `doc_meta` | Filters are not pushed into Qdrant, so a narrow filter can return fewer than k chunks |
| Faithfulness / relevance | Lexical faithfulness proxy | RAGAS-style LLM judge and answer relevance; human spot-check of 50 answers |
| Golden set | v1: 120 items (v0 + templated questions over the demo corpus); access-denied items name a `protected_doc` | Still templated, not ≥150 hand-written and cross-annotated |
| Stub generator | Ignores question words already matched by the chunk title | Remains a lower bound on answer accuracy (0.72); real numbers need Groq |

### Deferred / blocked
| Item | Target |
|---|---|
| Provisional patent filing; paper sections 1-4 | Team (blocked: prior-art search and IP cell meeting from Phase 1) |
| Hindi retrieval (bge-m3) and Hindi injection detection | v2 |
| L5.2 UI for "show older revision" (API exists: `/v1/documents/{id}/revisions/{rev}`) | Phase 3 (UI) |
| Schema migrations for the new `doc_meta` columns, `revisions`, `revision_chunks`, `tenant_policy` | Phase 3 (Postgres profile) |

## Phase 3 (ledger and operations, L7)

Verified live on the staging Compose profile (Qdrant server, Prometheus, Alertmanager, Grafana, Jaeger):
a direct Qdrant payload rewrite was denied as TAMPER, quarantined and leaked nothing; a hand edit of the
registry database was caught by the ledger reconciler; `IntegrityViolation` and `LedgerMismatch` fired and
reached Alertmanager; Grafana loaded the 12-panel dashboard; Jaeger showed one trace per `/v1/ask` with
the eight PRD spans.

### Fabric (verified live, 17 Dec 2026)
Fabric 2.5.10 test network, chaincode as a service, `AND(Org1, Org2)` endorsement. `test_live_fabric` passes against it: anchoring through grant/revoke, a forged tenant signature and an out-of-order transition rejected by the chaincode, and a silent registry edit caught by the reconciler and refused at answer time. Run it with `FABRIC_SAMPLES=<space-free path> make fabric-up`, start `ledger/fabric/gateway`, then `FABRIC_GATEWAY_URL=http://localhost:8801 pytest -k live_fabric`.

### Not done
| Item | What exists | What is missing |
|---|---|---|
| One Fabric org per tenant | The test network has Org1 (platform) and Org2; both must endorse | Per-tenant orgs need a custom network config; today tenant consent is enforced by Ed25519 signatures checked in chaincode, not by Fabric org endorsement |
| Auditor verifies from their own node | Hash chain: daily Merkle root at `/v1/ledger/root/{day}` | Auditor peer on Fabric; pilot step "one auditor verifies a document's history" (team) |

### Partial
| Item | What exists | What is missing |
|---|---|---|
| Tenant signing keys | Dev keys derived per tenant from the platform seed | Each tenant admin holds their own key and signs client-side; key rotation as an endorsed event |
| PRD rule 5 schedule | Reconcile after each ledgered change, and on `POST /v1/ledger/reconcile` | Nightly run is a cron entry (docs/runbooks.md), not an in-process scheduler |
| L7.1 rewrite span | Span exists; the stage is whitespace normalisation | No query rewriting (no multi-turn, L1.8 is v2) |
| L7.3 faithfulness on the dashboard | Lexical proxy sampled on every answer | LLM-judge sample (needs Groq) |
| Environments | `dev` and `staging` Compose profiles; dev endpoints off outside dev; secrets as files | Postgres registry (staging still uses SQLite on a volume); separate prod profile with Fabric peers in Compose |
| Release strategies | Blue-green index swap and rollback (`/v1/index/rebuild`, `/v1/index/rollback`) | Canary 10% routing to a new prompt or model; shadow reranker; replay of the last 500 queries |
| Alert delivery | Alertmanager routes critical alerts with no delay | No receiver configured (email/Slack/PagerDuty per deployment) |
| DevSecOps in CI | Tests, chaincode rules, promtool/amtool/compose validation | Gitleaks, pip-audit, Trivy image scan |
| FastAPI's own spans | FastAPI 0.168 emits HTTP spans, so `/metrics` scrapes also create traces | Sampling rule to drop scrape traces |

## Phase 4 (evaluation, L8)

Full study: `make eval` (config `eval/experiment.toml`) → `results/v1/report.md`, `summary.json`,
`manifest.json`. CI runs `eval/ci.toml` against `results/release/summary.json`.

### Gate status against the PRD

| PRD requirement | Status |
|---|---|
| L8.1 golden set ≥150, 20% unanswerable | **met for one corpus**: golden v2 = 154 questions over the PRD + demo corpus, 24% unanswerable. "Per corpus" for pilot corpora and "written by two people and cross-checked" are team tasks |
| L8.2 retrieval separate from generation; recall@k, MRR, nDCG | **met** (gateway ranking and an isolation oracle; four configurations) |
| L8.2 RAGAS faithfulness, answer relevance, context precision/recall | **partial**: implemented as an LLM judge (`--judge llm`); every recorded number is the labelled lexical proxy because no `GROQ_API_KEY` was available. Not the `ragas` package (it needs an OpenAI-compatible judge and pins heavy dependencies); the metrics follow its definitions |
| L8.3 F1-F5 at 1/5/10% + injection, 95% bounds | **met** (stub LLM for F6) |
| Ablations, revocation latency | **met** |
| Utility cost of security | **met**: 0.0 recall@5 on this corpus (P matches the isolation oracle); a harder corpus with many near-duplicate cross-tenant documents is needed to show a non-zero cost |
| L8.4 CI gates | **met** for security, retrieval, refusal, citations, latency, coverage; faithfulness gate is active only with an LLM judge; cost-per-query gate not wired (cost is 0 with the stub) |
| L8.5 review queue → golden | **met** (API); no reviewer UI in the frontend |
| L8.6 one command from seed + corpus snapshot + config | **met**; corpus is generated, so the snapshot is a hash of every ingested text, not a stored copy |
| Maintainability: 85% line coverage on the security core | **met** (88-100% per module) and enforced in CI |
| Pilot metrics (Phase 4 pilot pathway) | **not done**: no pilot tenant exists; needs the MSME partner (PRD open question) |
| Paper full draft, internal review | **draft written** (`docs/paper/draft.md`); review by a faculty member is a team task; provisional patent must precede public disclosure |

### Not done
| Item | Why | Next step |
|---|---|---|
| Real-LLM numbers (faithfulness, answer accuracy, injection success) | No `GROQ_API_KEY` | `export GROQ_API_KEY=...`, set `llm = "groq"`, `judge = "llm"` in `eval/experiment.toml`, `make eval` |
| Human spot-check of 50 answers | Needs a person | Sample from `results/v1/golden_*.json` rows |
| Corpus scale (1M chunks, 50 tenants) | Out of lab scope | Qdrant server + Postgres registry (Phase 3 not-done) |
| Stub answer accuracy 0.59 on golden v2 | The extractive stub misses the 17 new procedure questions; not a retrieval problem (recall@5 0.99) | Measure with Groq |

## Console (frontend)

- Phone layout folds the frame and the candidate table, but the Policies, Attack lab, Audit and System
  screens were only reskinned through the shared tokens, not recomposed for narrow screens.
- The hosted-model (Groq) evaluation did not complete: the free tier allows 100 requests a day for
  `openai/gpt-oss-120b` and a golden run needs about 2 x 154 calls (answer and judge). The Evaluation
  screen therefore shows stub-model generation figures only.
