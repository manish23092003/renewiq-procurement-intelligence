# Temporal Privacy Report — Point-in-Time Isolation & History Preservation

## 1. Objective & Governing Rule

Per `Renewal/GUIDE.md`:

> *Never let another organisation's data, future events or withdrawn material enter the answer, visible trace or model input.*

During pre-frontend auditing, `GET /api/questions/x29e267e6f08b/timeline?dataset=pilot` (question time `2026-12-14T16:12+05:30`) returned **53 events**, including **7 future records** tagged with `occurred_after_question=True` (`16:20` handoff `x130512d1091d`, `16:26` quotation r3 `x35ec18e5b3f6`, `16:31` supplier mail `x0ad7447ef945`, `16:37` Finance signoff `xdbe476a463e2`, `16:42` VP signoff `xeec63472343e`, `16:47` HOLD receipt `x1621e74b446a`, and `18:20` policy `xaea2bfbc0ab2`). Simultaneously, unguarded in-place record replacement or late backdated event ingestion risked rewriting earlier point-in-time question answers.

## 2. Temporal Privacy Fixes Implemented

### A. Strict Timeline Filtering (`backend/app/services/evidence_service.py`)
- `get_question_timeline()` now gates every emitted record through `managed.engine._is_visible_at(table, rec_id, row, qtime)` and drops all records with `visible_at > qtime`.
- Removed `occurred_after_question` and `timing` fields completely from `TimelineItem` (`backend/app/schemas.py`). Future events are absent rather than hidden/labeled on the client.
- `event_count` strictly equals `len(items)` containing only events visible at `<= qtime`.

### B. `visible_at = max(record.at, available_at)` Visibility Model (`renewal_solver_hardened.py`)
- Added `self._record_available_at[(table, row_id)] = available_at` and extended `TimeIndex` entries to `(visible_at, business_at, tie, row_id, row)` with `has_out_of_order_at`.
- Fast path: when all events in a `TimeIndex` bucket arrive chronologically (`has_out_of_order_at == False`), queries continue using $O(\log k)$ `bisect.bisect_right`.
- Late backdated path: when an event arrives with `emitted_at > record.at` (`available_at > business_at`), `has_out_of_order_at` activates so earlier question snapshots (`qtime < available_at`) never observe the late event, while later snapshots (`qtime >= available_at`) order visible records by their true business timestamp `(business_at, tie, row_id)`.
- Base agreement selection (`agreement_data`) and direct record lookups (`_is_visible_at`) check `_record_available_at` as well as `record.at` and `document.effective`.

### C. Append-Only History & Versioned Entities (`pipeline_runner.py`, `renewal_solver_hardened.py`)
- Restricted `REPLACEABLE_TABLES` to `frozenset(("tasks", "staff"))`.
- Any `"replace"` operation targeting historical event tables (`documents`, `handoffs`, `reminders`, `mail`, `chat`, `signoffs`, `access`, `policy`) is rejected with `PipelineError` / HTTP `422 EVENT_REJECTED`. Corrections/new states must be submitted as new `"insert"` records (e.g., new quotation revision, new amendment copy, new reminder status row, new revocation row).
- Any `"replace"` on `"tasks"` or `"staff"` without an explicit `emitted_at` timestamp is rejected so un-timestamped mutations cannot rewrite past snapshots.
- `HardenedRenewalEngine` retains append-only version histories:
  - `self._task_versions[task_id]` queried via `_task_at(task_id, at)` (preserving creation time `task_at`, room, due date, and base owner).
  - `self._staff_versions[staff_id]` queried via `_resolve_active_staff_by_email(org, raw_email, at=sent_at)` (preserving whether an employee was active when an email was sent even if deactivated later).

## 3. Verified Pune Snapshot Progression (`Renewal/data/1000/renewal`)

Inspected directly via FastAPI `TestClient` and `HardenedRenewalEngine`:

| Snapshot ID | Timestamp (`q.at`) | Visible Timeline Events (`event_count`) | Max Visible Event Timestamp | Key Newly Unlocked Evidence | Action (`next.action`) |
|---|---|---:|---|---|---|
| `x29e267e6f08b` | `2026-12-14T16:12+05:30` | **46** | `2026-12-14T16:07+05:30` | Base agreement, Riders A–F (`xe6e09bfb391c` marked future-effective), r2 quote `xd45d4a1e193d`, r2 signoffs | `request_hold` |
| `x954aca84c401` | `2026-12-14T16:24+05:30` | **47** | `2026-12-14T16:20+05:30` | `+` 16:20 accepted handoff `x130512d1091d` (owner -> `xac8a486478f2`) | `request_hold` |
| `x95059ed16e61` | `2026-12-14T16:36+05:30` | **49** | `2026-12-14T16:31+05:30` | `+` 16:26 quote r3 `x35ec18e5b3f6`, 16:31 supplier mail `x0ad7447ef945` | `request_hold` |
| `x6f6af0e1c895` | `2026-12-14T16:43+05:30` | **51** | `2026-12-14T16:42+05:30` | `+` 16:37 Finance `xdbe476a463e2` & 16:42 VP `xeec63472343e` (`cleared=True`) | `review_price` |
| `x708fb3f590a1` | `2026-12-14T16:48+05:30` | **52** | `2026-12-14T16:47+05:30` | `+` 16:47 delivered HOLD receipt `x1621e74b446a` | `closed` |
| `xf9f40e08dd4f` | `2026-12-14T17:01+05:30` | **52** | `2026-12-14T16:47+05:30` | Unchanged from 16:48 (`18:20` policy `xaea2bfbc0ab2` remains excluded) | `closed` |

## 4. Effective Date vs Record Availability Distinction

Documents carry two independent timestamps:
- `recorded_at` (`doc["at"]`): when the signed agreement, rider, or quotation entered the room record.
- `effective_at` (`doc["effective"]`, defaulting to `recorded_at` when absent): when the document takes contractual effect.

Verified concrete case in Pilot (`1000`):
- **Rider F (`xe6e09bfb391c`)**: `recorded_at = 2026-12-13T17:20+05:30`, `effective_at = 2027-01-01T01:20+05:30` (`Standby vehicles | INR 80,000 | month`).
- At all December 14, 2026 snapshots:
  - Because `recorded_at <= qtime`, `/timeline` and `/explain` display Rider F truthfully with `is_effective_at_question = False` (`[not effective until 2027-01-01T01:20+05:30]`).
  - Because `effective_at > qtime`, `agreement_data()` excludes Rider F from `agreement.riders` and `agreement.current`, and `explain()` classifies it under `rejected_candidates` with `reason_code = "NOT_YET_EFFECTIVE"`.

## 5. Historical Replay & Backdated Event Tests Verified

Verified in `backend/tests/test_api.py::test_24_historical_preservation_backdated_and_temporal_updates` and `tests/test_hardening_sprint.py::test_temporal_preservation_across_quotations_documents_ownership_and_staff`:
- Inserting a `16:48` reminder closure leaves the `16:12` question (`q_412`) returning the earlier `open` reminder `rem_open` (`reminder="keep"`), while `16:48` (`q_448`) sees `rem_closed_448`.
- Ingesting a late-arriving backdated `HOLD` email (`record.at = 16:05`, `emitted_at = 16:50`) leaves both `16:12` and `16:48` answers unchanged (`receipt=None`) while `16:55` sees `mail_backdated`.
- Deactivating sender staff (`staff`, `operation="replace"`, `emitted_at = 16:52`, `active=False`) preserves the validity of their earlier `16:05` email for subsequent `16:55` evaluations while rejecting future emails sent after `16:52`.
