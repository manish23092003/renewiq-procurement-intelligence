# Explainability & Safe Action Draft Report

## 1. Shared-Rule Decision Trace Architecture

All decision explanations come directly from `HardenedRenewalEngine.explain(question)` inside `renewal_solver_hardened.py`, exposed via:
- `GET /api/questions/{question_id}/explain?dataset=...` (`backend/app/services/evidence_service.py`)
- Enriched `claims` & `summary_explanation` on `GET /api/questions/{question_id}/evidence?dataset=...`

There is no secondary rule engine: `explain()` computes `decision = self.answer(question)` first, checks fail-closed viewer authorization (`_task_at`, `qtime >= task_at`, `is_authorised`), and emits five structured `ClaimTrace` objects (`agreement`, `price`, `approval`, `followup`, `next`) listing:
1. `claim` — What contractual or operational claim is evaluated.
2. `rules_applied` — Exact deterministic validation rules evaluated by the solver.
3. `supporting_records` — Qualifying source records with `recorded_at`, `effective_at`, `is_effective_at_question`, `why_qualified`, formal `decision`, and `private_content_redacted`.
4. `rejected_candidates` — Non-qualifying visible candidates (`<= qtime`, same `(org, room)`) annotated with deterministic `reason_code` and human-readable `reason`.
5. `conclusion` — How the selected records yield the exact output fields of that group.

## 2. Opening-Case Verification (`x29e267e6f08b` — Pune 16:12 Snapshot)

Observed live from `HardenedRenewalEngine.explain()` and `GET /api/questions/x29e267e6f08b/explain?dataset=pilot`:

| Output Group | Record ID | Candidate Classification | Exact `reason_code` / Qualification |
|---|---|---|---|
| `agreement` | `xe0bab9171b00` | Supporting (`agreement`) | Signed base agreement (Lot `PN-N12`, desk `pune.nights@copperleaf.example`, cutoff `2026-12-14T17:00+05:30`, `original = 4,600,000`). |
| `agreement` | `xf193cf1f065f` | Supporting (`amendment`) | Latest signed effective amendment in series (`is_effective_at_question=True`). |
| `agreement` | `x751fa1968344` | Rejected | `SUPERSEDED_BY_NEWER_AMENDMENT` |
| `agreement` | `x2b8877701fcd` | Rejected | `STATUS_NOT_SIGNED` |
| `agreement` | `xe6e09bfb391c` | Rejected (`Rider F`) | `NOT_YET_EFFECTIVE` (recorded `2026-12-13T17:20+05:30`, effective `2027-01-01T01:20+05:30`, `is_effective_at_question=False`). |
| `price` | `xd45d4a1e193d` / `x644f190f879f` | Supporting (`quotation` / `supplier_email`) | Revision 2 on `PN-N12` attached to received mail from contract-authorized supplier. |
| `price` | `xb4dc5f8e15fa` | Rejected | `SUPERSEDED_BY_HIGHER_REVISION` |
| `price` | `xd227f43e2ef8` | Rejected | `WRONG_QUOTATION_LOT` |
| `price` | `xcea795a80f20` | Rejected | `QUOTATION_NOT_ISSUED` |
| `price` | `xafe475799c66`, `x1620943281ba` | Rejected | `NO_QUALIFYING_SUPPLIER_EMAIL` |
| `price` | `x38164a821c19`, `x28727182cf36`, `xcc43d48e2c30` | Rejected | `WRONG_SUPPLIER_SENDER` (e.g., `x28727182cf36` is not the contract's `supplier_sender`). |
| `followup` | `x1a9f7e83fac9` | Rejected | `MAIL_NOT_DELIVERED_DRAFT` (unsent draft; never reserves capacity). |
| `followup` | `xae6c6cc6e6b2` | Rejected | `MAIL_NOT_DELIVERED_BOUNCED` (bounced delivery). |
| `followup` | `x79b73aca416f` | Rejected | `MISSING_HOLD_PREFIX` (body starts with `STATUS` rather than `HOLD PN-N12 / `). |
| `followup` | `xf95fe0476911` | Rejected | `WRONG_LOT_IN_HOLD` (references `PN-N12-B` instead of `PN-N12`). |
| `followup` | `x5b4e22c39057` | Rejected | `WRONG_BOOKING_DESK` (incorrect recipient address). |
| `followup` | `x4c1a9cfbfebc` | Rejected | `UNAUTHORIZED_RESERVATION_SENDER` (sender was neither then-owner nor procurement lead). |
| `followup` | `x052b1c580f99` | Rejected | `HANDOFF_NOT_ACCEPTED` (proposed handoff does not transfer ownership). |

## 3. Withdrawn Material Protection

Inspection of official datasets found **3 withdrawn sign-offs in Pilot (`1000`)** (`xf542b9e9666d`, `xc7baf522fd87`, `x469e1912d0b7`) and **33 withdrawn sign-offs in Rollout (`10000`)**, with 0 withdrawn documents.
- `HardenedRenewalEngine` retains the latest formal sign-off decision (`"withdrawn"`) in `approval` calculations so an earlier Finance/VP approval followed by `"withdrawn"` accurately clears `approval.cleared = False`.
- `HardenedRenewalEngine._sanitize_trace_record()` strips non-formal content (`note`, `comment`, `text`, etc.) whenever `signoffs.decision == "withdrawn"` or `documents.status == "withdrawn"`, returning only minimal formal identifiers (`id`, `quote`/`kind`, `by`, `decision`/`status`, `at`, `effective`, and `private_content_redacted=True`). Both `GET /explain`, `GET /evidence`, and `GET /timeline` enforce this sanitization.

## 4. Safe Deterministic Action Draft Service (`GET /api/questions/{id}/draft`)

Implemented in `backend/app/services/draft_service.py::get_action_draft()`, strictly driven by `engine.answer(q)` (`next.action` & `next.reminder`), with `requires_human_review = True` and `side_effects_executed = False`:

| `next.action` | `supplier_draft` Behavior | Internal Preview Behavior | Guarantees |
|---|---|---|---|
| `request_hold` | Generates capacity-only email draft to `agreement.desk` with subject `Capacity hold request - Schedule <lot>` and body starting with `HOLD <lot> / ...`. `contains_pricing_or_internal_limits = False`. | Summarizes cut-off & current state; keeps `internal_reminder` equal to `next.reminder` / `next.ring`. | Zero pricing figures, annual costs, bps, `max_bps`, or `year_one_limit` in `supplier_draft`. |
| `pause_contact` | `None` (no supplier draft generated). | Internal note referencing `approval.instruction` to coordinate with owner before resuming. | Prevents supplier outreach while paused. |
| `review_price` | `None` (no supplier draft generated). | Internal review note displaying cleared figures (`annual`, `increase`, `bps`, `year_one`, `over_limit`). | Never auto-accepts pricing without human review. |
| `closed` | `None` (no supplier draft generated). | Confirms qualifying `followup.receipt` and `next.reminder` state (`cancel` or `none`). | Prevents duplicate hold emails after reservation confirmation. |
| `escalate` | `None` (no supplier draft generated). | Internal escalation note citing passed cut-off and current unconfirmed state. | Never claims vehicles are reserved/confirmed. |

## 5. Remaining Limitations

- Rejection diagnostic enumeration in `explain()` scans room mails and signoffs in `_seen_rows` (since `TimeIndex` stores qualifying/room buckets cleanly, non-matching rejections aren't needed during `answer()` itself).
- Non-contractual text inside non-withdrawn chat snippets (`get_question_timeline`) is truncated to 100 characters for readability and strictly bounded to `(org, room, task)` where `visible_at <= qtime`.
