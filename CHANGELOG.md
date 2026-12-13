# Changelog — WorkElate Renewal Hardening

## Summary

All improvements were implemented in isolated new files while leaving the verified passing baseline (`renewal_solver.py`), original benchmark (`benchmark_renewal.py`), baseline outputs (`pilot.jsonl`, `rollout.jsonl`), and all files under `Renewal/` completely untouched.

## Added Files

- **`renewal_solver_hardened.py`**:
  - Added `RenewalValidationError` for explicit, structured diagnostics on invalid financial, structural, temporal, or identity data.
  - Decoupled VP `pause_contact` chat instruction evaluation from quotation availability in `approval_data`.
  - Added `qtime < task_at` guard in `answer()` to prevent pre-creation task metadata leakage.
  - Enforced fail-closed tie-breaking in `access` indexing (`revoke`/non-`grant` strictly outranks `grant` at equal timestamps).
  - Added `null`-safe coalescing for `mail.files`, `mail.to`, `mail.body`, `mail.sender`, `chat.text`, and optional timestamps without suppressing invalid financial data.
  - Added explicit validation for `original <= 0` / `current <= 0`, invalid units, recurring-vs-once unit mismatches, duplicate money line labels, non-numeric/bool quotation revisions, conflicting duplicate record IDs, mandatory fields, and Python 3.9+ ISO-8601 timestamps.
  - Hardened `parse_agreement_clauses` to accept harmless punctuation/whitespace/bracket variations while rejecting mid-sentence false positives, missing clauses, malformed addresses/cutoffs, and conflicting clauses.
  - Hardened `_resolve_active_staff_by_email` so inactive duplicate rows do not shadow active employees and multiple active employees with the same email fail loudly as ambiguous, while preserving `GUIDE.md`'s literal same-org `lead` rule.
  - Added `TimeIndex` (`bisect` prefix/range/removal ops keyed by `(dt, tie, row_id)` without comparing dict payloads), pre-parsed timestamp caching, parsed money-line/clause caching, atomic `_prepare_row`/`_remove_row_artifacts`/`_commit_row` pipeline with `apply_record(..., replace=True)` supporting safe replacement and caller dict isolation (`copy.deepcopy` on `apply_record`), and removed unused `self.tables` and `self.staff_by_id`.

- **`benchmark_hardened.py`**:
  - Added isolated-subprocess benchmark comparing `scan`, `original`, and `hardened` modes across both `1000` and `10000` datasets for input loading, index construction, full output generation, warm lookup p95/mean, Peak RSS, incremental one-record update cost, and cold single-question reload cost.

- **`tests/test_renewal_hardened.py` & `tests/test_incremental_updates.py`**:
  - Added 28 isolated `unittest` cases across two modules covering core hardening/validation and all incremental-update, cache-replacement, idempotency, and rollback scenarios using `tempfile.TemporaryDirectory()`.

- **`pilot_hardened.jsonl` & `rollout_hardened.jsonl`**:
  - Generated outputs from `renewal_solver_hardened.py` on `Renewal/data/1000/renewal` and `Renewal/data/10000/renewal`; verified `121/121` (`20.00/20`) and `1201/1201` (`20.00/20`) via `Renewal/check.py` and exact JSON equality against `pilot.jsonl` and `rollout.jsonl`.

- **`RELIABILITY_AUDIT.md`, `TEST_REPORT.md`, `PERFORMANCE_REPORT.md`, `CHANGELOG.md`**:
  - Documented audit findings, implemented fixes, regression & synthetic test verification, and measured benchmark comparisons.

## Unmodified Protected Files

- `renewal_solver.py`
- `benchmark_renewal.py`
- `pilot.jsonl`, `rollout.jsonl`
- `Renewal/` (all official guides, datasets, `starter.py`, and `check.py`)
