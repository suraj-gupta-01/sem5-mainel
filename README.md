# authz-integrity-rag

Backend for **"Beyond Metadata Filtering: An Authorization-Integrity Layer for Secure Multi-Tenant Industrial RAG"**.

Index metadata is treated as an *untrusted hint*. Every candidate chunk is re-authorized against a trusted
policy registry before its text is released, inconsistencies are quarantined, revocations are enforced
within a measured bound, and any authorization failure fails closed.

## Quick start

```bash
pip install -e ".[dev]"          # add ".[st]" for sentence-transformers embeddings
pytest                           # 45 tests: engine, F1–F5 scenarios, property test, API
uvicorn authz_rag.api:dev_app --factory --reload   # seeded 3-factory demo + /dev/token/{user}
```

```bash
TOKEN=$(curl -s -X POST localhost:8000/dev/token/f2_eng | jq -r .token)
curl -s -X POST localhost:8000/query -H "Authorization: Bearer $TOKEN" \
     -H 'content-type: application/json' -d '{"query":"hydraulic press torque","k":5}'
```

Runs fully local: SQLite + Qdrant local mode + offline hashing embedder. No Docker, no paid APIs.
Switch to Qdrant server/Postgres/sentence-transformers via `Settings` (`qdrant_location`, `db_path`, `embedder="st:BAAI/bge-small-en-v1.5"`).

## Layout

| Module | PRD component | Role |
|---|---|---|
| `registry.py` | C1 Policy Registry | Owners, ACLs, `policy_version`, global `policy_epoch`, ownership history, fault hooks (F5) |
| `ingestion.py` | C2 Ingestion Validator | Rejects unknown/foreign/incomplete submissions, quarantines label mismatches, writes registry-derived signed hints. `bypass_validation=True` simulates a broken pipeline |
| `engine.py` | C3 Decision Engine | Pure, deny-by-default `decide()`; reason codes `POLICY MISMATCH STALE TAMPER MISSING QUARANTINED RETIRED` |
| `gateway.py` | C4 Retrieval Gateway | Tenant pre-filter as hint → over-fetch `k·m` → batch authorize → **late content binding** with chunk→doc binding check → per-doc fail-closed |
| `consistency.py` | C5 Revocation | Epoch tracker (`strong` / `bounded` with T), decision cache keyed by epoch + hint fingerprint |
| `quarantine.py` | C6/C7 | Quarantine, recovery (rebuild from content store), reconciler, `PolicyService` |
| `stores.py` | Content store + C8 Audit | Text only leaves via the gateway; audit never stores text |
| `baselines.py` | B1/B2/B3 | Shared filter, per-tenant collections, naive registry post-check (TTL cache; `on_error="deny"` or fail-open `"fallback_metadata"`) |
| `faults.py` | F1–F5 | `ingest_everywhere`, `tamper_tenant`, `drop_payload_fields`, `set_registry_fault` |
| `api.py` | API | `/health /me /query /ingest /documents /policy/{grant,revoke,reassign} /quarantine /quarantine/{id}/recover /reconcile` |
| `devtools.py` | Dev API (dev mode only, unauthenticated) | `/dev/{token,users,state,config,compare,fault,reindex,audit,reset}` for the research console |
| `oracle.py` | Evaluation | Independent policy oracle + canary detection used by `/dev/compare` |
| `demo.py` | — | 3-factory seed corpus with canaries (full 5-factory generator = dataset workstream) |

## Ablation switches (`Settings`)

`hmac_enabled`, `late_binding`, `auto_quarantine`, `decision_cache`, `consistency_mode`, `staleness_ms`, `overfetch`, `k`.

## What the tests establish

| Scenario | B1 | B2 | B3 | P |
|---|---|---|---|---|
| F1 mislabel at ingestion | leaks | leaks | blocked | quarantined at ingest; broken-pipeline variant caught at query time (TAMPER / MISMATCH w/o HMAC), recoverable |
| F2 tenant field tampered | leaks | leaks | blocked | TAMPER, quarantined |
| F2 forged chunk→doc binding | — | — | — | blocked by late binding; **leaks when `late_binding=False`** |
| F3 revocation, warm cache | n/a (tenant-level only, ignores dept ACL) | n/a | **serves revoked access for TTL** | denied next request (strong) / within T (bounded) |
| F3 ownership change, stale index | — | — | — | STALE (not quarantined), recall gap repaired by reindex queue |
| F4 missing fields / orphan / empty ACL | — | — | — | MISSING/POLICY, quarantined |
| F5 down/timeout/error/malformed/empty | — | — | deny (or **leaks** in fail-open variant) | 503, zero chunks |

`tests/test_property.py`: 250 random fault sequences × all users; invariant `released ⊆ allowed` (checked by an
oracle independent of `engine.py`) holds.

## Frontend

`frontend/`: the research console (React + Vite), see `frontend/README.md`. `docs/frontend/`: `FRONTEND_BUILD_PROMPT.md` (paste into a coding agent), `DESIGN.md` (design system), `PRESENTATION_NOTES.md`. `openapi.json` is the exported API spec.

## Not here yet (next workstreams)

5-factory corpus generator + labelled query sets, seeded fault plans, experiment runner, metrics/statistics, Docker/Postgres deployment profile.
