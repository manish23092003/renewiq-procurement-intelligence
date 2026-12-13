# Reliability & Security Audit — WorkElate Renewal

## 1. Scope & Baseline Protection

- **Protected baseline**: `renewal_solver.py` (untouched; passes Pilot `121/121` and Rollout `1201/1201` on `Renewal/check.py`).
- **Hardened implementation**: `renewal_solver_hardened.py` (`HardenedRenewalEngine`), preserving the exact JSON Lines schema and semantics from `Renewal/GUIDE.md` while eliminating silent crashes, temporal leaks, fail-open ties, and silent financial fallbacks.
- **Offline & zero-side-effect invariant**: Stdlib only, zero external API/LLM calls, zero network/email/booking side effects, and no usage of `checks.jsonl` fingerprints.

## 2. Findings & Implemented Fixes

### Phase 1 — Priority Correctness & Fail-Closed Guarantees

1. **VP pause instruction decoupled from quote availability**
   - *Baseline risk (`renewal_solver.py:262-266`)*: `approval_data()` returned `"instruction": None, "paused": False` immediately whenever `not quote or not price`, overriding an active VP pause chat instruction and causing `next_data()` to emit `"request_hold"` instead of `"pause_contact"`.
   - *Fix (`renewal_solver_hardened.py:428-446`)*: Evaluates the latest chat from `policy["vp"]` linked to `task["id"]` before the `if not quote or not price:` short-circuit.

2. **Prevention of pre-creation task leakage**
   - *Baseline risk (`renewal_solver.py:394-413`)*: `answer()` did not verify `parse_time(task["at"]) <= qtime`, allowing questions timestamped before `task.at` (when room `access` and the base `agreement` already existed) to reveal future task metadata (`due`, `owner`, `next.reminder`).
   - *Fix (`renewal_solver_hardened.py:553-563`)*: Enforces `qtime >= task_at`, returning `null` for all five groups when queried before task creation.

3. **Simultaneous access `grant` and `revoke` tie-breaking**
   - *Baseline risk (`renewal_solver.py:139`)*: Ties at identical `at` timestamps were broken by lexicographical record `id`, allowing a `grant` with a higher random ID to override a same-instant `revoke`.
   - *Fix (`renewal_solver_hardened.py:276-282`)*: Uses deterministic tie-breaking `(at_dt, 0 if state == "grant" else 1, row_id)` in `TimeIndex`, making `revoke` (or any non-`"grant"` state) strictly outrank `grant` at an identical instant (fail-closed, aligning with `GUIDE.md`: *"revocations ... are exclusive"*).

4. **JSON `null` safety without hiding invalid financials**
   - *Baseline risk (`renewal_solver.py:214, 281, 313, 315`)*: `dict.get("field", "")` returns `None` when JSON explicitly contains `null`, causing `AttributeError` / `TypeError` on `mail.files`, `mail.to`, `mail.body`, and `chat.text`.
   - *Fix (`renewal_solver_hardened.py:303-318, 434, 480-484`)*: Coalesces nullable communication fields (`mail.files`, `mail.to`, `mail.body`, `mail.sender`, `chat.text`) and validates optional timestamps (`effective`, `access_ends`, closed `reminders.due`) while still rejecting missing/invalid financial terms.

### Phase 2 — Financial & Structural Data Validation

All validation failures raise `RenewalValidationError(ValueError)` with table/document/field context (and exit code `2` with diagnostic message on stderr in `main()`):

- **Zero or negative baseline (`round_ratio_half_away`, `agreement_data`)**: Requires `Fleet` to exist on the signed base agreement with `original > 0`, and requires `current > 0` after signed effective amendments.
- **Invalid price units & semantic mismatches (`parse_money_lines`, `amount_for`)**: Rejects units outside `("month", "year", "once")`, rejects `"once"` on recurring keys (`fleet`, `dispatch`, `standby vehicles`, `service credit`), and rejects recurring units on `"mobilisation"`.
- **Duplicate money line labels (`parse_money_lines`)**: Rejects duplicate normalized line labels within a single document rather than silently overwriting earlier values.
- **Non-numeric quotation revisions (`_require_int` in `price_data`)**: Rejects `None`, `bool`, floats, and non-integer strings on matching active issued quotations.
- **Missing mandatory fields & conflicting duplicate IDs (`_ingest_row`, `_check_duplicate_id`)**: Validates mandatory keys on every table; allows exact-row idempotent replays while rejecting conflicting rows sharing an `id`.
- **Invalid ISO timestamps & Python 3.9+ portability (`parse_time`)**: Rejects naive or malformed timestamps and normalizes `z`/`Z`, `±HHMM`, and fractional seconds consistently for Python 3.9+.
- **Exact arithmetic preserved**: Retains integer cross-multiplication for policy limit checks and `round_ratio_half_away` for exact basis points.

### Phase 3 — Agreement Text Parsing

- *Baseline risk (`renewal_solver.py:153-161`)*: Required rigid trailing periods (`Schedule PN-N12.`, `count.`) and did not strip punctuation on `sender_match` or guard against ambiguous/multiple conflicting clauses.
- *Fix (`renewal_solver_hardened.py:59-72, 206-238`)*:
  - `LOT_CLAUSE_RE`: Anchored at line/sentence start (`(?:^|(?<=[.!?\n\r]))[ \t]*Schedule\b...`) so harmless punctuation/whitespace (`Schedule: (PN-N12),`) parses cleanly while mid-sentence prose (e.g., `"the schedule code"`, `"No schedule header."`) never matches as a lot code.
  - `SUPPLIER_CLAUSE_RE` & `DESK_CUTOFF_CLAUSE_RE`: Tolerate angle brackets/quotes/parentheses and whitespace while validating email syntax (`EMAIL_RE`), strict ISO offset cutoffs (`parse_time`), and rejecting missing or conflicting duplicate clauses.

### Phase 4 — Identity & Authorization Semantics

- **Duplicate/inactive/ambiguous staff emails (`_resolve_active_staff_by_email`)**: `self.staff_by_email[org][email]` stores a list of staff rows rather than overwriting. Inactive staff rows are excluded so an old inactive entry cannot shadow an active employee; if multiple distinct active employee IDs in the same `org` share the same email, `RenewalValidationError` is raised instead of picking arbitrarily.
- **Supplier identity precision**: Inbound offers match `agreement["supplier_sender"]` case-insensitively on the complete validated email address (rejecting lookalike domains such as `copperleaf-freight.example`).
- **Lead authorization interpretation**: Preserves the literal `GUIDE.md` rule (`sender["id"] == owner_when_sent or sender.get("role") == "lead"` within the same `org`). Room-level `access.jsonl` checks were intentionally *not* added to outbound email senders because `GUIDE.md` defines `access` strictly for question viewers (`"Who can ask?"`) and states *"Staff IDs resolve in the same org"* and *"from the then-owner or lead"*.

### Phase 5 — Indexing & Incremental Performance

- Replaced full-room linear scans and repeated `parse_time()` calls with `TimeIndex` buckets sorted once by `(dt, tie, id)` (with a parallel `keys` list so dict payloads are never compared by `bisect`), queried via `bisect_left`/`bisect_right` in $O(\log k)$.
- Indexed `access` by `(org, room, viewer)`, `policy` by `(org, room)`, `signoffs` by `(org, room, quote, by)`, `chat` by `(org, room, task, writer)`, `handoffs` by `(org, room, task)`, `reminders` by `(org, room, task)`, `amendments`/`quotations` by `(org, room, parent)`, `received` mail by `(org, room, doc_id)`, and `delivered` mail by `(org, room)`.
- Cached parsed money lines and agreement clauses by `doc_id`, removed unused `self.tables` and `self.staff_by_id`, and implemented atomic `apply_record(table_name, row, *, replace=True)` via `_prepare_row`, `_remove_row_artifacts`, and `_commit_row` so failed updates never mutate engine state and record replacements clear all prior index entries and caches.

### Known Incremental-Update Limitations

- No public `delete_record(table_name, row_id)` API exists (replacements can transition states such as `signed->draft`, `delivered->bounced`, `grant->revoke`, or `open->closed`, and `_remove_row_artifacts` handles removal internally).
- In-memory only (updates do not write back to JSONL files on disk) and not thread-safe for concurrent `apply_record()` / `answer()` calls without external synchronization.
- Cross-table foreign-key existence is evaluated at query time rather than ingestion time (intentionally supporting out-of-order ingestion, e.g., quotation inserted before its email).
