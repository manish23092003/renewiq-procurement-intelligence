# Final Engine Audit — Pre-Frontend Hardening Sprint

## 1. Executive Summary

This report documents the engineering audit and pre-frontend hardening completed across `renewal_solver_hardened.py`, `pipeline_runner.py`, and the FastAPI `backend/` layer while leaving the protected passing baseline (`renewal_solver.py`), official datasets (`Renewal/data/*`), and official checker (`Renewal/check.py`) completely untouched.

Across both official evaluation datasets, `HardenedRenewalEngine` produces **byte-identical** five-group JSONL outputs to `renewal_solver.py` and passes `Renewal/check.py` with full scores (`121/121` Pilot, `1201/1201` Rollout).

## 2. Architecture & Component Responsibilities

1. **Decision Engine (`renewal_solver_hardened.py` — `HardenedRenewalEngine`)**:
   - Single source of truth for validation, `TimeIndex`-indexed temporal queries, financial integer/bps calculations, contract/amendment parsing, quotation eligibility, sign-off and VP pause policy logic, ownership handoffs, reservation receipt verification, reminder lifecycle, and structured `explain()` generation.
   - Added temporal visibility boundaries (`_record_available_at`, `TimeIndex.entries` keyed by `(visible_at, business_at, tie, row_id, row)`), versioned `tasks` and `staff` histories (`_task_versions`, `_staff_versions`), `_is_visible_at()`, `_sanitize_trace_record()`, and shared-rule `explain(question)`.
2. **Batch & Incremental Orchestrator (`pipeline_runner.py`)**:
   - Validates input JSONL schemas, drives `HardenedRenewalEngine`, enforces append-only v1.0 event envelopes on historical tables (`REPLACEABLE_TABLES = frozenset(("tasks", "staff"))`), passes `available_at=env.emitted_at` into `apply_record()`, supports arbitrary folders via `--input-dir` / `--data-dir` without requiring `checks.jsonl`, and integrates subprocess `Renewal/check.py` execution.
3. **API & Deterministic Draft Layer (`backend/`)**:
   - Lazily caches initialized engines in `EngineRegistry` with `threading.RLock` registry and dataset locks.
   - Enforces fail-closed room/organization authorization (`_authorize_question`, `_is_question_authorized`), strict temporal timeline isolation (`<= qtime`), withdrawn private-content redaction, explicit UTF-8 JSON `Content-Type` headers, shared-rule explainability (`GET /api/questions/{id}/explain`), and deterministic human-review-only action previews (`GET /api/questions/{id}/draft`).

## 3. Hardening Changes Implemented

| Area | Hardening Fix | Impact & Guarantee |
|---|---|---|
| **Temporal Privacy on Timelines** | Removed future events completely from `GET /api/questions/{id}/timeline` (filtering strictly via `_is_visible_at(..., qtime)`) and dropped `occurred_after_question` / timing tags. | Opening question `x29e267e6f08b` (16:12) now returns 46 visible events ending at `16:07+05:30`; later snapshots progressively unlock new events. |
| **Historical State Preservation** | Enforced append-only `insert` on all 8 event-sourced tables (`documents`, `handoffs`, `reminders`, `mail`, `chat`, `signoffs`, `access`, `policy`); required explicit `emitted_at` for `"replace"` on `tasks`/`staff`; stored `(visible_at, business_at)` in `TimeIndex` where `visible_at = max(at_dt, available_at)`. | Later events (reminder closures, r2/r3 quotes, amendments, accepted handoffs, staff deactivation) and late-arriving backdated events never rewrite earlier question snapshots. |
| **API Authorization & Privacy** | Redacted `task` and `text` to `null` for unauthorized questions across `/api/questions` and `/api/questions/{id}`; filtered `?task=` against `_is_question_authorized`; removed `unique_tasks_total` from `/api/summary`; fail-closed `403 ACCESS_DENIED` on `/evidence`, `/timeline`, `/explain`, and `/draft`. | Unauthorized viewers and cross-org callers receive zero task IDs, titles, descriptions, private emails, chats, sign-offs, or room statistics. |
| **Shared-Rule Explainability** | Added `HardenedRenewalEngine.explain()` and `GET /api/questions/{id}/explain` (plus `claims` on `/evidence`) reusing shared solver logic with explicit rejection reason codes. | All tempting candidate rejections (`MISSING_HOLD_PREFIX`, `WRONG_LOT_IN_HOLD`, `WRONG_BOOKING_DESK`, `UNAUTHORIZED_RESERVATION_SENDER`, `MAIL_NOT_DELIVERED_BOUNCED`, `WRONG_SUPPLIER_SENDER`, `NOT_YET_EFFECTIVE`) trace back to exact rules. |
| **Effective vs Recorded Dates** | Surfaced `recorded_at`, `effective_at`, and `is_effective_at_question` on `/evidence`, `/explain`, and `/timeline`. | Rider F (`xe6e09bfb391c`, recorded `2026-12-13T17:20+05:30`, effective `2027-01-01T01:20+05:30`) appears transparently as `NOT_YET_EFFECTIVE` without altering 2026-12-14 baselines. |
| **Withdrawn Content Handling** | Formal `"withdrawn"` state preserved in `approval` calculations while `_sanitize_trace_record()` strips private `note`/`comment` fields (`private_content_redacted=True`). | Satisfies `Renewal/GUIDE.md` ("Never let ... withdrawn material enter the answer, visible trace or model input") without breaking formal withdrawal semantics. |
| **Deterministic Safe Drafts** | Added `backend/app/services/draft_service.py` and `GET /api/questions/{id}/draft` strictly keyed off `engine.answer(q)` with `requires_human_review=True`, `side_effects_executed=False`. | Generates capacity-only `HOLD <lot> / ...` supplier preview only for `request_hold` (excluding all pricing, bps, and internal limits); returns `supplier_draft=None` for `pause_contact`, `review_price`, `closed`, and `escalate`. |
| **Arbitrary Directory Reproducibility** | Added `--input-dir` CLI alias to `pipeline_runner.py` alongside arbitrary folder execution without `checks.jsonl`. | Verified on freshly generated datasets with novel IDs and zero hardcoded question expectations. |
| **HTTP UTF-8 Charset** | Added FastAPI middleware setting `Content-Type: application/json; charset=utf-8` on JSON responses. | Prevents PowerShell 5.1 `Invoke-RestMethod` ISO-8859-1 fallback (`Iâll`), preserving valid UTF-8 `I’ll` (`\u2019`). |

## 4. Before/After Performance Comparison (`benchmark_hardened.py`)

Comparison between the pre-sprint baseline recorded in `PERFORMANCE_REPORT.md` and post-hardening measurements executed via `python benchmark_hardened.py` on Windows (Python 3.12.10):

### Pilot (`Renewal/data/1000/renewal` — 121 questions)

| Metric | Pre-Hardening (`hardened`) | Post-Hardening (`hardened`) | Protected `original` (Latest Run) |
|---|---:|---:|---:|
| Input Load (s) | 0.017158 | 0.009470 | 0.010004 |
| Index Build (s) | 0.023535 | 0.014003 | 0.002848 |
| Output Gen (s) | 0.010363 | 0.008775 | 0.017623 |
| Total Run (s) | 0.051066 | 0.032254 | 0.030483 |
| Warm p95 Lookup (ms) | 0.1626 | 0.0639 | 0.2462 |
| Warm Mean Lookup (ms) | 0.077494 | 0.044044 | 0.128644 |
| Peak RSS (MiB) | 21.898 | 22.277 | 21.008 |
| Incremental Update + Query (ms) | 0.145430 | 0.108238 | — |

### Rollout (`Renewal/data/10000/renewal` — 1,201 questions)

| Metric | Pre-Hardening (`hardened`) | Post-Hardening (`hardened`) | Protected `original` (Latest Run) |
|---|---:|---:|---:|
| Input Load (s) | 0.100707 | 0.084841 | 0.084558 |
| Index Build (s) | 0.179092 | 0.172278 | 0.040425 |
| Output Gen (s) | 0.121365 | 0.103247 | 0.233189 |
| Total Run (s) | 0.401175 | 0.360375 | 0.358183 |
| Warm p95 Lookup (ms) | 0.1616 | 0.1361 | 0.3511 |
| Warm Mean Lookup (ms) | 0.082354 | 0.074929 | 0.172218 |
| Peak RSS (MiB) | 56.328 | 58.352 | 47.707 |
| Incremental Update + Query (ms) | 0.092090 | 0.093470 | — |

## 5. Remaining Limitations & Honest Caveats

1. **In-Memory Event Persistence**: `POST /api/events` updates the cached `ManagedDataset` in memory without writing to disk; restarting Uvicorn resets datasets to the base JSONL files.
2. **Historical Staff Display Labels Resolved**: `_staff_label()` in `evidence_service.py` now delegates to `HardenedRenewalEngine._staff_at(staff_id, at)` so both timeline descriptions (at `event_dt`) and action drafts (at `qtime`) render exact historical employee names and roles without future leakage (`summary_service._seen_rows['staff']` checks only org membership, while question-level authorization uses `_task_at` and `is_authorised`).
3. **Timeline / Evidence Scans Bounded to Room**: While core engine lookups (`answer()`) run in `O(log k)` via `TimeIndex` + `bisect`, `/timeline` scans room-scoped dictionaries (`_seen_rows`) and `explain()` inspects room emails/sign-offs to enumerate explicit rejection diagnostics. On `10000` this remains fast locally (sub-few-ms), though multi-million-row rooms would benefit from dedicated per-room secondary rejection indexes.
4. **Full-Question Re-evaluation During Bulk Event Ingestion**: Re-evaluating `find_relevant_questions()` on very high event throughput adds `O(Q_org_room)` checks per event; manageable for pilot/rollout workloads.
5. **Single-Host Local Authentication**: API endpoints enforce dataset-level viewer/org/room rules (`viewer` bound to each stored question) and localhost CORS allowlists; there is no bearer token/OIDC session middleware yet because the service runs locally on `127.0.0.1` for the hackathon phase.
6. **`documents` and `access` Replacement Disabled**: To protect immutable snapshot reconstruction, `"replace"` via `pipeline_runner.py` / `POST /api/events` is strictly blocked on `documents` and `access` (new revisions or grants/revocations must be submitted as `"insert"` events with new unique IDs).
