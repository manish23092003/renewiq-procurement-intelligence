# RenewIQ Enterprise Frontend (React 19 + TypeScript + Vite)

Procurement Intelligence & Automation UI backed strictly by the FastAPI service (`backend.main:app`) and deterministic `HardenedRenewalEngine`. Zero financial, contractual, approval, or reservation rules are implemented client-side.

## Routes Implemented

- `/overview` — Single-viewer Command Center (or explicit Local Demo Operator Mode overview)
- `/renewals` — Dataset-wide server-filtered, stably sorted, paginated Renewal List (`Pilot` & `Rollout`)
- `/renewals/:questionId` — Five-group Decision Detail (Header, Financial Analysis, Approval Governance, Ownership & Reservation, Next Action)
- `/renewals/:questionId/timeline` — Time Travel Point-in-Time Snapshot Simulator & Historical Feed (`visible_at <= qtime`)
- `/renewals/:questionId/evidence` — Evidence Explorer & Document Inspector (Supporting, Contextual, Rejected `reason_code`s, Recorded vs Effective dates)
- `/renewals/:questionId/explain` — Managerial Decision Brief & Expandable Technical Rule Trace
- `/renewals/:questionId/actions` — Safe Non-Binding Action Center (`request_hold` capacity draft with zero pricing disclosure)
- `/automation` — Incremental `v1.0` Event Ingestion & Atomic Re-Evaluation Console
- `/system` — Live Backend Health + Recorded Workspace Verification Reports

## Viewer Scope & Operator Directory Model

- **Ordinary Viewer Mode (Default)**: Resolves strictly a single active viewer via `GET /api/viewer/context`, scopes `/overview` and `/renewals` to `(org, viewer)`, and presents no impersonation selector.
- **Local Demo Operator Mode (Explicit Toggle)**: Unlocks `GET /api/admin/summary`, paginated cross-room viewer discovery (`GET /api/admin/viewers` across all 200 Rollout viewers), and dataset-wide cross-room filtering on `/renewals` via `X-RenewIQ-Admin-Scope: local-demo-operator`.

## Optional Environment Variables

Copy `../.env.example` to `frontend/.env.local` only if overriding local proxy/API defaults:

- `VITE_API_BASE_URL` — Leave empty to use Vite's `/api` proxy (recommended). Set only for direct API calls (`http://127.0.0.1:8000`).
- `VITE_PROXY_TARGET` — Proxy destination used by `vite dev` and `vite preview` (defaults to `http://127.0.0.1:8000`).

## Run Locally (Windows PowerShell)

Terminal 1 — Start the FastAPI backend from the repository root (`http://127.0.0.1:8000`):

```powershell
.\.venv-api\Scripts\Activate.ps1
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Terminal 2 — Install dependencies (`npm ci` or `npm install`) and start Vite (`http://127.0.0.1:5173`):

```powershell
Set-Location frontend
npm ci
npm run dev
```

Production build & local preview (`http://127.0.0.1:4173`):

```powershell
Set-Location frontend
npm run build
npm run preview
```

## Run Frontend Tests & Typecheck/Build

```powershell
Set-Location frontend
npm test
npm run build
```

See [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md) and [../FINAL_FRONTEND_QA.md](../FINAL_FRONTEND_QA.md) for architecture and QA details.
