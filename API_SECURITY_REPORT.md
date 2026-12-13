# API Security, Access Control & Encoding Report

## 1. Access Control Audit Across Every Endpoint

Every API route was audited against the official access and privacy model (`Renewal/GUIDE.md`):

- **Viewer Authorization Rule (`_authorize_question` / `_is_question_authorized`)**:
  - Resolves `task` via `engine._task_at(q.get("task"), qtime)`.
  - Requires `task["org"] == q["org"]` and `qtime >= task_at` (fails closed before task creation timestamp and across organizations).
  - Requires `engine.is_authorised(org, task["room"], viewer, qtime)` (latest `grant` vs `revoke` `<= qtime`, with simultaneous grant/revoke tie-broken fail-closed to `revoke`).

| Endpoint | Unauthorized Behavior & Privacy Guarantees | Status |
|---|---|---|
| `GET /api/health` | Exposes only readiness, version, and allowlisted dataset preset names (`pilot`, `rollout`); zero task, org, or room data. | Audited |
| `GET /api/datasets` | Exposes only table row counts and `question_count` for allowlisted datasets; rejects client paths. | Audited |
| `GET /api/summary` | **Viewer- & org-scoped**: requires explicit `org` and `viewer` query params (`403 ACCESS_DENIED` if omitted, unknown, or mismatched org). Aggregates strictly `(q["org"] == org and q["viewer"] == viewer and _is_question_authorized(managed, q))` with zero hidden room/org counts (`scope="viewer"`). | Hardened & Verified |
| `GET /api/admin/summary` | **Explicit local operator demo boundary**: separated from `/api/summary`, restricted to loopback hosts (`127.0.0.1`, `::1`, `localhost`) AND exact header `X-RenewIQ-Admin-Scope: local-demo-operator` (`403 ACCESS_DENIED` otherwise). | Hardened & Verified |
| `GET /api/questions` | For unauthorized items (`authorized=False`), redacts `task=None`, `text=None`, and `decision_summary=None`; when `?task=<id>` is supplied, excludes unauthorized questions (`_is_question_authorized` check) to prevent probing hidden task IDs. | Hardened & Verified |
| `GET /api/questions/{id}` | Returns `authorized=False`, `question.task=None`, `question.text=None`, and official all-`null` groups (`agreement: null, price: null, approval: null, followup: null, next: null`). | Hardened & Verified |
| `GET /api/questions/{id}/evidence` | Fails closed with `HTTP 403 ACCESS_DENIED`. Authorized callers see only same `(org, room)` records with `_is_visible_at <= qtime`, sanitized for withdrawn private fields. | Audited & Verified |
| `GET /api/questions/{id}/explain` | Fails closed with `HTTP 403 ACCESS_DENIED`. Authorized callers see shared-rule claim traces bounded to `(org, room)` and `<= qtime`, with withdrawn private fields redacted. | Hardened & Verified |
| `GET /api/questions/{id}/draft` | Fails closed with `HTTP 403 ACCESS_DENIED`. Capacity-only drafts exclude internal pricing and `year_one_limit` / `max_bps`, and resolve owner labels via `_staff_at(owner, qtime)`. | Hardened & Verified |
| `GET /api/questions/{id}/timeline` | Fails closed with `HTTP 403 ACCESS_DENIED`. Future events (`visible_at > qtime`) completely omitted; cross-org/cross-room records excluded; withdrawn private fields redacted; employee names/roles resolved point-in-time via `_staff_at(..., at=event_dt)`. | Hardened & Verified |
| `POST /api/events` | Validates v1.0 envelope (`ConfigDict(extra="forbid")`), monotonic `sequence` / non-decreasing `emitted_at`, disallows `"replace"` on historical event tables or without `emitted_at`, applies atomically under `managed.lock`, never touches disk JSONL files. | Hardened & Verified |

## 2. Transport, Binding & Input Hardening

- **Dataset Allowlist**: `ALLOWED_DATASETS` accepts only `"pilot"` and `"rollout"`; arbitrary paths (e.g., `../Renewal`, `1000`, `custom`) fail with `HTTP 400 INVALID_DATASET`.
- **Host & CORS**: Uvicorn defaults to `127.0.0.1:8000`; `CORSMiddleware` restricts origins to localhost development origins (`localhost`/`127.0.0.1` ports `3000`, `4173`, `5173`, `8000`) with `allow_credentials=False`.
- **Structured Error Handling**: Global FastAPI exception handlers catch `DatasetSelectionError`, `QuestionNotFoundError`, `AuthorizationDeniedError`, `EventRejectionError`, `RenewalValidationError`, `RequestValidationError`, and `Exception` (`500 INTERNAL_ERROR`), returning typed `ErrorResponse` JSON without tracebacks or filesystem paths.

## 3. UTF-8 Encoding & Windows `Iâll` Root-Cause Verification

Investigated displayed corruption (`Iâll` instead of `I’ll` in Arjun Mehta's `16:07` chat message `x739c3b5e4ac7` / earlier `x26974fdb6f32`):
1. **Source JSONL**: Verified valid UTF-8 encoding (`I\u2019ll`, UTF-8 bytes `b'\xe2\x80\x99'`). Source data was **not** corrupted and was left untouched.
2. **Root Cause**: When an HTTP server serves `Content-Type: application/json` without a `charset` parameter, Windows PowerShell 5.1 `Invoke-RestMethod` decodes response bytes as ISO-8859-1 (`0xE2` -> `â`, `0x80 0x99` control bytes dropped -> `Iâll`), and unconfigured Windows console code pages can also misrender UTF-8 stdout.
3. **Fix & Verification**:
   - `pipeline_runner.py` writes all JSONL/JSON files directly with `encoding="utf-8"`.
   - `backend/main.py` middleware `_ensure_utf8_json_charset` ensures every JSON HTTP response carries `Content-Type: application/json; charset=utf-8`.
   - Live Uvicorn HTTP check + `test_23_utf8_content_type_and_curly_apostrophe_preserved` confirmed `Content-Type: application/json; charset=utf-8`, zero occurrences of `Iâll`, and exact `\u2019` preservation in UTF-8 response bytes and parsed JSON.

## 4. Known Security Boundaries

- **Single-Host Trust Assumption**: In this hackathon local deployment, `?viewer`/`?org` identity on `/api/summary` and stored question viewers are not bound to an HTTP OAuth/JWT session token. Before multi-user network deployment beyond `127.0.0.1`, add caller authentication binding HTTP principals to `org` and `viewer` IDs (and gate `/api/admin/summary` behind dedicated admin credentials rather than a loopback header).
- **Per-Viewer Question Aggregation**: `/api/summary` scopes strictly to questions belonging to `(org, viewer)` that pass `_is_question_authorized()` (`unique_authorized_tasks`, states, risks, approvals); questions submitted by other viewers in other rooms or organizations are completely excluded from counts.
