# Performance Report — WorkElate Renewal

## 1. Benchmark Environment & Methodology

- **Harness**: `benchmark_hardened.py`
- **Environment**: Windows, Python 3.12.10
- **Isolation**: Each `(size, mode)` pair executes in a dedicated subprocess so Peak Working Set (`GetProcessMemoryInfo` via Win32 `psapi`) is measured for a single engine lifecycle without cross-run memory retention.
- **Metrics measured**:
  1. **Input loading**: Total time spent in `load_jsonl` across all 10 tables + `questions.jsonl`.
  2. **Index construction**: Engine initialization minus pure `load_jsonl` time (hashing, timestamp pre-parsing, validation, sorting).
  3. **Full output generation**: Answering all questions + `json.dumps` + writing to `os.devnull`.
  4. **Warm lookup p95 & mean**: 1 warm-up query followed by 5 full passes over all questions (`ceil(0.95 * sample_count) - 1`).
  5. **Peak memory**: Process peak RSS (`MiB`) captured immediately after the batch and warm query passes.
  6. **Single-record update cost**:
     - *Incremental*: `apply_record("mail", event)` + re-answering the opening question (mean over 50 trials for `hardened`; in-memory append + re-answer for `scan`).
     - *Cold reload*: Re-loading and re-indexing the full dataset + answering the opening question.

## 2. Measured Results

### Pilot Dataset (`Renewal/data/1000/renewal` — 121 questions)

| Mode | Input Load (s) | Index Build (s) | Output Gen (s) | Total Run (s) | Warm p95 (ms) | Warm Mean (ms) | Peak RSS (MiB) | Incremental Update + Query (ms) | Cold Reload + 1 Query (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `scan` | 0.018537 | 0.000706 | 0.055884 | 0.075137 | 0.8558 | 0.427767 | 21.262 | 0.602858 | 16.1093 |
| `original` | 0.020674 | 0.005327 | 0.035035 | 0.061046 | 0.4981 | 0.258835 | 21.273 | — | 22.2253 |
| `hardened` | 0.017158 | 0.023535 | 0.010363 | 0.051066 | 0.1626 | 0.077494 | 21.898 | 0.145430 | 33.8832 |

### Rollout Dataset (`Renewal/data/10000/renewal` — 1,201 questions)

| Mode | Input Load (s) | Index Build (s) | Output Gen (s) | Total Run (s) | Warm p95 (ms) | Warm Mean (ms) | Peak RSS (MiB) | Incremental Update + Query (ms) | Cold Reload + 1 Query (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `scan` | 0.132823 | 0.006851 | 4.647568 | 4.787255 | 5.1106 | 3.110260 | 47.328 | 3.549978 | 112.9252 |
| `original` | 0.114592 | 0.047079 | 0.288688 | 0.450375 | 0.4222 | 0.210840 | 47.805 | — | 155.6070 |
| `hardened` | 0.100707 | 0.179092 | 0.121365 | 0.401175 | 0.1616 | 0.082354 | 56.328 | 0.092090 | 263.3951 |

*(Note: `scan` on `10000` has $O(N \cdot Q)$ query complexity; `original` has no incremental update method and uses per-room linear scans with repeated `parse_time` calls.)*

## 3. Complexity & Trade-Off Analysis

- **Why `hardened` builds slower (`0.1791s` vs `0.0471s` on `10000`) and uses `+8.52 MiB` RSS (`56.33` vs `47.81 MiB`)**:
  - `HardenedRenewalEngine` pre-parses every timestamp once at load, validates mandatory fields and active document money lines/clauses upfront, tracks `_seen_rows` for idempotent duplicate handling/conflict checks and atomic replacement cleanup, and maintains fine-grained `TimeIndex` buckets (`access`, `policy`, `signoffs`, `chat`, `handoffs`, `reminders`, `amendments`, `quotations`, `received_mail_by_doc`, `delivered_mail_by_room`) with separate `keys` lists so dictionary payloads are never compared.
- **Why `hardened` queries and updates dramatically faster**:
  - **Warm p95 lookup on `10000`**: `0.1616 ms` — **2.6x faster than `original`** (`0.4222 ms`) and **31.6x faster than `scan`** (`5.1106 ms`).
  - **Total batch run on `10000`**: `0.4012s` vs `0.4504s` (`original`) and `4.7873s` (`scan`).
  - **After one record changes**: `apply_record()` + `answer()` takes **`0.0921 ms`** on `10000` (atomically validating and updating only the single affected index bucket without re-reading JSONL), versus **`263.40 ms`** for a cold single-question reload or **`3.55 ms`** (`scan` in-memory append + re-query).
  - Under large single-room workloads ($E_{\text{room}} \to N$), `bisect`-indexed lookups and bounded `[task_at, min(qtime, cutoff))` mail scans avoid `original`'s $O(M_{\text{room}} \cdot H_{\text{room}})$ quadratic handoff rescan.
