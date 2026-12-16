# Not done yet

Running list of PRD items that are deferred, partial or blocked, so nothing is silently dropped.
IDs are the PRD's requirement IDs. Update this file at the end of every phase: move finished items to
the CHANGELOG, add new gaps here.

Status: **deferred** = planned for a later phase · **partial** = some of it exists · **blocked** = needs
something from the team or a person outside the repo.

## Carried from Phase 0

| Item | Status | What is missing | Target |
|---|---|---|---|
| L2.8 revision bump on re-ingest | deferred | Re-ingest replaces points atomically, but there is no revision history to bump yet | Phase 2 (with L5.1) |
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
| L2.7 validation | Rejects empty text, bad encoding, unsupported format, unknown registry record, non-admin uploader | Duplicate check (L2.4) and missing-metadata check not wired in |
| L3.1 token budget | ~300 tokens, 15% overlap, tokens approximated as words × 4/3 | Real tokenizer count for the pinned embedder |
| L3.3 pinned embedder | Embedder name and dim are part of `index_build_id` | Default is still the offline `hashing` embedder; `BAAI/bge-small-en-v1.5` not pinned in a `versions.yaml`; bge-m3 for Hindi not done |
| L3.4 index versioning | `index_build_id` = hash(corpus + chunker config + embedder), stored and returned in every answer | Collection alias and blue-green swap → Phase 3 |
| L8.1 golden set | v0: 27 questions on the 3 PRD documents (18 answerable, 5 access-denied, 3 unanswerable, 1 field-restricted) | ≥150 per corpus, written by two people and cross-checked; second annotator not named (PRD open question) |
| Answer quality | Stub baseline: recall@5 1.00, MRR 0.80, refusal accuracy 1.00, answer accuracy 0.56 (word-overlap stub) | Real LLM baseline (see L1.7) and RAGAS (Phase 2) |

### Deferred
| Item | Target |
|---|---|
| L1.8 multi-turn follow-ups, L1.9 Hindi answers (Should) | v2 |
| L2.4 exact and near-duplicate detection (hash + MinHash) | Phase 2 |
| L2.5 metadata extraction (doc type, equipment ids, revision, effective date, owner dept). Revision is passed in by the uploader today | Phase 2 (feeds L5.1, L5.4, L5.5) |
| L2.6 PII scan and mask/block | Phase 2 (with L6.6) |
| L2.9 watch folders / Drive connector, L2.10 figure captions (Should) | v2 |
| L3.6 knowledge graph, L3.7 sparse vectors (Should) | v2 / Phase 2 with L4.1 |
| `/v1` prefix for the older endpoints (`/query`, `/ingest`, `/policy/*`, `/quarantine`, `/reconcile`) | Phase 3 (service design) |
| Schema migrations: new `chunks.section/page`, `doc_meta`, `kv` tables exist only via `CREATE IF NOT EXISTS`; an old SQLite file needs a rebuild | Phase 3 (Postgres profile) |
| Cost per query: token counts are recorded from the API, not converted to ₹ | Phase 3 (metrics) |

### Known limitations surfaced in Phase 1
- **Field-level restriction** (PRD open question, Limitation 3): an F1 engineer asking for the SH-220 unit price gets ₹1,180, because access is per document. Golden item `g027` tracks it; the fix needs the price moved to its own restricted section or document.
- **Streaming tokens are not citation-checked** until the final `done` event. Clients must render the `done` event's `answer`, not the concatenated tokens.
- **Legacy `ingest(text)` path** (used by the seeded 18-doc demo corpus and the fault tests) stores no title or revision, so its citations show the doc id as the title.

### Non-code items in the Phase 1 roadmap (blocked on the team)
| Item | Owner |
|---|---|
| Interviews with ≥3 MSME owners or quality leads, with quotes and counts | Team |
| Sign one MSME or cluster partner, written data agreement, sample documents | Team |
| Prior-art search (Google Patents, Indian Patent Office); IP cell meeting; decide on repo visibility before the provisional patent | Team + college IP cell |
| Published MSME figures and 2-3 published leak incidents, cited | Team |
