# Changelog

Format: [Keep a Changelog](https://keepachangelog.com); commits follow Conventional Commits.

## [Unreleased] — Phase 1: RAG MVP (L1-L3)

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
