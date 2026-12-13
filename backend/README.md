# RenewIQ FastAPI Backend (`backend.main:app`)

Local FastAPI backend exposing the verified `HardenedRenewalEngine` (`../renewal_solver_hardened.py`) and `pipeline_runner.py` v1.0 incremental event ingestion without duplicating procurement decision rules.

## Setup & Run (Windows PowerShell)

Run from the **repository root** directory:

```powershell
python -m venv .venv-api
.\.venv-api\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify the running server:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

Interactive OpenAPI documentation:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

## Endpoints Overview

| Method & Endpoint | Access Boundary & Purpose |
|---|---|
| `GET /api/health` | Readiness, API version, and lazily loaded dataset names (`application/json; charset=utf-8`). |
| `GET /api/datasets` | Allowlisted `pilot` / `rollout` catalog with table & question counts. |
| `GET /api/viewer/context` | Returns strictly the active single ordinary viewer identity (`org`, `viewer`, `name`, `role`, `authorized_questions`, `total_questions`); fails closed (`403 ACCESS_DENIED`) on unknown or mismatched org/viewer. |
| `GET /api/admin/viewers` | **Local demo operator boundary**: requires loopback client + `X-RenewIQ-Admin-Scope: local-demo-operator` (`403 ACCESS_DENIED` otherwise). Supports `limit`, `offset`, `org` filter, and search across all dataset viewers (including `rollout` viewers past row 250). |
| `GET /api/summary` | Viewer- & organization-scoped KPIs (`org` & `viewer` required; `403 ACCESS_DENIED` otherwise). |
| `GET /api/admin/summary` | **Local demo operator boundary**: requires loopback client + `X-RenewIQ-Admin-Scope: local-demo-operator`; dataset-wide authorized aggregate. |
| `GET /api/questions` | Dataset-wide pre-pagination filtering (`org`, `viewer`, `task`, `action`, `state`, `risk`, `authorized`, `search`) and stable sorting (`sort_by`, `sort_dir`) derived from cached `HardenedRenewalEngine` outputs; redacts unauthorized items. |
| `GET /api/questions/{question_id}` | Five-group official decision (`agreement`, `price`, `approval`, `followup`, `next`) with unauthorized task/text redaction. |
| `GET /api/questions/{question_id}/evidence` | Fail-closed (`403`); authorized supporting evidence with `recorded_at` vs `effective_at`, withdrawn content redaction, and claim trace metadata. |
| `GET /api/questions/{question_id}/explain` | Fail-closed (`403`); shared-rule claim traces and rejected candidate `reason_code` explanations. |
| `GET /api/questions/{question_id}/draft` | Fail-closed (`403`); deterministic human-review-only action preview (capacity-only supplier draft on `request_hold` with zero pricing disclosure). |
| `GET /api/questions/{question_id}/timeline` | Fail-closed (`403`); strictly historical room/task timeline (`visible_at <= qtime`, point-in-time employee labels). |
| `POST /api/events` | Atomic in-memory `v1.0` event ingestion (append-only `insert` on historical tables; timestamped `replace` restricted to `tasks` & `staff`). Never mutates JSONL files on disk. |

## Security Boundaries & Limitations

- Binds to `127.0.0.1:8000` by default with localhost-only CORS origins (`localhost`/`127.0.0.1` ports `3000`, `4173`, `5173`, `8000`) allowing `X-RenewIQ-Admin-Scope`.
- Demo session parameters are **not** production OIDC/JWT caller authentication; keep deployment local unless wrapped with upstream authentication.
- Accepted events live strictly in memory and reset upon server restart.

## Running Backend Tests

From the repository root:

```powershell
.\.venv-api\Scripts\python.exe -m unittest discover -s backend\tests -v
```

See [API_ARCHITECTURE.md](API_ARCHITECTURE.md) and [API_TEST_REPORT.md](API_TEST_REPORT.md) for detailed contract and test coverage.
