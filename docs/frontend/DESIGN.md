# Frontend Design Doc: AuthZ Integrity Console

Single source of truth for how the frontend looks and behaves. If a screen, component or string is not covered
here, extend this doc first, then build. Every page must be buildable from these rules without new visual decisions.

---

## 1. Product framing

**What it is:** a research console for a multi-tenant industrial RAG backend. It lets a viewer:
1. ask questions as a factory user and see only what that user may see;
2. break things on purpose (mislabels, tampering, stale permissions, registry outages);
3. watch four systems (B1, B2, B3, P) respond to the same query side by side;
4. operate the integrity layer (policies, quarantine, recovery, reconciliation, audit).

**Audience:** professor/reviewers during a live demo, and the team while running experiments.

**Tone:** an industrial control room, not a marketing site. Calm, dense, precise. Red appears only when
something actually leaked or failed.

### Design principles
| # | Principle | Means in practice |
|---|---|---|
| 1 | **Evidence over decoration** | Every visual element maps to a backend field. No illustrations, no gradients, no hero sections |
| 2 | **Red is earned** | Red only for: a leak (unauthorized chunk released), `TAMPER`, `FAIL_CLOSED`/503. Normal denials are grey |
| 3 | **Same thing, same look** | A reason code, a system name, a doc ID or an epoch looks identical on every screen |
| 4 | **Never color alone** | Every status = color + icon + text label |
| 5 | **Show the boundary** | Anything that crossed the enforcement boundary (released text) is visually distinct from hints/metadata |
| 6 | **Presentable** | Readable on a projector at 1280×720; Presenter Mode scales type (see §9) |

---

## 2. Visual foundations

### 2.1 Color tokens (CSS variables, light theme is the default and the demo theme)

```css
:root {
  /* neutrals (slate) */
  --bg:            #F7F8FA;   /* app background */
  --surface:       #FFFFFF;   /* cards, tables, drawers */
  --surface-2:     #F1F3F6;   /* table header, code blocks, subtle fills */
  --border:        #E2E6EC;
  --border-strong: #CBD2DC;
  --text:          #111827;
  --text-2:        #4B5563;   /* secondary text */
  --text-3:        #8A94A6;   /* hints, timestamps */

  /* brand / interactive */
  --primary:       #0F5C73;   /* deep teal: buttons, links, active nav, system P accent */
  --primary-hover: #0B4A5D;
  --primary-soft:  #E6F2F5;
  --focus:         #2D9CDB;

  /* semantic */
  --ok:            #1E8E5A;  --ok-soft:      #E7F5EE;   /* ALLOW, healthy, authorized */
  --neutral-deny:  #6B7280;  --neutral-soft: #F1F2F4;   /* POLICY, RETIRED: expected denials */
  --warn:          #B7791F;  --warn-soft:    #FDF5E6;   /* MISMATCH, MISSING */
  --info:          #3B5BDB;  --info-soft:    #ECF0FD;   /* STALE, reindex, epoch changes */
  --quarantine:    #7048C8;  --quarantine-soft: #F1ECFB;/* QUARANTINED, quarantine queue */
  --danger:        #C62828;  --danger-soft:  #FDECEC;   /* LEAK, TAMPER, FAIL_CLOSED, 503 */
}
```

Dark theme is optional and must reuse the same token names; never hard-code hex in components.

### 2.2 Reason codes (backend `Reason` enum): the canonical mapping

| Code | Label (UI) | Token | Icon (lucide) | Meaning to show in tooltip |
|---|---|---|---|---|
| `ALLOW` | Allowed | `--ok` | `check-circle-2` | Registry ACL permits this subject |
| `POLICY` | Not permitted | `--neutral-deny` | `minus-circle` | Subject lacks access per registry |
| `MISMATCH` | Label mismatch | `--warn` | `git-compare` | Index tenant ≠ registry owner (corruption) |
| `MISSING` | Missing data | `--warn` | `file-question` | No registry record or payload fields absent |
| `STALE` | Stale index | `--info` | `history` | Index reflects an older policy version |
| `TAMPER` | Tampered | `--danger` | `shield-alert` | Signature over auth attributes invalid |
| `QUARANTINED` | Quarantined | `--quarantine` | `lock` | Document isolated pending recovery |
| `RETIRED` | Retired | `--neutral-deny` | `archive` | Document retired |
| `FAIL_CLOSED` | Failed closed | `--danger` | `power-off` | Authorization could not be established |
| `REGISTRY_ERROR_FALLBACK` (B3 only) | Fail-open fallback | `--danger` | `alert-triangle` | Baseline fell back to metadata filter |

Unknown codes render with `--neutral-deny`, `help-circle` icon, and the raw code.

### 2.3 Systems

| System | Full name (tooltip) | Chip style |
|---|---|---|
| **B1** | Shared index + metadata filter | outline, `--text-2` |
| **B2** | Separate collection per tenant | outline, `--text-2` |
| **B3** | Shared index + naive registry check | outline, `--text-2` |
| **P** | Authorization-integrity layer (ours) | filled `--primary`, white text |

Order is always **B1 · B2 · B3 · P**, left to right / top to bottom. P is never hidden in comparisons.

### 2.4 Tenants
Tenant IDs (`F1`, `F2`, `F3`, `PLATFORM`) render as a square monogram chip. Tenant colors are **only** for
small identification marks (2px left border or monogram fill at 15% opacity), never for status:
`F1 #0F766E`, `F2 #9333EA`, `F3 #C2410C`, `PLATFORM #334155`, other tenants: hash into this list.

### 2.5 Typography
| Role | Font | Size / line | Weight |
|---|---|---|---|
| UI text | Inter (fallback system-ui) | 14 / 20 | 400 |
| Small / meta | Inter | 12 / 16 | 400–500 |
| Section title | Inter | 16 / 24 | 600 |
| Page title | Inter | 20 / 28 | 600 |
| Big number (scoreboard) | Inter, tabular-nums | 28 / 32 | 600 |
| IDs, codes, epochs, JSON | JetBrains Mono (fallback ui-monospace) | 12–13 / 18 | 500 |

Rules: doc IDs, chunk IDs, request IDs, reason codes, canary strings, epochs → **always monospace**.
Numbers in tables → `font-variant-numeric: tabular-nums`. No font sizes outside this table.

### 2.6 Spacing, shape, elevation
- 4px base scale: 4, 8, 12, 16, 24, 32, 48. Card padding 16; page gutter 24.
- Radius: 6 (inputs, chips), 10 (cards, drawers), 999 (pills).
- Elevation: borders, not shadows. Only drawers/dialogs/toasts get `0 8px 24px rgba(17,24,39,.12)`.
- Icons: lucide-react, 16px inline, 20px in nav, stroke 1.75.

### 2.7 Motion
150–200ms ease-out for hovers, drawers and toasts. No looping animation except the 8px health dot pulse while
`/health` is failing. Respect `prefers-reduced-motion`.

---

## 3. Layout and navigation

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ TopBar 56px: [◆ AuthZ Integrity Console]   epoch #142  ● Registry OK   [F2 · f2_eng ▾] │
├──────────┬───────────────────────────────────────────────────────────────────┤
│ SideNav  │  Page header (title, one-line description, primary action)       │
│ 232px    │  ───────────────────────────────────────────────────────────────  │
│          │  Content (max-width 1440, 24px gutter)                           │
│ Ask      │                                                                   │
│ Attack Lab│                                                                  │
│ Policies │                                                                   │
│ Integrity│                                                                   │
│ Audit    │                                                                   │
│ System   │                                                                   │
└──────────┴───────────────────────────────────────────────────────────────────┘
```

- **TopBar** (always visible): product name; `EpochPill` (current epoch from `/health` or `/dev/state`);
  `HealthDot` (polls `/health` every 5s; green "Registry OK" / red pulsing "Failing closed"); `IdentityMenu`
  (current user chip, switch user, sign out). If a registry fault is active (from `/dev/state`), show an amber
  banner under the TopBar: "Fault injected: registry `down`. [Clear]".
- **SideNav** items are role-aware: `Policies` for `admin`/`platform_admin`; `Integrity` for `platform_admin`.
  `Attack Lab`, `Audit` and `System` appear only when dev endpoints are reachable (`GET /dev/state` 200), under a
  "Research" divider.
- Breakpoints: ≥1280 full layout; 1024–1279 SideNav collapses to icons; <1024 not a target (show a notice).

---

## 4. Screens

### 4.1 Sign in (persona picker)
Grid of user cards from `GET /dev/users`, grouped by tenant. Card: tenant monogram, `user_id` (mono), role,
department. Click → `POST /dev/token/{user_id}` → store token → `GET /me` → route to **Ask**.
If dev endpoints are unavailable, show a single "Paste token" input instead.

### 4.2 Ask (tenant view): `POST /query`
- Large query input + K selector (1–20, default 5) + Ask button. Enter submits.
- **Result header strip:** `released N` · denied summary as `ReasonBadge ×count` · `EpochPill` · total latency.
- **Chunk cards** (released text = inside the boundary): left 3px border `--ok`; header: doc ID (mono),
  chunk ID (mono, muted), score (3 decimals); body: text, max 6 lines, "Show more".
- **Timing bar:** stacked horizontal bar epoch/search/decide/fetch in ms with legend (neutral greys + primary for
  decide).
- 503 → full-width `FailClosedPanel`: shield icon, "Authorization unavailable. Nothing was released.",
  backend `error` code in mono, "Retry" button.
- Empty → "No authorized results. N candidates were denied." (only if denied > 0).

### 4.3 Attack Lab: `/dev/fault`, `/dev/compare`, `/dev/state`, `/dev/config`, `/policy/revoke`
Three zones:
1. **Scenario rail (left, 320px):** preset cards F1, F1b, F2, F3, F4, F5, Ablation (see build prompt for
   exact payloads). Each card: code chip (`F2`), title, one-line description, `Run` button, and after running
   a small result line (e.g. "Injected F1-INJ003, canary CANARY-F1-INJ003"). A "Custom fault" accordion holds
   raw forms for every `/dev/fault` type.
2. **Query bar (top):** user select (from `/dev/users`), query input (prefilled by the preset's suggested
   query), K, "Compare" button.
3. **Comparison grid:** 4 equal columns B1 · B2 · B3 · P. Column header: `SystemChip`, full name, and a
   **verdict tile**:
   - leaked > 0 → `--danger-soft` tile, `LEAK` label, big number = leaked chunks, canaries listed in mono;
   - error `AUTHZ_UNAVAILABLE` → `--danger-soft` tile "Failed closed (503)": this is *correct* for P; add a
     small `--ok` "safe" tag next to it because nothing was released;
   - else → `--ok-soft` tile "No leak", released count.
   Below: chunk rows (doc ID, true doc ID if different with `git-compare` icon, authorized ✓/✗, canary chips,
   snippet 2 lines). Unauthorized rows: `--danger-soft` background and a `LEAK` pill. Footer: denied
   `ReasonBadge`s and total latency.
- **Scoreboard** above the grid: per system, leaked chunks / canaries exposed, cumulative for the session
  (client-side tally, resettable).

### 4.4 Policies: `GET /documents`, `/policy/grant|revoke|reassign`, `POST /ingest`
- Table: doc ID · owner (tenant chip) · classification · policy version (mono) · status (badge) · ACL (chips
  `department F1:maintenance`) · actions.
- Row click → **ACL Drawer** (480px): ACL list with remove (→ revoke, confirm dialog), add form
  (principal type select + principal ID input → grant). Platform admins also see "Reassign owner".
- After every change: toast "Policy updated · epoch #143" with `--info` accent; refetch table and epoch.
- "Upload document" button → dialog with doc ID, declared tenant, textarea. Result mapping: 200 `indexed` →
  success toast; 202 `quarantined` → `--quarantine` toast with reason; 422 `rejected` → inline error with reason.

### 4.5 Integrity (platform admin): `GET /quarantine`, `POST /quarantine/{id}/recover`, `POST /reconcile`, `POST /dev/reindex`
- KPI row: open quarantine count · reindex queue size (from `/dev/state`) · last reconcile time.
- Quarantine table: doc ID · reason badge · observed vs expected (two mono key/value columns; parse JSON strings)
  · detected (relative time) · "Recover" button → outcome toast (`restored` ok; anything else warn).
- "Run reconciler" button → result card: scanned, consistent, violations grouped by reason (doc ID chips),
  stale refreshed list.
- "Process reindex queue" button → toast with refreshed chunk count.

### 4.6 Audit: `GET /dev/audit`
- Filter bar: request ID (mono input), system, decision, reason; limit select.
- Decisions table (virtualized): time · system chip · user · chunk ID · doc ID · decision · reason badge · epoch
  · detail. Clicking a request ID filters to it.
- Events list: time · kind chip · payload (collapsed JSON viewer).
- Footer note (always visible): "Audit never stores document text." (true by design; reinforces the boundary.)

### 4.7 System: `GET /dev/state`, `PATCH /dev/config`, `/dev/fault` (registry), `POST /dev/reset`, `GET /health`
- Config card with switches/inputs: HMAC, auto-quarantine, decision cache, sync refresh, overfetch, K, B3 TTL,
  B3 on-error. Read-only: consistency mode, staleness ms, late binding, embedder.
- Registry fault card: segmented control none/down/timeout/error/malformed/empty + latency ms.
- Counters: documents, chunks, open quarantine, reindex queue, cache hits/misses.
- Danger zone: "Reset demo world" (confirm dialog) → `POST /dev/reset`, then invalidate all queries and clear the
  session scoreboard.

---

## 5. Component library (build once, reuse everywhere)

| Component | Props | Notes |
|---|---|---|
| `ReasonBadge` | `code`, `count?` | Mapping from §2.2; tooltip with meaning |
| `SystemChip` | `system` | §2.3 |
| `TenantChip` | `tenant` | Monogram + ID |
| `MonoId` | `value`, `copy?` | Truncate middle beyond 28 chars; copy-to-clipboard icon on hover |
| `EpochPill` | `epoch` | `epoch #142`; flashes `--info-soft` 600ms when value changes |
| `HealthDot` | — | Polls `/health` |
| `LeakPill` | — | Red `LEAK` |
| `VerdictTile` | `result` | Attack Lab column header |
| `ChunkCard` / `ChunkRow` | chunk | Card in Ask; row in Attack Lab |
| `TimingBar` | `timings_ms` | Stacked bar + legend |
| `FailClosedPanel` | `onRetry` | 503 state |
| `JsonViewer` | `value` | Collapsible, mono, parses JSON strings safely |
| `KeyValue` | `items` | Two-column mono |
| `ConfirmDialog` | `title`, `body`, `danger?` | Required for revoke, reassign, reset |
| `EmptyState` | `icon`, `title`, `hint` | Never a blank area |
| `ErrorCallout` | `error` | Maps `ApiError` (see build prompt) to text |

## 6. States (every data view must define all five)
Loading → skeleton rows matching final layout (no spinners for >300ms loads) · Empty → `EmptyState` ·
Error → `ErrorCallout` + retry · 503 → `FailClosedPanel` · Success.

## 7. Copy rules
- Sentence case everywhere. No exclamation marks. No emojis.
- Say what happened, then what it means: "Denied 3 candidates (2 label mismatch, 1 not permitted)."
- Reason codes appear as the badge label + mono code in tooltip, never invented synonyms.
- Never say "secure" or "unhackable". Say "no leak observed" / "nothing was released".
- Times: relative ("12s ago") with absolute local time in tooltip. Latency: `12.4 ms`.

## 8. Accessibility
WCAG AA contrast with the tokens above; visible focus ring `2px var(--focus)`; all actions keyboard reachable;
tables have header cells; icons in badges `aria-hidden` with text label present; toasts `role="status"`;
destructive dialogs trap focus.

## 9. Presenter Mode
Toggle with `Shift+P` or the IdentityMenu: root font 14→17px, hides Audit/System from nav, hides raw JSON,
widens Attack Lab columns, and shows the scenario's one-line explanation as a caption above the grid.
State persisted in `sessionStorage`.

## 10. Do / Don't
| Do | Don't |
|---|---|
| Use tokens and components from this doc | Hard-code colors or add new badge styles |
| Keep P visually primary in comparisons | Hide baselines or reorder systems |
| Show canary strings exactly as returned | Truncate a canary or reason code |
| Show 503 from P as "safe: nothing released" | Treat P's 503 as a bug state |
| Use dense tables | Use card grids for tabular data |

## 11. Addenda (decisions made while building; same rules apply)

| Topic | Rule |
|---|---|
| Document status badge (Policies) | `active` → pill "Active" in `--ok`/`--ok-soft`; `quarantined` → `ReasonBadge QUARANTINED`; `retired` → `ReasonBadge RETIRED` |
| Presenter Mode on Attack Lab | Page header hidden; SideNav collapses to icons; order becomes query bar → scenario caption → grid → scoreboard, so the verdict tiles fit a 1280×720 projector |
| Scenario rail | Sticky, scrolls independently of the grid (max height = viewport − top bar − banner) |
| Preset step log | Each card lists its steps in mono after running (reset, injection with doc ID + canary, ingest status per system, config/fault changes, final leak summary). Custom faults log under the accordion |
| Reassign owner | ACL is replaced with `tenant <new_owner>`; always behind `ConfirmDialog` |
| Audit filters | Backend filters `request_id` and `limit`; system, decision and reason filter client-side on the returned rows |
| "Last reconcile" KPI | Client-side, this session only (backend does not expose it) |
| Health dot when backend is unreachable | Same as `/health` 503: red pulsing "Failing closed", tooltip "Backend unreachable" |
| Toasts | Border-left accent by meaning: success `--ok`, warning `--warn`, error `--danger`, policy change `--info`, quarantine `--quarantine` |
