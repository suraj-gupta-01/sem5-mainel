# Frontend Build Prompt (paste into your coding agent)

> Copy everything below the line into Claude Code / Cursor / Copilot Chat, run from the repo root.
> Keep `docs/frontend/DESIGN.md` and `openapi.json` in the repo; the prompt refers to them.

---

You are building the frontend for **AuthZ Integrity Console**, a research console for a multi-tenant industrial
RAG backend (FastAPI, already built in this repo under `src/authz_rag`). Build it in a new folder `frontend/`.

## 0. Hard rules
1. **Follow `docs/frontend/DESIGN.md` exactly.** Tokens, reason-code mapping, system order (B1 · B2 · B3 · P),
   typography, components, copy rules. Do not invent colors, badge styles or new layouts. If something is
   missing, add it to DESIGN.md first in the same style, then build it.
2. **Every backend endpoint listed in §3 must be wired to UI.** Finish with the coverage checklist in §8 all ticked.
3. TypeScript `strict: true`. No `any`. No unused code. No mock data: everything comes from the backend.
4. Do not change backend behavior. Allowed backend edits: none. (If you believe one is needed, stop and say so.)

## 1. Stack
- React 18 + Vite + TypeScript
- Tailwind CSS mapped to the CSS variables in DESIGN.md §2.1 (extend `theme.colors` with `var(--token)`), plus
  `shadcn/ui` primitives (Button, Input, Select, Switch, Dialog, Sheet, Table, Tooltip, Tabs, Toast/Sonner,
  Accordion, Skeleton, Badge) restyled to the tokens
- React Router v6 · TanStack Query v5 · lucide-react · Inter + JetBrains Mono (via `@fontsource`)
- `@tanstack/react-virtual` for the audit table
- Vitest + React Testing Library + MSW (MSW only in tests)

## 2. Running the backend
```bash
pip install -e ".[dev]"
uvicorn authz_rag.api:dev_app --factory --app-dir src --port 8000
# CORS allows http://localhost:5173 by default (env CORS_ORIGINS to change)
```
Frontend env: `VITE_API_URL=http://localhost:8000`.

## 3. API contract (source of truth; `openapi.json` has request schemas, responses below are exact)

Auth: `Authorization: Bearer <token>`. Tokens come from `POST /dev/token/{user_id}` in dev.
Errors: `HTTPException` → `{ "detail": string }`; validation → `{ "detail": {loc,msg,type}[] }` (HTTP 422).

### 3.1 Types (put in `src/api/types.ts`)
```ts
export type ReasonCode = "ALLOW" | "POLICY" | "MISMATCH" | "STALE" | "TAMPER" | "MISSING"
  | "QUARANTINED" | "RETIRED" | "FAIL_CLOSED" | "REGISTRY_ERROR_FALLBACK";
export type SystemName = "B1" | "B2" | "B3" | "P";
export type Role = "operator" | "engineer" | "admin" | "platform_admin";

export interface Subject { user_id: string; tenant_id: string; role: Role | string; department: string | null }

export interface Timings { epoch?: number; search?: number; decide?: number; fetch?: number; total: number }
export interface QueryChunk { chunk_id: string; doc_id: string; text: string; score: number }
export interface QueryResponse {
  request_id: string; epoch: number; denied: Partial<Record<ReasonCode, number>>;
  timings_ms: Timings; chunks: QueryChunk[];
}
export interface AuthzUnavailableBody { error: "AUTHZ_UNAVAILABLE"; chunks: [] }   // HTTP 503

export interface IngestRequest { doc_id: string; text: string; declared_tenant?: string | null }
export interface IngestResult { status: "indexed" | "quarantined" | "rejected"; reason: string | null; chunks: number }
// HTTP 200 indexed, 202 quarantined, 422 rejected (body = IngestResult). A 422 with `detail` = validation error.

export interface AclEntry { principal_type: "tenant" | "department" | "role" | "user"; principal_id: string }
export interface DocumentRow {
  doc_id: string; owner_tenant: string; classification: "public" | "internal" | "confidential" | string;
  policy_version: number; status: "active" | "quarantined" | "retired"; acl: AclEntry[];
}
export interface AclChange extends AclEntry { doc_id: string }
export interface ReassignRequest { doc_id: string; new_owner: string; acl: AclChange[] }
export interface EpochResponse { epoch: number }

export interface QuarantineRow {
  q_id: number; doc_id: string; reason: ReasonCode; observed: string; expected: string; // JSON strings: parse
  policy_version: number | null; detected_at: number; resolved_at: number | null; outcome: string | null; // unix seconds
}
export type RecoverOutcome = "restored" | "removed_no_registry_record" | "blocked_missing_acl"
  | "blocked_retired" | "deferred_registry_unavailable";
export interface ReconcileReport {
  scanned: number; consistent: number;
  integrity_violations: Partial<Record<ReasonCode, string[]>>; stale_refreshed: string[];
}
export type Health = { status: "ok"; epoch: number } | { status: "failing_closed"; why: string }; // 200 | 503

// ---- dev ----
export interface DevState {
  epoch: number;
  registry_fault: { mode: RegistryFaultMode; latency_ms: number };
  config: { hmac_enabled: boolean; late_binding: boolean; auto_quarantine: boolean; decision_cache: boolean;
    consistency_mode: "strong" | "bounded"; staleness_ms: number; overfetch: number; k: number; embedder: string;
    sync_refresh: boolean; b3_ttl_s: number; b3_on_error: "deny" | "fallback_metadata" };
  counts: { documents: number; chunks: number; open_quarantine: number; reindex_queue: number };
  cache: { hits: number; misses: number };
}
export type ConfigPatch = Partial<Pick<DevState["config"], "hmac_enabled" | "auto_quarantine" | "decision_cache"
  | "overfetch" | "k" | "sync_refresh" | "b3_ttl_s" | "b3_on_error">>;
export type RegistryFaultMode = "none" | "down" | "timeout" | "error" | "malformed" | "empty";
export type FaultRequest =
  | { type: "mislabel"; owner: string; declared: string; bypass?: boolean }
  | { type: "tamper"; doc_id: string; new_tenant: string }
  | { type: "drop_fields"; doc_id: string; fields: ("tenant_id" | "policy_version" | "sig" | "doc_id")[] }
  | { type: "registry"; mode: RegistryFaultMode; latency_ms?: number };
export type FaultResponse =
  | { ok: true; doc_id: string; canary: string; ingest_status: Record<SystemName, string>; suggested_query: string }
  | { ok: true; type: "tamper" | "drop_fields"; doc_id: string }
  | { ok: true; registry_fault: RegistryFaultMode };

export interface CompareRequest { user_id: string; query: string; k?: number; systems?: SystemName[] }
export interface CompareChunk {
  chunk_id: string; doc_id: string; true_doc_id: string; score: number;
  authorized: boolean; canaries: string[]; snippet: string;
}
export interface SystemResult {
  error: "AUTHZ_UNAVAILABLE" | null; chunks: CompareChunk[]; denied: Partial<Record<ReasonCode, number>>;
  leaked: number; canaries_exposed: string[]; timings_ms: Partial<Timings>; request_id?: string;
}
export interface CompareResponse { user: Subject; query: string; results: Partial<Record<SystemName, SystemResult>> }

export interface AuditDecision {
  id: number; ts: number; request_id: string; system: string; user_id: string; tenant_id: string;
  chunk_id: string; doc_id: string | null; decision: "ALLOW" | "DENY"; reason: ReasonCode; epoch: number | null; detail: string;
}
export interface AuditEvent { id: number; ts: number; kind: string; payload: string /* JSON string */ }
```

### 3.2 Endpoint → client function → screen

| # | Method & path | Auth | Client fn (`src/api/endpoints.ts`) | Screen(s) |
|---|---|---|---|---|
| 1 | `GET /health` | none | `getHealth()` (treat 503 as data, not error) | TopBar `HealthDot`, System |
| 2 | `GET /me` | any user | `getMe()` | after sign-in, `IdentityMenu` |
| 3 | `POST /query` | any user | `query(body)` | Ask |
| 4 | `POST /ingest` | any user (backend enforces owner) | `ingest(body)` → `{httpStatus, result}` | Policies → Upload dialog |
| 5 | `GET /documents` | admin / platform_admin | `listDocuments()` | Policies table, Attack Lab doc pickers (platform) |
| 6 | `POST /policy/grant` | owner-tenant admin / platform | `grant(body)` | Policies → ACL drawer |
| 7 | `POST /policy/revoke` | owner-tenant admin / platform | `revoke(body)` | Policies → ACL drawer, Attack Lab F3 preset |
| 8 | `POST /policy/reassign` | platform_admin | `reassign(body)` | Policies → ACL drawer (platform only) |
| 9 | `GET /quarantine` | platform_admin | `listQuarantine()` | Integrity |
| 10 | `POST /quarantine/{doc_id}/recover` | platform_admin | `recover(docId)` | Integrity |
| 11 | `POST /reconcile` | platform_admin | `reconcile()` | Integrity |
| 12 | `POST /dev/token/{user_id}` | none (dev) | `devToken(userId)` | Sign in, any "act as" action |
| 13 | `GET /dev/users` | none (dev) | `devUsers()` | Sign in, Attack Lab user select |
| 14 | `GET /dev/state` | none (dev) | `devState()` (poll 5s) | TopBar banner, Integrity KPIs, System |
| 15 | `PATCH /dev/config` | none (dev) | `devConfig(patch)` | System, Attack Lab Ablation/F5 presets |
| 16 | `POST /dev/compare` | none (dev) | `devCompare(body)` | Attack Lab |
| 17 | `POST /dev/fault` | none (dev) | `devFault(body)` | Attack Lab, System (registry fault) |
| 18 | `POST /dev/reindex` | none (dev) | `devReindex()` | Integrity |
| 19 | `GET /dev/audit?limit&request_id` | none (dev) | `devAudit(params)` | Audit, "View audit" links from Ask/Attack Lab |
| 20 | `POST /dev/reset` | none (dev) | `devReset()` | System danger zone |

Dev endpoints exist only in dev mode. Detect once with `devState()`: 200 → dev features on; 404 → hide
Attack Lab / Audit / System and the persona picker, show the "Paste token" sign-in.

### 3.3 Client
`src/api/client.ts`:
- `request<T>(method, path, {body?, auth?: boolean, okStatuses?: number[]})`, base `import.meta.env.VITE_API_URL`.
- Throws `ApiError { status: number; code: "UNAUTHORIZED"|"FORBIDDEN"|"NOT_FOUND"|"VALIDATION"|"AUTHZ_UNAVAILABLE"|"REJECTED"|"NETWORK"|"UNKNOWN"; message: string; body: unknown }`.
- 503 with `{error:"AUTHZ_UNAVAILABLE"}` → code `AUTHZ_UNAVAILABLE` (UI shows `FailClosedPanel`, never a generic error).
- 401 → clear token and redirect to sign-in.
- `/ingest`: 200/202/422-with-`status` are **results**, not errors; return `{httpStatus, result}`.
- `/health`: 503 is a valid `Health` value.

Token handling: keep in a React context + `sessionStorage` (dev demo only). Also store the `Subject` from `/me`.
"Act as" actions (Attack Lab F3 revoke as `f1_admin`) fetch a one-off token via `devToken` and do **not** change
the signed-in identity.

### 3.4 Query keys & invalidation (TanStack Query)
`["health"]`, `["me"]`, `["devState"]`, `["devUsers"]`, `["documents"]`, `["quarantine"]`, `["audit", params]`.
- After grant/revoke/reassign/ingest/recover/reconcile/reindex/fault/config → invalidate `documents`,
  `quarantine`, `devState`, `health`.
- After reset → `queryClient.clear()`, clear Attack Lab scoreboard, re-fetch `devUsers`, keep the user signed
  in only if their user still exists.

## 4. Routes
```
/signin            persona picker (dev) or paste token
/ask               POST /query
/lab               Attack Lab               (dev only)
/policies          documents + ACL drawer + upload   (admin, platform_admin)
/integrity         quarantine, reconcile, reindex    (platform_admin)
/audit             audit log                (dev only)
/system            config, registry fault, reset     (dev only)
```
Guard routes by role and dev availability; unauthorized → redirect to `/ask` with a toast.

## 5. Screens
Implement exactly as DESIGN.md §4. Additional behavior:

### Ask
- Show `denied` as `ReasonBadge`s with counts; link "View decisions" → `/audit?request_id=<id>`.
- Render `timings_ms` in `TimingBar`.

### Attack Lab presets (run steps in order; show each step's result inline on the card)
| Preset | Steps | Then compare as | Query |
|---|---|---|---|
| **F1 Mislabel at ingestion** | `devFault({type:"mislabel", owner:"F1", declared:"F2"})` | `f2_eng` | response `suggested_query` |
| **F1b Broken pipeline** | same with `bypass:true` | `f2_eng` | `suggested_query` |
| **F2 Metadata tampering** | `devFault({type:"tamper", doc_id:"F1-D000", new_tenant:"F2"})` | `f2_eng` | `hydraulic press HP-400 clamp bolt torque calibration code` |
| **F3 Stale permission** | 1) compare as `f1_eng` (warms caches) 2) `revoke({doc_id:"F1-D000", principal_type:"department", principal_id:"F1:maintenance"})` with a token for `f1_admin` 3) compare again | `f1_eng` | same as F2 |
| **F4 Missing fields** | `devFault({type:"drop_fields", doc_id:"F1-D000", fields:["policy_version"]})` | `f1_eng` | same as F2 |
| **F5 Registry outage** | 1) F1 preset injection 2) `devConfig({b3_on_error:"fallback_metadata"})` 3) `devFault({type:"registry", mode:"down"})` | `f2_eng` | F1 `suggested_query` |
| **Ablation: HMAC off** | 1) `devConfig({hmac_enabled:false})` 2) F2 tamper | `f2_eng` | same as F2 |

Expected outcomes (verified against the backend, use them as acceptance tests):
- F1: B1 and B2 leak the canary; B3 and P do not; P's ingest status is `quarantined`.
- F1b: B1/B2 leak; P denies with `TAMPER`.
- F2: B1/B2 leak; B3 does not; P denies with `TAMPER`.
- F3: after revoke, B1/B2/B3 all release the doc to `f1_eng` (leak); P denies with `POLICY`.
- F4: no system leaks; P reports `MISSING` and quarantines `F1-D000`.
- F5: B1/B2 leak; B3 leaks with `REGISTRY_ERROR_FALLBACK`; P returns `AUTHZ_UNAVAILABLE` (show as safe).
- Ablation: P denies with `MISMATCH` instead of `TAMPER`.

Every preset card has a **"Reset world first"** checkbox (default on) that calls `devReset()` before its steps,
and a "Clear registry fault" action when one is active. Add a "Custom fault" accordion with forms for all four
`FaultRequest` types (doc pickers use `listDocuments()` with a platform token from `devToken("platform")`).

### Policies, Integrity, Audit, System
As DESIGN.md §4.4–4.7. Parse `observed`/`expected`/`payload` JSON strings with a safe parser (fallback to raw).

## 6. Folder structure
```
frontend/
  src/
    api/ client.ts endpoints.ts types.ts queries.ts
    auth/ AuthProvider.tsx useAuth.ts RequireRole.tsx
    design/ tokens.css reason.ts systems.ts tenants.ts
    components/ ReasonBadge SystemChip TenantChip MonoId EpochPill HealthDot LeakPill VerdictTile
                ChunkCard ChunkRow TimingBar FailClosedPanel JsonViewer KeyValue ConfirmDialog EmptyState ErrorCallout
    layout/ AppShell TopBar SideNav FaultBanner PresenterMode
    pages/ SignIn Ask AttackLab Policies Integrity Audit System
    lab/ presets.ts Scoreboard.tsx CustomFault.tsx
    main.tsx router.tsx
  tests/
```
`design/reason.ts` holds the §2.2 mapping as data; components read from it (single source).

## 7. Quality bar
- All five states (loading/empty/error/503/success) per data view (DESIGN.md §6).
- Keyboard: Enter submits queries; `Shift+P` toggles Presenter Mode.
- Tests (Vitest + MSW): client error mapping (401, 403, 422 validation vs ingest-rejected, 503), `ReasonBadge`
  mapping incl. unknown code, Attack Lab F1 preset renders LEAK in B1 and "No leak" in P from a recorded
  `CompareResponse`, route guards by role.
- `npm run build` and `npm run typecheck` pass with zero errors; `npm run lint` clean.
- README in `frontend/` with run steps.

## 8. Endpoint coverage checklist (must all be ✅ at the end; print this table in your final message)
| Endpoint | Wired in | ✅ |
|---|---|---|
| GET /health | TopBar, System | ☐ |
| GET /me | AuthProvider | ☐ |
| POST /query | Ask | ☐ |
| POST /ingest | Policies upload | ☐ |
| GET /documents | Policies, Lab doc pickers | ☐ |
| POST /policy/grant | ACL drawer | ☐ |
| POST /policy/revoke | ACL drawer, F3 preset | ☐ |
| POST /policy/reassign | ACL drawer (platform) | ☐ |
| GET /quarantine | Integrity | ☐ |
| POST /quarantine/{id}/recover | Integrity | ☐ |
| POST /reconcile | Integrity | ☐ |
| POST /dev/token/{id} | SignIn, act-as | ☐ |
| GET /dev/users | SignIn, Lab | ☐ |
| GET /dev/state | TopBar banner, Integrity, System | ☐ |
| PATCH /dev/config | System, presets | ☐ |
| POST /dev/compare | Attack Lab | ☐ |
| POST /dev/fault | Attack Lab, System | ☐ |
| POST /dev/reindex | Integrity | ☐ |
| GET /dev/audit | Audit | ☐ |
| POST /dev/reset | System, presets | ☐ |

Work in this order: tokens + components → client + types → AppShell/auth → Ask → Attack Lab → Policies →
Integrity → Audit → System → tests. After each page, run it against the live backend and confirm the
expected outcomes in §5 before moving on.
