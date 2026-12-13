# Test Report — WorkElate Renewal Hardened Solver

## 1. Official Regression Validation

Verified on Windows with **Python 3.12.10** against `Renewal/check.py` (which uses SHA-256 group verification against `checks.jsonl`).

### Baseline (`renewal_solver.py`, untouched)

| Dataset | Command | Questions | Groups | Score | Status |
|---|---|---:|---:|---:|---|
| Pilot (`1000`) | `python Renewal/check.py renewal 1000 pilot.jsonl` | 121 / 121 | 605 / 605 | 20.00 / 20 | **PASS** |
| Rollout (`10000`) | `python Renewal/check.py renewal 10000 rollout.jsonl` | 1201 / 1201 | 6005 / 6005 | 20.00 / 20 | **PASS** |

### Hardened (`renewal_solver_hardened.py`)

| Dataset | Command | Questions | Groups | Score | Status |
|---|---|---:|---:|---:|---|
| Pilot (`1000`) | `python Renewal/check.py renewal 1000 pilot_hardened.jsonl` | 121 / 121 | 605 / 605 | 20.00 / 20 | **PASS** |
| Rollout (`10000`) | `python Renewal/check.py renewal 10000 rollout_hardened.jsonl` | 1201 / 1201 | 6005 / 6005 | 20.00 / 20 | **PASS** |

### Output Equivalence Comparison

- Parsed JSONL comparison across all 121 pilot questions (`pilot.jsonl` vs `pilot_hardened.jsonl`): **`exact_json_equal=True`**.
- Parsed JSONL comparison across all 1,201 rollout questions (`rollout.jsonl` vs `rollout_hardened.jsonl`): **`exact_json_equal=True`**.

## 2. Isolated Synthetic Test Suites (`tests/`)

Command executed:

```powershell
python -m unittest discover -s tests -v
```

Observed result: **`Ran 28 tests in 2.118s — OK`**. All test fixtures are generated dynamically in `tempfile.TemporaryDirectory()` and never touch `Renewal/data/`.

### Core Validation & Hardening (`tests/test_renewal_hardened.py` — 18 tests)

| # | Test Method | Coverage Verified | Result |
|---:|---|---|---|
| 1 | `test_vp_pause_without_valid_quotation` | VP pause evaluated when `price` is `None` (`pause_contact`), then cleared by later VP message | PASS |
| 2 | `test_task_queried_before_creation_returns_all_nulls` | Question timestamped before `task.at` returns all `null` groups without leaking future task metadata | PASS |
| 3 | `test_simultaneous_grant_and_revoke_is_fail_closed` | Simultaneous `grant` and `revoke` fail closed regardless of lexicographical `id` ordering | PASS |
| 4 | `test_null_mail_fields_and_null_chat_text_do_not_crash` | Explicit JSON `null` on `mail.files`, `mail.to`, `mail.body`, `mail.sender`, `chat.text` handled safely | PASS |
| 5 | `test_zero_and_negative_baseline_rejected` | `Fleet = 0` or `Service credit` reducing `current <= 0` raises `RenewalValidationError` | PASS |
| 6 | `test_duplicate_money_lines_rejected` | Duplicate normalized money line label in one document raises `RenewalValidationError` | PASS |
| 7 | `test_wrong_price_units_rejected` | Unknown unit (`week`), `"once"` on `Fleet`, and `"month"` on `Mobilisation` raise `RenewalValidationError` | PASS |
| 8 | `test_invalid_quotation_revisions_rejected` | `"v2"`, `None`, `True` (bool), `2.5`, and `""` on active issued quotation raise `RenewalValidationError` | PASS |
| 9 | `test_ambiguous_supplier_and_staff_identities` | Spoofed domain rejected; inactive duplicate staff ignored; duplicate active staff emails and multi-supplier contract raise `RenewalValidationError` | PASS |
| 10 | `test_duplicate_reservation_event_is_idempotent` | Exact duplicate `HOLD` delivery and delayed retry preserve original `receipt` and `closed` output | PASS |
| 11 | `test_reservation_at_or_after_cutoff_does_not_count` | `HOLD` sent exactly at `cutoff` is excluded (`state="expired"`, `action="escalate"`) | PASS |
| 12 | `test_accepted_and_proposed_handoffs` | `proposed` handoffs ignored; `accepted` handoffs update owner and gate subsequent reservation senders | PASS |
| 13 | `test_literal_lead_authorization_within_org` | Active org `role == "lead"` sending valid `HOLD` accepted per `GUIDE.md` | PASS |
| 14 | `test_reminder_cancellation_and_none` | Open reminder yields `"cancel"` once receipt exists; closed reminder yields `"none"` | PASS |
| 15 | `test_agreement_punctuation_whitespace_and_malformed_text` | Harmless punctuation/brackets/whitespace parsed; missing, ambiguous, or malformed clauses raise `RenewalValidationError` | PASS |
| 16 | `test_iso_timestamp_normalization_and_mandatory_fields` | `z`/`+0530`/fractional seconds normalized; naive timestamps and missing mandatory fields (`tasks.due`) raise `RenewalValidationError` | PASS |
| 17 | `test_incremental_apply_record_matches_full_reload` | `HardenedRenewalEngine.apply_record()` + `answer()` matches fresh full reload output | PASS |
| 18 | `test_exact_half_away_bps_and_conflicting_duplicate_id` | Half-away-from-zero rounding (`±0.5`) verified; conflicting records with duplicate `id` raise `RenewalValidationError` | PASS |

### Incremental Updates & Atomic Cache Consistency (`tests/test_incremental_updates.py` — 10 tests)

| # | Test Method | Coverage Verified | Result |
|---:|---|---|---|
| 19 | `test_1_new_mail_updates_received_and_delivered_indexes` | Incremental `received` and `delivered` mail events update `_received_mail_by_doc` and `_delivered_mail_by_room` and match fresh rebuild | PASS |
| 20 | `test_2_new_signoff_updates_approval_and_action` | Incremental Finance and VP signoffs update `approval` and `next.action` (`review_price`) and match fresh rebuild | PASS |
| 21 | `test_3_new_accepted_handoff_updates_ownership_and_reminders` | `proposed` handoff leaves owner unchanged; `accepted` handoff updates owner, reminder action (`replace`), and outbound sender auth | PASS |
| 22 | `test_4_reservation_and_reminder_lifecycle` | End-to-end `request_hold` -> `HOLD` delivery -> `closed` + reminder `cancel` -> closed reminder -> `none` matches fresh rebuild | PASS |
| 23 | `test_5_new_quotation_and_amendment_update_eligibility` | New quotation (inserted before mail) and new signed amendment update `price` and `agreement.current`/`riders` and match fresh rebuild | PASS |
| 24 | `test_6_new_policy_updates_policy_and_vp_chat` | New room `policy` updates `approval.policy`, limits, and VP-scoped `chat` pause evaluation and matches fresh rebuild | PASS |
| 25 | `test_7_duplicate_events_do_not_produce_duplicate_actions` | Exact duplicate `apply_record()` replays and delayed retries remain idempotent without duplicate index entries | PASS |
| 26 | `test_8_replacing_existing_records_clears_stale_caches_and_indexes` | Replacing records across all 10 tables clears old indexes/caches and matches fresh engine rebuild | PASS |
| 27 | `test_9_failed_updates_do_not_corrupt_engine_or_caches` | Invalid `apply_record()` calls leave all indexes, caches, `_seen_rows`, and subsequent answers intact; caller dict mutation isolated | PASS |
| 28 | `test_10_replace_false_rejects_conflicting_id_atomically` | `apply_record(..., replace=False)` rejects conflicting IDs without altering engine state | PASS |
