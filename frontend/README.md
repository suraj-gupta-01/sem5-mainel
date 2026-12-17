# AuthZ Integrity Console (frontend)

Research console for the authorization-integrity backend. Design rules: `../docs/frontend/DESIGN.md`.
Build contract: `../docs/frontend/FRONTEND_BUILD_PROMPT.md`.

## Run

```bash
# 1. backend (repo root)
pip install -e ".[dev]"
uvicorn authz_rag.api:dev_app --factory --app-dir src --port 8000

# 2. frontend
cd frontend
cp .env.example .env          # VITE_API_URL=http://localhost:8000
npm install
npm run dev                   # http://localhost:5173 (CORS default on the backend)
```

Open `http://localhost:5173/as/f2_eng` to start as an engineer of tenant F2 (`/as/platform?to=/integrity` for the platform view).
`Shift+P` toggles Presenter Mode. Screens: Ask and trace (answer, citations, the candidate funnel and a live attack),
Integrity (quarantine and ledger), Policies, Evaluation (the committed study), Attack lab, Audit log, System.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Vite dev server on :5173 |
| `npm run build` | Typecheck + production build to `dist/` |
| `npm run typecheck` | `tsc --noEmit`, strict |
| `npm run lint` | ESLint, zero warnings allowed |
| `npm test` | Vitest + MSW: client error mapping, reason-code mapping, Attack Lab F1 (recorded response), route guards |

## Layout

```
src/
  api/        client.ts (ApiError mapping) · endpoints.ts (one fn per endpoint) · types.ts · queries.ts (keys + invalidation)
  auth/       AuthProvider (token + subject in sessionStorage) · RequireRole (role + dev guards)
  design/     tokens.css (only place colors live) · reason.ts (§2.2 mapping) · systems.ts · tenants.ts · format.ts · errors.ts
  components/ ReasonBadge SystemChip TenantChip MonoId EpochPill HealthDot LeakPill VerdictTile ChunkCard ChunkRow
              TimingBar FailClosedPanel JsonViewer KeyValue ConfirmDialog EmptyState ErrorCallout · ui/ (shadcn-style primitives)
  layout/     AppShell TopBar SideNav FaultBanner PresenterMode
  pages/      SignIn Ask AttackLab Policies Integrity Audit System
  lab/        presets.ts (F1–F5 + ablation, exact payloads) · Scoreboard.tsx (session tally) · tally.ts · CustomFault.tsx
tests/        Vitest + MSW; fixtures/compare-f1.json was recorded from the live backend
```

Dev endpoints are detected via `GET /dev/state`: 404 hides Attack Lab, Audit, System and the persona picker
(sign-in falls back to pasting a token).

## If something goes wrong live

- Results look odd → System → Reset demo world, rerun the preset (presets reset by default anyway).
- Amber "Fault injected" banner stays → Clear on the banner.
- Backend down → top bar shows "Failing closed"; restart uvicorn.
