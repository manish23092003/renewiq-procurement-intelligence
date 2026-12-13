# RenewIQ Phase 2 — Pipeline Architecture

## 1. Overview & Single Source of Truth

`pipeline_runner.py` is the offline, stdlib-only automation orchestrator for **WorkElate Procurement Intelligence Automation (Phase 2)**. It wraps `HardenedRenewalEngine` (`renewal_solver_hardened.py`) without duplicating any pricing, contract, approval, ownership, reservation, or reminder business logic.

- **Protected baseline**: `renewal_solver.py`, `Renewal/data/`, and `Renewal/check.py` remain completely untouched.
- **Zero external side effects**: Never reads `checks.jsonl` directly, never makes Gemini/LLM/network calls, never sends emails or modifies original challenge datasets.
- **Working-directory independence**: Resolves default dataset, checker, and output paths relative to `Path(__file__).resolve().parent` (`PROJECT_ROOT`), allowing execution from any directory.

---

## 2. Data Flow & 12-Stage Processing Lifecycle

```mermaid
flowchart TD
    S1["1. Parse CLI Config & Paths"] --> S2["2. Input Discovery (10 TABLES + questions.jsonl)"]
    S2 --> S3["3. UTF-8 JSONL Ingestion (single disk pass)"]
    S3 --> S4["4. Question Schema Validation"]
    S4 --> S5["5. Initialize HardenedRenewalEngine"]
    S5 --> S6{"6. Events file supplied?"}
    S6 -- "Yes" --> S6B["Evaluate baseline answers"]
    S6B --> S7["7. Stream & Validate Event Envelopes -> apply_record()"]
    S7 --> S7R["Re-evaluate affected questions at original question timestamps"]
    S7R --> S8["8. Final Decision Generation (5-group contract)"]
    S6 -- "No" --> S8
    S8 --> S9["9. Direct UTF-8 JSONL Serialization (LF, no BOM)"]
    S9 --> S10{"10. --check enabled?"}
    S10 -- "Yes" --> S10R["Run Renewal/check.py via subprocess"]
    S10R --> S11["11. Collect Stage Timings & Peak RSS"]
    S10 -- "No" --> S11
    S11 --> S12["12. Write Separate JSON Execution Report"]
```

### Stage Breakdown

1. **Configuration and dataset selection**: Resolves `--dataset pilot|rollout` (against `PROJECT_ROOT/Renewal/data/<size>/renewal`) or `--data-dir`, output path, report path, optional event stream path, checker flags, and logging level.
2. **Input discovery**: Verifies the dataset directory and presence of all 10 required `TABLES` plus `questions.jsonl`.
3. **JSONL ingestion**: Reads each JSONL file once via `renewal_solver_hardened.load_jsonl()`, measuring `ingestion_time_seconds` and capturing `input_record_counts`.
4. **Schema and record validation**: Validates `questions.jsonl` (`id` uniqueness, mandatory `org`/`viewer`/`task`, aware ISO `at` timestamp).
5. **Hardened engine initialization**: Feeds the preloaded tables into `HardenedRenewalEngine` (avoiding a second disk read) to validate domain records and construct `TimeIndex` / document caches (`indexing_time_seconds`).
6. **Baseline question processing**: When `--events` is supplied, computes pre-event baseline answers for delta tracking in re-evaluations.
7. **Optional incremental event ingestion**: Streams event envelopes, validates schema/version/ordering/operation constraints, applies updates atomically through `HardenedRenewalEngine.apply_record()`, and re-evaluates affected questions at their original `question["at"]` timestamps.
8. **Decision generation**: Computes authoritative final decisions across all questions in original order via `engine.answer(q)` and verifies the strict six-key output shape.
9. **Output serialization**: Writes UTF-8 (no BOM, LF line endings) submission JSONL directly via Python file I/O (immune to PowerShell `>` UTF-16 encoding issues).
10. **Official checker integration**: Invokes `Renewal/check.py` via `subprocess.run([sys.executable, ...])` when `--check` is enabled; propagates failure with a non-zero exit code.
11. **Performance measurement**: Measures per-stage wall times (`time.perf_counter()`) and process peak RSS (`GetProcessMemoryInfo` on Windows, `resource.getrusage` on POSIX).
12. **Execution report generation**: Always attempts to write the separate JSON execution report (`--report`), including on failures.

---

## 3. Versioned Event Envelope

Each non-empty line in `--events` is a UTF-8 JSON object conforming to `schema_version = "1.0"`:

```json
{
  "schema_version": "1.0",
  "event_id": "ev-001",
  "sequence": 1,
  "emitted_at": "2026-12-14T16:47+05:30",
  "table": "mail",
  "operation": "insert",
  "record": {
    "id": "mail_hold_01",
    "org": "TW",
    "room": "room0d8cfacf8903",
    "at": "2026-12-14T16:47+05:30",
    "sender": "nisha.paul.09ec3b00@tamarind.example",
    "to": "pune.nights@copperleaf.example",
    "body": "HOLD PN-N12 / Confirm",
    "files": [],
    "delivery": "delivered"
  }
}
```

### Envelope Fields

| Field | Required | Rules |
|---|---|---|
| `schema_version` | Optional (defaults `"1.0"`) | Must equal `"1.0"`. |
| `event_id` | Optional (defaults `"line-<N>"`) | Non-empty string if present. |
| `sequence` | Optional | Non-bool integer; if supplied, must strictly increase (`seq > prev_seq`). |
| `emitted_at` | Optional | Aware ISO-8601 string; if supplied, must be non-decreasing (`emitted_at >= prev_emitted_at`). |
| `table` | Required | Must be one of `renewal_solver_hardened.TABLES`. |
| `operation` | Required | `"insert"` or `"replace"`. |
| `record` | Required | JSON object passed to `HardenedRenewalEngine.apply_record()`. |

---

## 4. Update Semantics & Snapshot Preservation

- **`"insert"` (`replace=False`)**:
  - Inserts new records only.
  - Exact duplicate replays (`existing == record`) are accepted idempotently without duplicating actions or index entries (`events_duplicate_replayed += 1`, warning recorded).
  - Conflicting payloads sharing an existing `id` fail with `RenewalValidationError` so actual business events never silently overwrite historical records.
- **`"replace"` (`replace=True`)**:
  - Permitted **only** on mutable entity/state tables: `documents`, `tasks`, `staff`, `handoffs`, `reminders`.
  - Rejected on append-only communication, signature, access, and policy logs (`mail`, `chat`, `signoffs`, `access`, `policy`), which must receive new timestamped `"insert"` records instead.
  - Target `record["id"]` must already exist in the engine (rejects replace-before-insert ordering errors).
  - **Retroactive snapshot warning**: Because replacing an existing record updates that record's content/status/timestamps in place, prior questions whose `qtime >= record.at` will reflect the corrected record upon re-evaluation. Every `"replace"` emits an explicit audit warning in the execution report.
- **Temporal fidelity**: All question evaluations and post-event re-evaluations pass the question's original `question["at"]` timestamp to `engine.answer(q)`. Inserting a `16:47` event updates `16:48`/`17:01` snapshots without leaking into a `16:12` question.
- **Disk immutability**: Events mutate only in-memory `HardenedRenewalEngine` indexes; original challenge JSONL files are never modified.

---

## 5. Error Handling & Atomicity

| Failure Condition | Stage | Behaviour |
|---|---|---|
| Missing dataset directory / missing `.jsonl` file | Stage 2 | `PipelineError`, status `FAIL`, report written, exit code `1` (no output file written). |
| Malformed JSONL in dataset or question batch | Stage 3–4 | `RenewalValidationError`, status `FAIL`, report written, exit code `2`. |
| Duplicate question ID or missing question field | Stage 4 | `RenewalValidationError`, status `FAIL`, report written, exit code `2`. |
| Conflicting duplicate IDs or invalid data in dataset | Stage 5 | `RenewalValidationError`, status `FAIL`, report written, exit code `2`. |
| Invalid event envelope / ordering / disallowed `replace` / bad record | Stage 7 | Engine state remains **atomically untouched**; event logged in `report.failed_events` and `records_rejected += 1`. Aborts immediately (exit nonzero) unless `--continue-on-event-error` is passed (which skips the bad event, continues valid ones, and still exits nonzero with `status="FAIL"`). |
| Output file write failure (`OSError`) | Stage 9 | `PipelineError`, status `FAIL`, report written if possible, exit code `1`. |
| Official checker failure (`returncode != 0`) | Stage 10 | `checker_result.passed = false`, status `FAIL`, exit code `1`. |

---

## 6. CLI Commands (Windows PowerShell)

Run from anywhere (paths resolve relative to `pipeline_runner.py`):

```powershell
# Pilot dataset + official checker
python pipeline_runner.py --dataset pilot --check

# Rollout dataset + official checker
python pipeline_runner.py --dataset rollout --check

# Custom paths, incremental event stream, per-event snapshots, and verbose logs
python pipeline_runner.py --dataset pilot --events events.jsonl --output out.jsonl --report rep.json --event-snapshots snaps.jsonl --verbose
```

---

## 7. Output Contracts

1. **Submission JSONL (`--output`)**: One UTF-8 JSON line per question containing strictly:
   `q`, `agreement`, `price`, `approval`, `followup`, `next`.
   Operational logs, timings, and warnings never appear in submission JSONL.
2. **Execution Report JSON (`--report`)**: Contains `dataset`, `dataset_path`, `output_path`, `report_path`, `status`, `input_record_counts`, `number_of_questions`, `records_validated`, `records_rejected`, `events_processed`, `events_inserted`, `events_replaced`, `events_duplicate_replayed`, `events_failed`, `failed_events`, `event_reevaluations`, `questions_answered`, `missing_answers`, `unauthorized_or_empty_answers`, stage timings (`processing_time_seconds`, `ingestion_time_seconds`, `indexing_time_seconds`, `event_processing_time_seconds`, `question_processing_time_seconds`, `output_generation_time_seconds`), `memory_peak_rss_mib`, `checker_result`, `errors`, and `warnings`.

---

## 8. Observed Performance Metrics (Windows, Python 3.12.10)

Measured directly via `python pipeline_runner.py --dataset <pilot|rollout> --check`:

| Dataset | Questions | Ingestion (s) | Indexing (s) | Question Eval (s) | Output Write (s) | Total Pipeline + Checker (s) | Peak RSS (MiB) | Checker |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `pilot` | 121 | 0.0175 | 0.0125 | 0.0084 | 0.0030 | 0.1392 | 24.996 | `121/121` PASS |
| `rollout` | 1,201 | 0.0819 | 0.1443 | 0.0832 | 0.0131 | 0.4712 | 61.180 | `1201/1201` PASS |

*(Note: `processing_time_seconds` includes Stage 10 subprocess execution of `Renewal/check.py`.)*

---

## 9. Known Limitations

- **No record deletion operation**: Event envelopes support `"insert"` and `"replace"` only (state transitions such as revocation, cancellation, or closing reminders are modeled via new inserts or permitted replacements).
- **Single-process execution**: `HardenedRenewalEngine` has no internal thread locks; concurrent event ingestion/querying requires external synchronization.
- **No persistence back to challenge datasets**: Applied `--events` exist in memory for the pipeline run and are reflected in `--output`, `--event-snapshots`, and `--report`, leaving input JSONL files immutable.
- **Incremental `apply_record` skips cross-table foreign-key existence checks**: Out-of-order ingestion (e.g., email before quotation) is intentionally allowed and resolved at query time.
