# Not done yet

Running list of PRD items that are deferred, partial or blocked, so nothing is silently dropped.
IDs are the PRD's requirement IDs. Update this file at the end of every phase: move finished items to
the CHANGELOG, add new gaps here.

Status: **deferred** = planned for a later phase · **partial** = some of it exists · **blocked** = needs
something from the team or a person outside the repo.

## Carried from Phase 0

| Item | Status | What is missing | Target |
|---|---|---|---|
| L6.3 keys from a secrets manager | partial | Default keys are refused outside dev; keys still arrive as `Settings` fields, no secrets-manager client | Phase 3 (deployment profiles) |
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
| L3.4 index versioning | `index_build_id` = hash(corpus + chunker config + embedder), stored and returned in every answer | Collection alias and blue-green swap → Phase 3 |
| L8.1 golden set | v0: 27 questions on the 3 PRD documents (18 answerable, 5 access-denied, 3 unanswerable, 1 field-restricted) | ≥150 per corpus, written by two people and cross-checked; second annotator not named (PRD open question) |
| Answer quality | Stub baseline: recall@5 1.00, MRR 0.80, refusal accuracy 1.00, answer accuracy 0.56 (word-overlap stub) | Real LLM baseline (see L1.7) and RAGAS (Phase 2) |

### Deferred
| Item | Target |
|---|---|
| L1.8 multi-turn follow-ups, L1.9 Hindi answers (Should) | v2 |
| L2.9 watch folders / Drive connector, L2.10 figure captions (Should) | v2 |
| L3.6 knowledge graph (Should) | v2 |
| `/v1` prefix for the older endpoints (`/query`, `/ingest`, `/policy/*`, `/quarantine`, `/reconcile`) | Phase 3 (service design) |
| Schema migrations: new `chunks.section/page`, `doc_meta`, `kv` tables exist only via `CREATE IF NOT EXISTS`; an old SQLite file needs a rebuild | Phase 3 (Postgres profile) |
| Cost per query: token counts are recorded from the API, not converted to ₹ | Phase 3 (metrics) |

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
