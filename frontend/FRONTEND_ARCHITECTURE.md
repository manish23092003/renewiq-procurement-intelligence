# RenewIQ Enterprise Frontend Architecture Plan

## 1. Visual Design System & Layout Philosophy

- **Visual Direction**: High-precision enterprise procurement and financial workbench inspired by Linear's dense hierarchy, Stripe's tabular financial precision, and Ramp's spend-control workflow clarity.
- **Palette Tokens**:
  - Navigation Rail (`--navy-950`): `#172D48` (hover `#1F3B5C`, active item `#24456E`, subtle `#294971` border)
  - Workspace Canvas (`--canvas`): `#F5F6F8`
  - Crisp Surface (`--surface`): `#FFFFFF` (`1px solid #E2E7EE` hairline borders, subtle `#F8FAFC` header/zebra bands)
  - Primary Accent (`--blue-600`): `#3869D4`
  - Semantic Statuses (restrained): Success `#188568`, Warning `#B45309`, Danger `#B91C1C`, Neutral `#475569`
- **Typography**: System-native Inter sans stack with `font-variant-numeric: tabular-nums` enforced for all INR figures, bps, timestamps, and counts; monospace stack (`JetBrains Mono`, `Consolas`, `ui-monospace`) for record IDs, reason codes, and ledger identifiers. Zero CDN runtime dependencies so offline evaluations render cleanly.

## 2. Backend OpenAPI Alignment (Source of Truth)

Verified directly against `http://127.0.0.1:8000/openapi.json` (`RenewIQ Procurement Intelligence API 0.3.0`):

| Capability | Endpoint | Scope / Security Contract |
|---|---|---|
| Health | `GET /api/health` | Readiness, version, `loaded_datasets`, `available_datasets` |
| Datasets | `GET /api/datasets` | Allowlisted `pilot` / `rollout` record and question counts |
| Viewer Session | `GET /api/viewer/context?dataset=&org=&viewer=` | **Ordinary User Session**: resolves single active session identity without exposing sibling or cross-org viewers |
| Operator Viewers | `GET /api/admin/viewers?dataset=&limit=&offset=&org=&search=` | **Explicit Local Demo Operator Boundary**: requires loopback + `X-RenewIQ-Admin-Scope: local-demo-operator`; complete paginated viewer discovery across Pilot/Rollout |
| Viewer Summary | `GET /api/summary?dataset=&org=&viewer=` | **Ordinary User Default**: strict `(org, viewer)` scope (`403 ACCESS_DENIED` if omitted or cross-org) |
| Operator Summary | `GET /api/admin/summary?dataset=` | **Explicit Local Demo Operator Boundary**: requires loopback client + `X-RenewIQ-Admin-Scope: local-demo-operator` header |
| Question List | `GET /api/questions?dataset=&limit=&offset=&task=&org=&viewer=&action=&state=&risk=&authorized=&search=&sort_by=&sort_dir=` | Dataset-wide backend filtering & stable sorting over `HardenedRenewalEngine` outputs before pagination; preserves viewer/org scope and redacts unauthorized fields |
| Decision Detail | `GET /api/questions/{id}?dataset=` | Exact 5 groups (`agreement`, `price`, `approval`, `followup`, `next`); all `null` if unauthorized |
| Evidence | `GET /api/questions/{id}/evidence?dataset=` | Fail-closed `403`; distinguishes `recorded_at` vs `effective_at` & redacted withdrawn content |
| Timeline (Time Travel) | `GET /api/questions/{id}/timeline?dataset=` | Fail-closed `403`; omits all future records (`visible_at <= qtime`), versioned historical staff labels |
| Decision Trace | `GET /api/questions/{id}/explain?dataset=` | Fail-closed `403`; 5 shared-rule `ClaimTrace` blocks with `reason_code` rejections |
| Action Center | `GET /api/questions/{id}/draft?dataset=` | Fail-closed `403`; non-binding `request_hold` capacity draft (`contains_pricing_or_internal_limits: false`) |
| Event Ingestion | `POST /api/events?dataset=` | Validates `EventEnvelopeRequest` (`schema_version="1.0"`), updates in memory only |

**Strict Integrity Rule**: Zero financial arithmetic, bps rounding, approval clearance logic, ownership handoff evaluation, or hold-receipt validation is duplicated in TypeScript. Every verdict, figure, status, and rejection reason renders directly from FastAPI responses verified by Zod schemas.

## 3. Application Routes & Feature Modules

- `/overview` — Command Center (`features/overview`)
- `/renewals` — Searchable, sortable, filterable Renewal List (`features/renewals`)
- `/renewals/:questionId` — Renewal Decision Detail (`features/renewals/DecisionDetailPage.tsx`) inside shared `RenewalDetailLayout`
- `/renewals/:questionId/timeline` — Signature Time Travel Simulator (`features/timeline`)
- `/renewals/:questionId/evidence` — Evidence Explorer & Document Inspector (`features/evidence`)
- `/renewals/:questionId/explain` — Managerial & Technical Decision Explanation (`features/explanations`)
- `/renewals/:questionId/actions` — Safe Non-Binding Action Center (`features/actions`)
- `/automation` — Incremental Event Ingestion Console & Session Audit Log (`features/automation`)
- `/system` — Live Backend Health + Explicitly Labeled Recorded Verification Artifacts (`features/system`)

## 4. Accessibility & Web Guidance Standards

- Semantic `<main>`, `<nav aria-label>`, `<search>`, and single `<h1>` heading hierarchy per view.
- Accessible sortable tables (`<caption>`, `<th scope="col" aria-sort>`, `<button type="button" aria-description="Sortable">`, horizontal scroll region `tabindex={0}` + polite `role="status"` announcer).
- Native `<dialog>` (`showModal()`) with `overscroll-behavior: contain` for operator mode confirmation, event submission preview, and raw document popouts.
- Form validation following input-clear / blur-check / submit-focus patterns with `aria-invalid`, `aria-describedby`, and centralized toast feedback.
