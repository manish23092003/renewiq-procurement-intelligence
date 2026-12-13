# Final Test & Verification Report

## 1. Execution Environment

- **OS**: Windows
- **Core Python**: `3.12.10` (`python`)
- **Backend Virtual Environment**: `.venv-api` (`fastapi 0.168.0`, `uvicorn 0.56.0`, `pydantic 2.14.4`, `httpx 0.29.0`)

## 2. Official Checker & Baseline Parity Verification

Executed `renewal_solver.py` (protected baseline) and `renewal_solver_hardened.py` directly, followed by `Renewal/check.py` and full byte-for-byte + parsed JSON equality checks:

| Dataset | Command | Questions Checked | Groups Correct | Score / Checker Result | Parity vs Original Solver |
|---|---|---:|---:|---|---|
| **Pilot (`1000`)** | `python Renewal/check.py renewal 1000 pilot_hardened.jsonl` | `121/121` (0 missing) | `605/605` | `20.00/20 PASS` | `exact_byte_equal=True`, `json_equal=True` |
| **Rollout (`10000`)** | `python Renewal/check.py renewal 10000 rollout_hardened.jsonl` | `1201/1201` (0 missing) | `6005/6005` | `20.00/20 PASS` | `exact_byte_equal=True`, `json_equal=True` |

Executed via `pipeline_runner.py`:
- `python pipeline_runner.py --dataset pilot --check` -> `dataset=pilot status=PASS answered=121/121 events=0 rejected=0 checker=PASS`
- `python pipeline_runner.py --dataset rollout --check` -> `dataset=rollout status=PASS answered=1201/1201 events=0 rejected=0 checker=PASS`

## 3. Core, Hardening & Pipeline Unit Tests (`tests/`)

Command: `python -m unittest discover -s tests -v` — **41 tests, 41 PASS (`OK`)**:

- `tests/test_renewal_hardened.py` (**18 tests**):
  - `test_vp_pause_without_valid_quotation`
  - `test_task_queried_before_creation_returns_all_nulls`
  - `test_simultaneous_grant_and_revoke_is_fail_closed`
  - `test_null_mail_fields_and_null_chat_text_do_not_crash`
  - `test_zero_and_negative_baseline_rejected`
  - `test_duplicate_money_lines_rejected`
  - `test_wrong_price_units_rejected`
  - `test_invalid_quotation_revisions_rejected`
  - `test_ambiguous_supplier_and_staff_identities`
  - `test_duplicate_reservation_event_is_idempotent`
  - `test_reservation_at_or_after_cutoff_does_not_count`
  - `test_accepted_and_proposed_handoffs`
  - `test_literal_lead_authorization_within_org`
  - `test_reminder_cancellation_and_none`
  - `test_agreement_punctuation_whitespace_and_malformed_text`
  - `test_iso_timestamp_normalization_and_mandatory_fields`
  - `test_incremental_apply_record_matches_full_reload`
  - `test_exact_half_away_bps_and_conflicting_duplicate_id`
- `tests/test_incremental_updates.py` (**10 tests**):
  - `test_1_new_mail_updates_received_and_delivered_indexes`
  - `test_2_new_signoff_updates_approval_and_action`
  - `test_3_new_accepted_handoff_updates_ownership_and_reminders`
  - `test_4_reservation_and_reminder_lifecycle`
  - `test_5_new_quotation_and_amendment_update_eligibility`
  - `test_6_new_policy_updates_policy_and_vp_chat`
  - `test_7_duplicate_events_do_not_produce_duplicate_actions`
  - `test_8_replacing_existing_records_clears_stale_caches_and_indexes`
  - `test_9_failed_updates_do_not_corrupt_engine_or_caches`
  - `test_10_replace_false_rejects_conflicting_id_atomically`
- `tests/test_pipeline_runner.py` (**9 tests**):
  - `test_pilot_execution_utf8_contract_checker_and_equivalence`
  - `test_rollout_execution_checker_and_equivalence`
  - `test_reproducibility_and_different_working_directory_execution`
  - `test_missing_dataset_and_missing_files_fail_cleanly`
  - `test_malformed_jsonl_and_output_write_failure`
  - `test_optional_event_processing_respects_question_timestamps`
  - `test_incremental_event_replay_on_official_pilot_passes_checker`
  - `test_failed_event_atomicity_ordering_and_envelope_validation`
  - `test_checker_failure_produces_nonzero_exit_code`
- `tests/test_hardening_sprint.py` (**4 tests**):
  - `test_withdrawn_signoff_maintains_formal_state_and_redacts_private_content`
  - `test_cross_org_and_cross_room_isolation_in_engine_and_explain`
  - `test_temporal_preservation_across_quotations_documents_ownership_and_staff`
  - `test_pipeline_input_dir_on_fresh_directory_without_checks_jsonl`

## 4. FastAPI Backend Test Suite (`backend/tests/test_api.py`)

Command: `.\.venv-api\Scripts\python.exe -m unittest discover -s backend/tests -v` — **20 test methods, 20 PASS (`OK`)**:

- `test_01_health_and_openapi_docs`
- `test_02_dataset_listing_actual_counts`
- `test_03_pilot_summary_matches_official_outputs` (verifies unscoped `/api/summary` `403`, viewer-scoped `xaa10b75e30fd` isolation, and `/api/admin/summary` header boundary parity)
- `test_04_rollout_summary_matches_official_outputs` (verifies viewer-scoped `xb1cbf3a989f9` summary and `/api/admin/summary` rollout parity)
- `test_05_question_pagination_and_filtering`
- `test_06_invalid_dataset_rejection`
- `test_07_missing_question_returns_404`
- `test_08_and_09_individual_answers_match_hardened_solver_and_five_groups`
- `test_10_evidence_references_resolve_correctly`
- `test_11_and_12_timeline_temporal_privacy_and_pune_progression` (all 6 Pune snapshots, zero future events)
- `test_13_unauthorized_privacy_across_endpoints` (`/questions`, `/questions/{id}`, `/summary`, `/admin/summary`, `/evidence`, `/timeline`, `/explain`, `/draft`)
- `test_14_15_16_17_incremental_events_lifecycle_on_isolated_registry` (includes historical table `"replace"` rejection & `"tasks"` without `emitted_at` rejection)
- `test_18_concurrent_query_and_update_safety`
- `test_19_and_20_official_files_unmodified_and_cors_allowlist`
- `test_21_explainability_effective_date_and_rejection_reasons` (`xe6e09bfb391c` Rider F, wrong sender `x28727182cf36`, and opening-case mails `x79b73aca416f`, `xf95fe0476911`, `x5b4e22c39057`, `x4c1a9cfbfebc`, `xae6c6cc6e6b2`, `x1a9f7e83fac9`)
- `test_22_safe_action_drafts_and_reminder_logic` (capacity-only `request_hold`, zero pricing tokens, `supplier_draft=None` for `pause_contact`, `review_price`, `closed`, `escalate`)
- `test_23_utf8_content_type_and_curly_apostrophe_preserved` (`application/json; charset=utf-8`, `\u2019` preserved, zero `Iâll`)
- `test_24_historical_preservation_backdated_and_temporal_updates` (reminder closure, late backdated `HOLD`, temporal staff deactivation)
- `test_25_historical_staff_identity_on_timeline_and_draft` (employee name/role promotion at `16:40` never leaks into `16:12` timeline/draft; `16:50` timeline uses `buyer` at `15:00`/`15:20` and `lead` at `16:45`)
- `test_26_summary_cross_room_and_cross_org_isolation` (unscoped `403`, cross-org `403`, per-room `over_limit`/`within_limit` isolation across `ORG1` `room_1`/`room_2`, `staff_no_access` zero disclosure, `ORG2` isolation, and `/api/admin/summary` header enforcement)

## 5. Live Uvicorn HTTP Verification

Started `uvicorn backend.main:app --host 127.0.0.1` on an isolated ephemeral loopback port and verified real HTTP responses via `httpx`:
- `GET /api/health` -> `200 OK`, `Content-Type: application/json; charset=utf-8`
- `GET /api/questions/x29e267e6f08b/explain?dataset=pilot` -> `200 OK`, `Content-Type: application/json; charset=utf-8`
- `GET /api/questions/x29e267e6f08b/draft?dataset=pilot` -> `200 OK`, `action="request_hold"`, `supplier_draft != None`
- `GET /api/questions/x29e267e6f08b/timeline?dataset=pilot` -> `200 OK`, `event_count=46`, max `timestamp="2026-12-14T16:07+05:30"`, UTF-8 `\u2019` preserved cleanly.
