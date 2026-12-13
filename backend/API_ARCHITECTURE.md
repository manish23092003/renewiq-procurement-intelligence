# RenewIQ Backend API Architecture (Phase 3 — Hardened)

## 1. Overview & Design Principles

The `backend/` package exposes the verified deterministic `HardenedRenewalEngine` (`renewal_solver_hardened.py`) and `pipeline_runner.py` v1.0 event orchestration through a local, database-free FastAPI HTTP service.

- **Single source of truth**: Zero pricing, contract, approval, ownership, reservation, reminder, or explanation rules are duplicated inside API handlers or services. All decision and explanation logic runs through `HardenedRenewalEngine.answer()`, `HardenedRenewalEngine.explain()`, and `HardenedRenewalEngine.apply_record()`.
- **Database-free**: The supplied JSONL files under `Renewal/data/` remain the authoritative source on disk and are never modified.
- **No external dependencies/side effects**: Zero LLM/Gemini calls, zero outbound HTTP/email/booking calls, and zero direct reading of `checks.jsonl`.

## 2. Package Layout

```text
backend/
├── __init__.py
├── main.py                      # FastAPI app factory, CORS, UTF-8 charset middleware, structured errors, routes
├── requirements.txt             # FastAPI, Uvicorn, Pydantic, HTTPX constraints for Python 3.12
├── README.md                    # Setup & Windows PowerShell run instructions
├── API_ARCHITECTURE.md          # This document
├── API_TEST_REPORT.md           # Observed API, security, temporal privacy, concurrency & parity tests
├── app/
│   ├── config.py                # Project root resolution, dataset allowlist, CORS allowlist
│   ├── schemas.py               # Pydantic v2 contracts preserving the 5-group format + explain/draft schemas
│   ├── registry.py              # Thread-safe lazy EngineRegistry with RLock synchronization
│   └── services/
│       ├── engine_service.py    # Health, datasets, privacy-filtered questions, detail, event ingestion
│       ├── summary_service.py   # Authorized procurement KPIs computed from engine outputs
│       ├── evidence_service.py  # Authorized evidence, shared-rule explainability & <= qtime timeline
│       └── draft_service.py     # Deterministic non-binding action preview & capacity-only supplier draft
└── tests/
    └── test_api.py              # API, temporal privacy, access control, explain/draft, UTF-8 & concurrency tests
```

## 3. Engine Lifecycle & Data-Loading Strategy

1. **Lazy initialization (`EngineRegistry.get_dataset`)**:
   - On startup, no dataset is loaded into memory (`loaded_datasets == []`).
   - `GET /api/datasets` counts rows from disk cheaply and caches counts in `_catalog_counts` without loading full engines.
   - When an endpoint first requests `pilot` or `rollout`, `EngineRegistry` acquires `self._registry_lock`, reads all 10 `TABLES` + `questions.jsonl` once, validates questions via `pipeline_runner.validate_question_batch`, initializes `HardenedRenewalEngine` via `pipeline_runner._init_engine_from_preloaded`, and caches the resulting `ManagedDataset`.
   - Subsequent requests reuse the cached in-memory `HardenedRenewalEngine` without re-reading JSONL files.

## 4. Locking & Thread-Safety

- **Registry lock (`EngineRegistry._registry_lock`, `threading.RLock`)**: Serializes lazy initialization and catalog inspection across concurrent requests.
- **Per-dataset lock (`ManagedDataset.lock`, `threading.RLock`)**: Acquired by every read, summary, evidence, explain, draft, timeline, and event-ingestion call operating on a dataset.
- **Cache coherence**: `ManagedDataset` tracks a monotonic `version` counter. `summary_service` caches viewer-scoped `(("viewer", org, viewer))` and admin-scoped `(("admin_demo_overview", None, None))` aggregates keyed by `summary_cache_version == managed.version`, and `engine_service` caches evaluated question metadata rows in `question_eval_cache` keyed by `question_eval_cache_version == managed.version` for dataset-wide filtering, sorting, and admin viewer pagination. Successful `POST /api/events` calls increment `managed.version`, clearing stale summaries and evaluation caches automatically.

## 5. Endpoint Contracts

| Method & Path | Purpose | Key Contract Rules |
|---|---|---|
| `GET /api/health` | Readiness & loaded datasets | Returns `status="ok"`, `ready=true`, `loaded_datasets`, `available_datasets`. |
| `GET /api/datasets` | Allowlisted dataset catalog | Lists `pilot` and `rollout` with actual table & question counts. |
| `GET /api/viewer/context?dataset=...&org=...&viewer=...` | Single active ordinary viewer context | Returns strictly the active caller identity (`org`, `viewer`, `name`, `role`, `authorized_questions`, `total_questions`), rejecting mismatched `org` or unknown `(org, viewer)` (`403 ACCESS_DENIED`); never discloses sibling/cross-org users. |
| `GET /api/admin/viewers?dataset=...&limit=&offset=&org=&search=` | Paginated local-operator viewer directory | Requires loopback host + `X-RenewIQ-Admin-Scope: local-demo-operator` (`403 ACCESS_DENIED` otherwise); paginates (`1 <= limit <= 200`) across all dataset viewers (including beyond question 250 in `rollout`) with optional `org` isolation and name/role/viewer search. |
| `GET /api/summary?dataset=...&org=...&viewer=...` | Viewer-scoped procurement KPIs | Requires explicit `(org, viewer)` belonging to `org` (`403 ACCESS_DENIED` if omitted/invalid); aggregates strictly `(q["org"] == org and q["viewer"] == viewer and _is_question_authorized(managed, q))` so hidden rooms/orgs never leak (`scope="viewer"`). |
| `GET /api/admin/summary?dataset=...` | Local demo operator overview | Strictly separated from `/api/summary`; requires loopback host + exact `X-RenewIQ-Admin-Scope: local-demo-operator` header (`403 ACCESS_DENIED` otherwise); returns `scope="admin_demo_overview"`. |
| `GET /api/questions?dataset=&limit=&offset=&task=&org=&viewer=&action=&state=&risk=&authorized=&search=&sort_by=&sort_dir=` | Dataset-wide filtered, sorted & paginated questions | Evaluates filters (`org`, `viewer`, `task`, `action`, `state`, `risk`, `authorized`, `search`) and stable sort (`default`, `at`, `id`, `task`, `action`, `state`, `risk`, `authorized`; `asc`/`desc`) across the full dataset before slicing `[offset : offset + limit]`. Redacts `task`, `text`, and `decision_summary` (`null`) on unauthorized rows and excludes unauthorized secret fields from search/sort keys. |
| `GET /api/questions/{question_id}?dataset=...` | Single question decision | Returns question metadata (redacting `task`/`text` when unauthorized) + exact `OfficialDecision` (`q`, `agreement`, `price`, `approval`, `followup`, `next`). |
| `GET /api/questions/{question_id}/evidence?dataset=...` | Referenced evidence + claims | Fail-closed (`403`) if unauthorized; resolves only records cited by the 5 groups within `(org, room)` with `_is_visible_at <= qtime`, distinguishes `recorded_at` vs `effective_at`, redacts withdrawn private fields, and includes shared-rule `claims`. |
| `GET /api/questions/{question_id}/explain?dataset=...` | Structured decision trace | Fail-closed (`403`) if unauthorized; delegates to `engine.explain(q)` for claim-by-claim qualifying records, rules applied, and candidate `reason_code` rejections. |
| `GET /api/questions/{question_id}/draft?dataset=...` | Action preview & safe draft | Fail-closed (`403`) if unauthorized; sets `requires_human_review=true`, `side_effects_executed=false`; emits capacity-only `HOLD <lot> / ...` `supplier_draft` solely on `request_hold` (`None` for all other actions). |
| `GET /api/questions/{question_id}/timeline?dataset=...` | Strictly historical timeline | Fail-closed (`403`) if unauthorized; returns only chronological `(org, room, task)` records with `engine._is_visible_at(...) <= qtime`. Future events are completely omitted (`event_count == len(items)`). |
| `POST /api/events?dataset=...` | Incremental event ingestion | Validates v1.0 envelope via `pipeline_runner.parse_event_envelope`, preserves historical snapshots (`available_at=env.emitted_at`), applies atomically via `engine.apply_record()`, re-evaluates affected questions at original timestamps. |
| `GET /docs`, `/redoc`, `/openapi.json` | API documentation | Interactive Swagger UI, ReDoc, and OpenAPI schema. |

## 6. Evidence, Explainability, Temporal Timeline & Drafts

- **Temporal Privacy (`_is_visible_at` + `TimeIndex`)**: Events inserted via `POST /api/events` carry `available_at=env.emitted_at`, so `visible_at = max(record.at, available_at)`. Future events (`visible_at > qtime`) never enter `answer()`, `/explain`, `/evidence`, `/draft`, or `/timeline`.
- **Withdrawn Sanitization (`_sanitize_trace_record`)**: Formal `"withdrawn"` sign-off decisions remain active in approval evaluation (`approval.cleared = False` when a quote approval is withdrawn), while non-formal private text (`note`, `comment`, `text`) is stripped (`private_content_redacted=True`) across traces, evidence, and timelines.
- **Effective Date Reporting**: Documents distinguish `recorded_at` (`at`) from `effective_at` (`effective`) with `is_effective_at_question = (effective_dt <= qtime)` so future-effective agreements/amendments (such as Rider F `xe6e09bfb391c`) are visible transparently in timelines/rejections without altering active financials.
- **Safe Action Previews (`draft_service.get_action_draft`)**: Uses `engine.answer(q)` directly; never embeds annual spend, price deltas, bps, `max_bps`, or `year_one_limit` in `supplier_draft` or sends external mail/bookings.

## 7. Event Handling & Historical Preservation

`POST /api/events` accepts `EventEnvelopeRequest` matching `pipeline_runner.py` v1.0 (`schema_version="1.0"`, optional `event_id`, optional monotonic `sequence`, optional non-decreasing `emitted_at`, `table`, `operation` in `{"insert", "replace"}`, `record`).
- `"insert"` uses `replace=False` (idempotent on exact duplicates; rejects conflicting payloads sharing an existing ID).
- `"replace"` is restricted strictly to versioned entity tables (`tasks` and `staff`) AND requires an explicit `emitted_at` timestamp so previous entity states (`_task_versions`, `_staff_versions`) remain intact for historical queries.
- `"replace"` on all 8 historical event tables (`documents`, `handoffs`, `reminders`, `mail`, `chat`, `signoffs`, `access`, `policy`) is rejected (`422 EVENT_REJECTED`); state changes must arrive as append-only `"insert"` events with new unique IDs.
- All updates live solely in memory; failed validations leave engine state, `prev_seq`, `prev_emitted`, and `version` unchanged.

## 8. Security Boundaries & UTF-8 Response Guarantees

- **Dataset allowlist**: `dataset` must be `"pilot"` or `"rollout"` (`ALLOWED_DATASETS` resolved from `PROJECT_ROOT`). Arbitrary paths are rejected (`400 INVALID_DATASET`).
- **Binding & CORS**: Defaults to `127.0.0.1:8000` with CORS restricted to localhost dev origins (`CORS_ALLOW_ORIGINS`).
- **Access control**: `/evidence`, `/explain`, `/draft`, and `/timeline` fail closed with `403 ACCESS_DENIED` whenever the viewer lacks an active grant in `(org, room)` at `qtime`, `task` is outside `q.org`, or `qtime < task_at`. `/questions` and `/questions/{id}` never reveal unauthorized `task`, `text`, `room`, or decision details.
- **UTF-8 Middleware**: `_ensure_utf8_json_charset` ensures all JSON responses carry `Content-Type: application/json; charset=utf-8` so Windows clients decode Unicode characters such as `\u2019` (`I’ll`) cleanly without ISO-8859-1 mojibake (`Iâll`).
- **Structured errors**: `400 INVALID_DATASET`, `403 ACCESS_DENIED`, `404 QUESTION_NOT_FOUND`, `422 EVENT_REJECTED` / `VALIDATION_ERROR` / `REQUEST_VALIDATION_ERROR`, and `500 INTERNAL_ERROR` — zero Python stack traces or filesystem paths in error bodies.

## 9. Known Limitations

- **In-memory event state**: Events ingested via `POST /api/events` remain in memory for the running server process; restarting Uvicorn resets datasets to the original JSONL files on disk.
- **Historical staff display resolution**: `_staff_label(..., at=...)` queries `HardenedRenewalEngine._staff_at(staff_id, at)` (backed by `_staff_versions`) so timeline descriptions use exact employee names and roles active at each `event_dt` (and drafts at `qtime`), preventing future staff updates from leaking into earlier snapshots.
- **Single-host local auth model**: Designed for local single-host hackathon demonstration bound to `127.0.0.1`; multi-user network deployment requires adding caller authentication binding principals to `org`/`viewer`.
- **Room-scoped inspection in timeline/explain**: While core `answer()` lookups use `TimeIndex` + `bisect`, `/timeline` and `/explain` scan room records in `_seen_rows` within the active room to assemble full chronology and rejection reasons (~1–5 ms locally).
