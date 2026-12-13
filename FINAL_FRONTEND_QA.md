# RenewIQ Final Frontend & Discovery QA Report

## 1. Sprint Objectives & Summary of Changes

### Fix 1 — Complete Viewer Discovery & Non-Impersonation Boundaries
- **Backend**:
  - `GET /api/viewer/context` (`backend/main.py`, `engine_service.get_viewer_context`, `schemas.ViewerSessionResponse`): returns strictly the active single ordinary viewer identity (`dataset`, `org`, `viewer`, `name`, `role`, `authorized_questions`, `total_questions`), failing closed (`403 ACCESS_DENIED`) for unknown `(org, viewer)` pairs or cross-organization mismatches.
  - `GET /api/admin/viewers` (`backend/main.py`, `engine_service.list_admin_viewers`, `schemas.AdminViewerListResponse`): protected by loopback host check + `X-RenewIQ-Admin-Scope: local-demo-operator` (`403 ACCESS_DENIED` otherwise). Provides paginated (`limit <= 200`, `offset >= 0`), `org`-filterable, searchable viewer discovery across all viewers in the dataset — eliminating the 250-question discovery ceiling on `rollout` (200 total viewers across 1,201 questions).
- **Frontend**:
  - `frontend/src/app/workspaceContext.tsx`: replaced `useQuestionsQuery(..., { limit: 250 })` viewer enumeration with single-identity `useViewerContextQuery`. Removed `viewerOptions` from ordinary workspace context so ordinary sessions never fetch or expose sibling users.
  - `frontend/src/components/navigation/AppShell.tsx`: removed the viewer impersonation `<select>` dropdown in ordinary mode (`Summary Scope & Access Context` displays only the active session identity and loading/error states). Only after enabling **Local Demo Operator Mode** does the dialog mount `useAdminViewersQuery` with search, `org` isolation filter, `Prev Viewers` / `Next Viewers` pagination, empty/reset states, error/retry states, and per-viewer inspection.
  - `frontend/src/features/overview/OverviewPage.tsx`: passes active `org` and `viewer` server parameters in viewer mode (`limit=100, authorized=true, sort_by='at'`) so ordinary users whose questions fall beyond row 250 in `rollout` still see their complete active queue.

### Fix 2 — Dataset-Wide Renewal Filtering & Stable Server Sorting
- **Backend**:
  - `backend/app/registry.py`: added versioned `question_eval_cache` / `question_eval_cache_version` on `ManagedDataset` invalidated automatically when `POST /api/events` increments `managed.version`.
  - `backend/app/services/engine_service.py` & `backend/main.py`: extended `GET /api/questions` to support dataset-wide pre-pagination filtering (`org`, `viewer`, `task`, `action`, `state`, `risk`, `authorized`, `search`) and stable Timsort sorting (`sort_by` in `default | at | id | task | action | state | risk | authorized`, `sort_dir` in `asc | desc`) derived directly from `HardenedRenewalEngine.answer(q)` outputs. Search and sort keys exclude restricted/unauthorized task descriptions so hidden rooms cannot be inferred by probing filters.
- **Frontend**:
  - `frontend/src/lib/api/schemas.ts`, `client.ts`, `queries/index.ts`: added Zod schemas, typed API helpers, and normalized React Query cache keys for viewer context, admin viewer directory, and full question filters/sorting.
  - `frontend/src/components/tables/SortableTable.tsx`: added optional controlled server-sort props (`sortKey`, `sortDirection`, `onSortChange`) preserving `aria-sort` semantics and live-region announcements while keeping client sorting backward-compatible.
  - `frontend/src/features/renewals/RenewalsPage.tsx`: wired `search`, exact `task` lookup, `action`, `state`, `risk`, `authorized`, and `SortableTable` sort columns directly to `GET /api/questions` with automatic pagination reset and viewer-mode `(org, viewer)` scoping (`Operator Dataset-Wide Filter Mode` when explicit operator mode is active). No procurement business rules were duplicated in TypeScript.

### Fix 3 — Targeted UX Quality Review Fixes
- Fixed `readInitialDataset()` in `frontend/src/app/workspaceContext.tsx` to persist explicit URL `?dataset=pilot|rollout` deep-link parameters into `sessionStorage` so subsequent route transitions keep consistent dataset context (resolving a `404` caught during Playwright multi-route navigation after switching datasets).
- Updated `Recent Visible Activity` in `frontend/src/features/overview/OverviewPage.tsx` to show `LoadingSkeleton` rather than transiently flashing `"No Authorized Feed"` while initial viewer context resolves.
- Replaced header placeholder `"discovering"` with `"resolving"` in `frontend/src/components/navigation/AppShell.tsx` and added `aria-label="Operator viewer directory"` for assistive tech and clean DOM scoping.
- Passed `org` scope in `frontend/src/features/timeline/TimelinePage.tsx` sibling snapshot queries (`siblingsQuery`) and aligned `RECORDED_TEST_REPORTS` in `frontend/src/features/system/SystemHealthPage.tsx` with actual verified suite counts (`22/22 PASS` backend, `13/13 PASS` frontend).

---

## 2. Final Automated Verification Results

All checks below ran cleanly after the final code edit:

| Check / Suite | Exact Command | Outcome | Scope / Notes |
|---|---|---|---|
| Core, Hardened & Pipeline Tests | `python -m unittest discover -s tests -v` | **41/41 PASS** (`OK`, 5.633s) | Temporal privacy, withdrawn sanitization, bps math, `--input-dir`, atomic incremental updates, pipeline runner |
| FastAPI Backend Security & API Tests | `.\.venv-api\Scripts\python.exe -m unittest discover -s backend/tests -v` | **22/22 PASS** (`OK`, 3.640s) | Includes `test_27_admin_viewer_discovery_pagination_and_security` (`rollout` >250 viewer discovery) and `test_28_dataset_wide_question_filtering_sorting_and_privacy` |
| Frontend TypeScript + Production Build | `npm run build` (`tsc -b && vite build`) | **PASS** (0 errors, 7.74s) | Clean bundle emitted in `frontend/dist/` |
| Frontend Vitest + Testing Library Suite | `npm test` (`vitest run`) | **13/13 PASS** (15.85s) | Covers non-impersonation ordinary session, paginated operator viewer directory + org filter + empty/error/retry states, server-side `/renewals` filters & sort, Time Travel, Evidence, Explain, Action Draft, Automation, System, 404, Mobile nav |
| Pilot Official Checker via Pipeline | `python pipeline_runner.py --dataset pilot --check` | **PASS** (`answered=121/121 events=0 rejected=0 checker=PASS`) | Ran after all code edits via subprocess `Renewal/check.py` |
| Rollout Official Checker via Pipeline | `python pipeline_runner.py --dataset rollout --check` | **PASS** (`answered=1201/1201 events=0 rejected=0 checker=PASS`) | Ran after all code edits via subprocess `Renewal/check.py` |
| Protected Files Integrity Check | SHA-256 comparison against backup `WorkElate-Renewal-Solution-FINAL-BACKEND` | **UNMODIFIED** | `renewal_solver.py` (`D05BF23F...`) and `Renewal/check.py` (`8632CFF1...`) byte-identical |

---

## 3. Live Playwright Browser QA (Desktop `1440x900` & Mobile `390x844`)

Verified against live FastAPI (`127.0.0.1:8000`) + `vite preview --host 127.0.0.1 --port 4173 --strictPort`:
- Post-final-edit desktop (`1440x900`) re-verification on rebuilt bundle: `/overview?dataset=pilot` (`xaa10b75e30fd`, single-viewer session), `/renewals/x29e267e6f08b/timeline`, `/evidence` (`MISSING_HOLD_PREFIX`), `/actions` (`HOLD PN-N12 / Capacity reservation`), and `/system` (`22/22 PASS`) completed with **0 console errors and 0 warnings**, confirming URL `?dataset=pilot` persistence across navigation.
- Pre-final-edit Rollout & mobile Playwright verification (`1440x900` and `390x844`; UI behavior unchanged in final polish edits except activity skeleton / `?dataset=` storage sync / label wording):
  - `Rollout (1,201 queries)` -> Ordinary session displayed `Leena Das (lead)` (`TW / xb1cbf3a989f9`, `10/10 authorized`) with zero viewer dropdown. Enabling Local Demo Operator Mode unlocked `Operator Viewer Directory (rollout)` showing `200 total viewers`, working `Page 1 of 10` -> `Page 2 of 10` pagination (`12_rollout_operator_directory.png`).
  - `/renewals` (Rollout, Operator Mode) -> Filtered across all **1,201** records (`Next Action = Review Price` + `Financial Risk = Over limit`), returning `Showing 1–50 of 79 matching records` sorted cleanly by `Question ID` ascending (`x0032879ad832`, ...; `13_rollout_renewals_filtered.png`).
  - Mobile viewport (`390x844`) across `/renewals/x29e267e6f08b/timeline` and `/renewals`: mobile drawer opened/closed cleanly (`14_mobile_timeline_nav.png`) and horizontal overflow check passed (`innerWidth: 390`, `scrollWidth: 375`, `overflowX: false`).

Archived QA screenshots:
- `12_rollout_operator_directory.png` (Rollout 200-viewer paginated Operator Directory)
- `13_rollout_renewals_filtered.png` (Rollout 1,201-question dataset filtered server-side by `Review Price` + `Over limit`)
- `14_mobile_timeline_nav.png` (Mobile `390x844` drawer on Time Travel route)

---

## 4. Remaining Limitations

1. **In-Memory Incremental Updates Only**: `POST /api/events` keeps mutations in server memory for process lifetime; restarting Uvicorn resets datasets to original immutable JSONL files.
2. **Local Single-Host Authentication Boundary**: The demo backend assumes loopback local execution (`127.0.0.1`) and header-gated local operator toggle (`X-RenewIQ-Admin-Scope: local-demo-operator`); multi-tenant production deployment would require upstream OAuth/OIDC/JWT authentication binding request principals to `(org, viewer)`.
3. **Full Evaluation Pass on First Lazy Filter/Cache Build**: The first dataset-wide filtered query or admin viewer directory call on a fresh dataset version evaluates all questions into `ManagedDataset.question_eval_cache`; subsequent paginated, sorted, or filtered queries hit the cached evaluations until `POST /api/events` increments `managed.version`.
4. **Live Browser Requires Local Backend + Preview/Dev Processes**: Running the UI manually requires launching Uvicorn (`.venv-api\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`) and Vite (`npm run dev` or `npm run preview` inside `frontend/`).
