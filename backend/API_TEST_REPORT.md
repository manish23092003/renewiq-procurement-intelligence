# RenewIQ Backend API Test Report (Phase 3 — Hardened)

## 1. Environment

- **OS**: Windows
- **Python**: `3.12.10` (`.venv-api`)
- **Installed dependencies**: `fastapi 0.168.0`, `uvicorn 0.56.0`, `pydantic 2.14.4`, `httpx 0.29.0`

## 2. Backend API Test Suite (`backend/tests/test_api.py`)

Command executed:

```powershell
.\.venv-api\Scripts\python.exe -m unittest discover -s backend/tests -v
```

Latest verified result: **22 tests passed (`OK`)** (see [FINAL_FRONTEND_QA.md](../FINAL_FRONTEND_QA.md) and [FINAL_TEST_REPORT.md](../FINAL_TEST_REPORT.md)):

| Test Method | Verified Scope | Result |
|---|---|---|
| `test_01_health_and_openapi_docs` | `GET /api/health` readiness, lazy load state, `/docs`, `/redoc`, `/openapi.json` | PASS |
| `test_02_dataset_listing_actual_counts` | `GET /api/datasets` real table & question counts (`pilot`: 121/1000 staff; `rollout`: 1201/10000 staff) | PASS |
| `test_03_pilot_summary_matches_official_outputs` | Unscoped `/api/summary` `403`, viewer-scoped `xaa10b75e30fd` summary, and `/api/admin/summary` header boundary parity | PASS |
| `test_04_rollout_summary_matches_official_outputs` | Viewer-scoped `xb1cbf3a989f9` summary and `/api/admin/summary` rollout totals | PASS |
| `test_05_question_pagination_and_filtering` | `limit`, `offset`, authorized `?task=x79d7179279ab` filter (`total=6`, revoked question hidden), invalid `422` params | PASS |
| `test_06_invalid_dataset_rejection` | `unknown`, `../Renewal`, `1000`, `custom` rejected with `400 INVALID_DATASET` | PASS |
| `test_07_missing_question_returns_404` | Missing question on detail, `/evidence`, and `/timeline` returns `404 QUESTION_NOT_FOUND` | PASS |
| `test_08_and_09_individual_answers_match_hardened_solver_and_five_groups` | Exact parity with `pilot.jsonl` & `rollout.jsonl` across authorized/unauthorized questions and 5-group contract | PASS |
| `test_10_evidence_references_resolve_correctly` | Resolves agreement, riders, quote, supplier mail, policy, signoffs, VP instruction, handoff, receipt, and reminder | PASS |
| `test_11_and_12_timeline_temporal_privacy_and_pune_progression` | Zero future events in `/timeline`, progressive unlock across all 6 Pune snapshots (`16:12` -> `17:01`), 16:12 answer & evidence isolated | PASS |
| `test_13_unauthorized_privacy_across_endpoints` | Redacts `task`, `text`, `decision_summary` on `/questions` & `/questions/{id}`; enforces `403 ACCESS_DENIED` on `/evidence`, `/timeline`, `/explain`, `/draft`; hides `unique_tasks_total` | PASS |
| `test_14_15_16_17_incremental_events_lifecycle_on_isolated_registry` | Valid `POST /api/events`, duplicate replay (`duplicate_replay=true`), rejects `"replace"` on `mail`/`documents` & un-timestamped `tasks` replace (`422`), post-event parity | PASS |
| `test_18_concurrent_query_and_update_safety` | 8-worker `ThreadPoolExecutor` mixing concurrent `GET` queries and `POST /api/events` updates with zero errors | PASS |
| `test_19_and_20_official_files_unmodified_and_cors_allowlist` | SHA-256 verification of official `1000` & `10000` JSONL files before/after API usage + localhost CORS allowlist check | PASS |
| `test_21_explainability_effective_date_and_rejection_reasons` | `/explain` reason codes on Rider F (`NOT_YET_EFFECTIVE`), wrong supplier (`WRONG_SUPPLIER_SENDER`), and opening-case mails (`MISSING_HOLD_PREFIX`, `WRONG_LOT_IN_HOLD`, `WRONG_BOOKING_DESK`, `UNAUTHORIZED_RESERVATION_SENDER`, `MAIL_NOT_DELIVERED_BOUNCED`, `MAIL_NOT_DELIVERED_DRAFT`) | PASS |
| `test_22_safe_action_drafts_and_reminder_logic` | `/draft` capacity-only `request_hold` (zero secret/price tokens), `supplier_draft=None` for `pause_contact`/`review_price`/`closed`/`escalate`, reminder alignment | PASS |
| `test_23_utf8_content_type_and_curly_apostrophe_preserved` | `Content-Type: application/json; charset=utf-8`, `\u2019` (`I’ll`) preserved, zero `Iâll` corruption | PASS |
| `test_24_historical_preservation_backdated_and_temporal_updates` | Reminder closure, late-arriving backdated `HOLD` (`at=16:05`, `emitted_at=16:50`), and temporal `staff` deactivation preserve earlier snapshots | PASS |
| `test_25_historical_staff_identity_on_timeline_and_draft` | Employee update (`buyer` -> `lead`) at `16:40` preserves old identity on `16:12` timeline/draft and uses event-time identity on `16:50` timeline & `lead` on `16:50` draft | PASS |
| `test_26_summary_cross_room_and_cross_org_isolation` | Cross-room (`room_1` vs `room_2`), cross-org (`ORG1` vs `ORG2`), zero-access viewer, unscoped `403`, and `/api/admin/summary` header isolation | PASS |
| `test_27_admin_viewer_discovery_pagination_and_security` | Single-viewer `/api/viewer/context`, `403` guard on `/api/admin/viewers`, paginated discovery of `rollout` viewers existing strictly past row 250, and org/search isolation | PASS |
| `test_28_dataset_wide_question_filtering_sorting_and_privacy` | Dataset-wide `/api/questions` filters (`action`, `risk`, `state`, `authorized`, `org`, `viewer`, `search`) and stable sorting matching `rollout` `HardenedRenewalEngine` outputs, with zero search leakage on unauthorized rows | PASS |

## 3. Core, Hardening & Pipeline Suites + Official Checkers

- **Core/Hardened/Pipeline Suite (`python -m unittest discover -s tests -v`)**: **41 tests passed (`OK`)**
- **Pilot Pipeline (`python pipeline_runner.py --dataset pilot --check`)**: `dataset=pilot status=PASS answered=121/121 events=0 rejected=0 checker=PASS`
- **Rollout Pipeline (`python pipeline_runner.py --dataset rollout --check`)**: `dataset=rollout status=PASS answered=1201/1201 events=0 rejected=0 checker=PASS`
- **Direct Solver Parity & Official Checkers**: Both `pilot_hardened.jsonl` (`121/121`, `605/605`, `20.00/20 PASS`) and `rollout_hardened.jsonl` (`1201/1201`, `6005/6005`, `20.00/20 PASS`) match `renewal_solver.py` byte-for-byte.

## 4. Live Uvicorn HTTP Verification

Started `uvicorn backend.main:app --host 127.0.0.1` inside `.venv-api` on an ephemeral loopback port and verified real HTTP responses via `httpx`:
- `GET /api/health` -> `200 OK` (`Content-Type: application/json; charset=utf-8`)
- `GET /api/questions/x29e267e6f08b/explain?dataset=pilot` -> `200 OK` (`Content-Type: application/json; charset=utf-8`)
- `GET /api/questions/x29e267e6f08b/draft?dataset=pilot` -> `200 OK` (`action="request_hold"`, `supplier_draft` present)
- `GET /api/questions/x29e267e6f08b/timeline?dataset=pilot` -> `200 OK` (`event_count=46`, `max_timestamp="2026-12-14T16:07+05:30"`, UTF-8 `\u2019` preserved)
