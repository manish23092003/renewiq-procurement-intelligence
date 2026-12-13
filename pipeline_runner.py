#!/usr/bin/env python3
"""WorkElate RenewIQ Phase 2 — Automation Pipeline Orchestrator.

Coordinates ``HardenedRenewalEngine`` without duplicating domain/business logic:
  1. Configuration and dataset selection
  2. Input discovery
  3. JSONL ingestion
  4. Schema and record validation
  5. Hardened engine initialization
  6. Question processing
  7. Optional incremental event ingestion (versioned envelope)
  8. Decision generation
  9. UTF-8 output serialization
 10. Optional official checker integration (subprocess)
 11. Performance and memory measurement
 12. Execution report generation

No external APIs, no network calls, no side effects on challenge datasets.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import renewal_solver_hardened as rsh  # noqa: E402
from renewal_solver_hardened import (  # noqa: E402
    HardenedRenewalEngine,
    RenewalValidationError,
    TABLES,
    load_jsonl,
    parse_time,
)

DATASET_PATHS = {
    "pilot": PROJECT_ROOT / "Renewal" / "data" / "1000" / "renewal",
    "rollout": PROJECT_ROOT / "Renewal" / "data" / "10000" / "renewal",
}
DATASET_SIZES = {
    "pilot": "1000",
    "rollout": "10000",
}
OFFICIAL_OUTPUT_KEYS = frozenset(("q", "agreement", "price", "approval", "followup", "next"))
EVENT_ENVELOPE_VERSION = "1.0"
VALID_OPERATIONS = frozenset(("insert", "replace"))
# Replace corrections are restricted to versioned entity tables ('tasks', 'staff')
# with an explicit emitted_at timestamp; event-sourced tables ('documents', 'handoffs',
# 'reminders', 'mail', 'chat', 'signoffs', 'access', 'policy') must use append-only
# 'insert' events with new IDs so historical snapshots are never rewritten.
REPLACEABLE_TABLES = frozenset(("tasks", "staff"))


class PipelineError(Exception):
    """Base error raised by pipeline orchestration stages."""


def peak_rss_mib() -> float | None:
    """Measure process peak RSS in MiB when supported by the OS."""
    if os.name == "nt":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        try:
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            psapi = ctypes.WinDLL("psapi")
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            psapi.GetProcessMemoryInfo.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
                ctypes.c_ulong,
            ]
            psapi.GetProcessMemoryInfo.restype = ctypes.c_int
            ok = psapi.GetProcessMemoryInfo(
                kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
            )
            if ok:
                return round(counters.PeakWorkingSetSize / (1024 * 1024), 3)
        except Exception:
            return None
        return None
    try:
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            return round(value / (1024 * 1024), 3)
        return round(value / 1024, 3)
    except Exception:
        return None


@dataclass
class PipelineConfig:
    dataset_name: str
    data_dir: Path
    output_path: Path
    report_path: Path
    events_path: Path | None = None
    event_snapshots_path: Path | None = None
    run_checker: bool = False
    checker_size: str | None = None
    continue_on_event_error: bool = False
    verbose: bool = False


@dataclass
class EventEnvelope:
    line_no: int
    schema_version: str
    event_id: str
    table: str
    operation: str
    record: dict[str, Any]
    sequence: int | None = None
    emitted_at: datetime | None = None


@dataclass
class PipelineReport:
    dataset: str
    dataset_path: str
    output_path: str
    report_path: str
    status: str = "FAIL"
    input_record_counts: dict[str, int] = field(default_factory=dict)
    number_of_questions: int = 0
    records_validated: int = 0
    records_rejected: int = 0
    events_processed: int = 0
    events_inserted: int = 0
    events_replaced: int = 0
    events_duplicate_replayed: int = 0
    events_failed: int = 0
    failed_events: list[dict[str, Any]] = field(default_factory=list)
    event_reevaluations: list[dict[str, Any]] = field(default_factory=list)
    questions_answered: int = 0
    missing_answers: int = 0
    unauthorized_or_empty_answers: int = 0
    processing_time_seconds: float = 0.0
    ingestion_time_seconds: float = 0.0
    indexing_time_seconds: float = 0.0
    event_processing_time_seconds: float = 0.0
    question_processing_time_seconds: float = 0.0
    output_generation_time_seconds: float = 0.0
    memory_peak_rss_mib: float | None = None
    checker_result: dict[str, Any] = field(
        default_factory=lambda: {"executed": False, "passed": None, "returncode": None}
    )
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": self.dataset,
            "dataset_path": self.dataset_path,
            "output_path": self.output_path,
            "report_path": self.report_path,
            "status": self.status,
            "input_record_counts": self.input_record_counts,
            "number_of_questions": self.number_of_questions,
            "records_validated": self.records_validated,
            "records_rejected": self.records_rejected,
            "events_processed": self.events_processed,
            "events_inserted": self.events_inserted,
            "events_replaced": self.events_replaced,
            "events_duplicate_replayed": self.events_duplicate_replayed,
            "events_failed": self.events_failed,
            "failed_events": self.failed_events,
            "event_reevaluations": self.event_reevaluations,
            "questions_answered": self.questions_answered,
            "missing_answers": self.missing_answers,
            "unauthorized_or_empty_answers": self.unauthorized_or_empty_answers,
            "processing_time_seconds": round(self.processing_time_seconds, 6),
            "ingestion_time_seconds": round(self.ingestion_time_seconds, 6),
            "indexing_time_seconds": round(self.indexing_time_seconds, 6),
            "event_processing_time_seconds": round(self.event_processing_time_seconds, 6),
            "question_processing_time_seconds": round(self.question_processing_time_seconds, 6),
            "output_generation_time_seconds": round(self.output_generation_time_seconds, 6),
            "memory_peak_rss_mib": self.memory_peak_rss_mib,
            "checker_result": self.checker_result,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def build_logger(verbose: bool) -> logging.Logger:
    logger = logging.getLogger("renewiq.pipeline")
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG if verbose else logging.WARNING)
    return logger


def validate_question_batch(questions: list[dict[str, Any]]) -> None:
    """Validate structural prerequisites of questions.jsonl without computing answers."""
    seen_q: set[str] = set()
    for idx, q in enumerate(questions, 1):
        qid = q.get("id")
        if not isinstance(qid, str) or not qid.strip():
            raise RenewalValidationError(f"Question row {idx} is missing string 'id'")
        if qid in seen_q:
            raise RenewalValidationError(f"Duplicate question id {qid!r} in questions.jsonl")
        seen_q.add(qid)
        for field_name in ("org", "viewer", "task"):
            val = q.get(field_name)
            if not isinstance(val, str) or not val.strip():
                raise RenewalValidationError(
                    f"Question {qid!r} is missing mandatory string field {field_name!r}"
                )
        parse_time(q.get("at"), context=f"questions:{qid}.at")


def parse_event_envelope(
    raw_line: str,
    line_no: int,
    prev_seq: int | None,
    prev_emitted: datetime | None,
) -> tuple[EventEnvelope, int | None, datetime | None]:
    """Parse and validate a versioned event envelope before touching engine state."""
    try:
        payload = json.loads(raw_line)
    except json.JSONDecodeError as exc:
        raise PipelineError(f"Malformed JSON in events line {line_no}: {exc}") from exc
    if not isinstance(payload, dict):
        raise PipelineError(f"Event line {line_no} must be a JSON object")

    schema_version = payload.get("schema_version", EVENT_ENVELOPE_VERSION)
    if schema_version != EVENT_ENVELOPE_VERSION:
        raise PipelineError(
            f"Unsupported event schema_version {schema_version!r} on line {line_no}; expected {EVENT_ENVELOPE_VERSION!r}"
        )

    raw_event_id = payload.get("event_id")
    if raw_event_id is None:
        event_id = f"line-{line_no}"
    elif isinstance(raw_event_id, str) and raw_event_id.strip():
        event_id = raw_event_id.strip()
    else:
        raise PipelineError(f"Invalid event_id on line {line_no}: {raw_event_id!r}")

    table = payload.get("table")
    if not isinstance(table, str) or table not in TABLES:
        raise PipelineError(f"Invalid or unsupported table {table!r} on event line {line_no}")

    operation = payload.get("operation")
    if not isinstance(operation, str) or operation not in VALID_OPERATIONS:
        raise PipelineError(
            f"Invalid operation {operation!r} on event line {line_no}; expected one of {sorted(VALID_OPERATIONS)}"
        )

    if operation == "replace" and table not in REPLACEABLE_TABLES:
        raise PipelineError(
            f"Replacement operation is not permitted on historical table {table!r} (line {line_no}); "
            "insert a new timestamped record instead"
        )

    record = payload.get("record")
    if not isinstance(record, dict):
        raise PipelineError(f"Event line {line_no} 'record' must be a JSON object")

    sequence: int | None = None
    if "sequence" in payload and payload["sequence"] is not None:
        seq_val = payload["sequence"]
        if isinstance(seq_val, bool) or not isinstance(seq_val, int):
            raise PipelineError(f"Event line {line_no} 'sequence' must be an integer, got {seq_val!r}")
        if prev_seq is not None and seq_val <= prev_seq:
            raise PipelineError(
                f"Out-of-order event sequence {seq_val} <= previous {prev_seq} on line {line_no}"
            )
        sequence = seq_val
        prev_seq = seq_val

    emitted_at: datetime | None = None
    if "emitted_at" in payload and payload["emitted_at"] is not None:
        try:
            emitted_at = parse_time(payload["emitted_at"], context=f"events:{line_no}.emitted_at")
        except RenewalValidationError as exc:
            raise PipelineError(str(exc)) from exc
        if prev_emitted is not None and emitted_at < prev_emitted:
            raise PipelineError(
                f"Out-of-order event emitted_at {payload['emitted_at']!r} on line {line_no}"
            )
        prev_emitted = emitted_at

    if operation == "replace" and emitted_at is None:
        raise PipelineError(
            f"Replacement operation on {table!r} (line {line_no}) requires an explicit emitted_at timestamp "
            "to preserve prior historical snapshots"
        )

    return (
        EventEnvelope(
            line_no=line_no,
            schema_version=schema_version,
            event_id=event_id,
            table=table,
            operation=operation,
            record=record,
            sequence=sequence,
            emitted_at=emitted_at,
        ),
        prev_seq,
        prev_emitted,
    )


def find_relevant_questions(
    engine: HardenedRenewalEngine,
    questions: list[dict[str, Any]],
    table: str,
    record: dict[str, Any],
) -> list[dict[str, Any]]:
    """Select questions whose task/room/org could be affected by an applied event."""
    rec_org = record.get("org")
    if table == "staff":
        return [q for q in questions if q.get("org") == rec_org]
    if table == "tasks":
        rec_id = record.get("id")
        return [q for q in questions if q.get("org") == rec_org and q.get("task") == rec_id]

    rec_room = record.get("room")
    task_filter: str | None = None
    if table in ("handoffs", "reminders"):
        task_filter = record.get("task")
    elif table == "chat":
        task_filter = record.get("link")

    relevant: list[dict[str, Any]] = []
    for q in questions:
        if q.get("org") != rec_org:
            continue
        q_task_id = q.get("task")
        if task_filter is not None:
            if q_task_id == task_filter:
                relevant.append(q)
            continue
        task = engine.tasks.get(q_task_id) if isinstance(q_task_id, str) else None
        if task and task.get("org") == rec_org and task.get("room") == rec_room:
            relevant.append(q)
    return relevant


def validate_output_shape(result: dict[str, Any]) -> None:
    """Verify the strict five-group output contract before serialization."""
    if set(result.keys()) != OFFICIAL_OUTPUT_KEYS:
        raise PipelineError(
            f"Solver returned unexpected output keys {sorted(result.keys())!r}; expected {sorted(OFFICIAL_OUTPUT_KEYS)!r}"
        )


def _init_engine_from_preloaded(
    data_dir: Path, preloaded_tables: dict[str, list[dict[str, Any]]]
) -> HardenedRenewalEngine:
    """Initialize HardenedRenewalEngine using already-ingested tables without re-reading disk."""
    orig_load = rsh.load_jsonl

    def preloaded_loader(folder: Path, name: str) -> list[dict[str, Any]]:
        if folder == data_dir and name in preloaded_tables:
            return preloaded_tables[name]
        return orig_load(folder, name)

    rsh.load_jsonl = preloaded_loader
    try:
        return HardenedRenewalEngine(data_dir)
    finally:
        rsh.load_jsonl = orig_load


def _write_utf8_report(report_path: Path, report: PipelineReport, logger: logging.Logger) -> bool:
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with report_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        return True
    except OSError as exc:
        logger.error("Failed to write report %s: %s", report_path, exc)
        return False


def run_pipeline(config: PipelineConfig) -> tuple[int, PipelineReport]:
    """Execute the full 12-stage RenewIQ automation pipeline."""
    logger = build_logger(config.verbose)
    t_pipeline_start = time.perf_counter()
    report = PipelineReport(
        dataset=config.dataset_name,
        dataset_path=str(config.data_dir),
        output_path=str(config.output_path),
        report_path=str(config.report_path),
    )

    try:
        # Stage 2: Input discovery
        logger.info("Stage 2: Discovering input files in %s", config.data_dir)
        if not config.data_dir.exists() or not config.data_dir.is_dir():
            raise PipelineError(f"Dataset directory does not exist: {config.data_dir}")

        required_names = TABLES + ("questions",)
        missing_files = [
            f"{name}.jsonl" for name in required_names if not (config.data_dir / f"{name}.jsonl").is_file()
        ]
        if missing_files:
            raise PipelineError(
                f"Missing required JSONL files in {config.data_dir}: {', '.join(missing_files)}"
            )

        if config.events_path is not None and not config.events_path.is_file():
            raise PipelineError(f"Events file does not exist: {config.events_path}")

        # Stage 3: JSONL ingestion
        logger.info("Stage 3: Ingesting JSONL tables and questions")
        t_ingest_start = time.perf_counter()
        preloaded_tables: dict[str, list[dict[str, Any]]] = {}
        for name in TABLES:
            rows = load_jsonl(config.data_dir, name)
            preloaded_tables[name] = rows
            report.input_record_counts[name] = len(rows)

        questions = load_jsonl(config.data_dir, "questions")
        report.input_record_counts["questions"] = len(questions)
        report.number_of_questions = len(questions)
        report.ingestion_time_seconds = time.perf_counter() - t_ingest_start

        # Stage 4: Schema and question batch validation
        logger.info("Stage 4: Validating question schema")
        validate_question_batch(questions)
        total_table_records = sum(report.input_record_counts[t] for t in TABLES)

        # Stage 5: Hardened engine initialization (single source of truth)
        logger.info("Stage 5: Initializing HardenedRenewalEngine")
        t_index_start = time.perf_counter()
        engine = _init_engine_from_preloaded(config.data_dir, preloaded_tables)
        preloaded_tables.clear()
        report.indexing_time_seconds = time.perf_counter() - t_index_start
        report.records_validated += total_table_records + len(questions)

        # Stage 6: Baseline question processing (only needed before incremental events)
        t_q_start = time.perf_counter()
        latest_answers: dict[str, dict[str, Any]] = {}
        if config.events_path is not None:
            logger.info("Stage 6: Evaluating baseline snapshot for %d questions before events", len(questions))
            for q in questions:
                ans = engine.answer(q)
                validate_output_shape(ans)
                latest_answers[q["id"]] = ans
        else:
            logger.info("Stage 6: Deferring %d questions directly to decision generation", len(questions))
        t_q_pre_elapsed = time.perf_counter() - t_q_start

        # Stage 7: Optional incremental event ingestion
        snapshot_records: list[dict[str, Any]] = []
        if config.events_path is not None:
            logger.info("Stage 7: Processing incremental event stream %s", config.events_path)
            t_ev_start = time.perf_counter()
            prev_seq: int | None = None
            prev_emitted: datetime | None = None

            with config.events_path.open("r", encoding="utf-8") as ev_handle:
                for line_no, raw_line in enumerate(ev_handle, 1):
                    stripped = raw_line.strip()
                    if not stripped:
                        continue
                    try:
                        env, next_seq, next_emitted = parse_event_envelope(
                            stripped, line_no, prev_seq, prev_emitted
                        )
                        rec_id = env.record.get("id")
                        existing = (
                            engine._seen_rows[env.table].get(rec_id)
                            if isinstance(rec_id, str)
                            else None
                        )
                        if env.operation == "replace":
                            if not isinstance(rec_id, str) or existing is None:
                                raise PipelineError(
                                    f"Cannot replace non-existent record id {rec_id!r} in {env.table} (line {line_no})"
                                )
                        is_exact_dup = existing is not None and existing == env.record

                        t_apply_start = time.perf_counter()
                        engine.apply_record(
                            env.table,
                            env.record,
                            replace=(env.operation == "replace"),
                            available_at=env.emitted_at,
                        )

                        prev_seq = next_seq
                        prev_emitted = next_emitted
                        report.records_validated += 1
                        report.events_processed += 1

                        if is_exact_dup:
                            report.events_duplicate_replayed += 1
                            report.warnings.append(
                                f"Event {env.event_id} (line {line_no}) was an exact duplicate replay for {env.table}:{rec_id}"
                            )
                        elif env.operation == "replace":
                            report.events_replaced += 1
                            report.warnings.append(
                                f"Event {env.event_id} (line {line_no}) replaced {env.table}:{rec_id}; historical snapshots referencing this ID were updated"
                            )
                        else:
                            report.events_inserted += 1

                        # Re-evaluate only questions affected by the applied event, always
                        # preserving each question's own original timestamp.
                        relevant = find_relevant_questions(engine, questions, env.table, env.record)
                        changed_qids: list[str] = []
                        for rq in relevant:
                            new_ans = engine.answer(rq)
                            validate_output_shape(new_ans)
                            if latest_answers.get(rq["id"]) != new_ans:
                                changed_qids.append(rq["id"])
                            latest_answers[rq["id"]] = new_ans

                        ev_ms = (time.perf_counter() - t_apply_start) * 1000.0
                        reeval_entry = {
                            "event_id": env.event_id,
                            "line": line_no,
                            "table": env.table,
                            "operation": env.operation,
                            "record_id": rec_id,
                            "duplicate_replay": is_exact_dup,
                            "relevant_questions": len(relevant),
                            "changed_questions": changed_qids,
                            "elapsed_ms": round(ev_ms, 6),
                        }
                        report.event_reevaluations.append(reeval_entry)
                        if config.event_snapshots_path is not None:
                            snapshot_records.append(
                                {
                                    **reeval_entry,
                                    "answers": [latest_answers[rq["id"]] for rq in relevant],
                                }
                            )
                    except (PipelineError, RenewalValidationError) as exc:
                        report.events_failed += 1
                        report.records_rejected += 1
                        err_msg = f"Event failure at line {line_no}: {exc}"
                        report.errors.append(err_msg)
                        report.failed_events.append(
                            {
                                "line": line_no,
                                "raw": stripped,
                                "error": str(exc),
                            }
                        )
                        logger.error(err_msg)
                        if not config.continue_on_event_error:
                            raise PipelineError(err_msg) from exc

            report.event_processing_time_seconds = time.perf_counter() - t_ev_start

        # Stage 8: Decision generation (authoritative final pass in question order)
        logger.info("Stage 8: Generating final decisions")
        t_final_q_start = time.perf_counter()
        outputs: list[dict[str, Any]] = []
        for q in questions:
            ans = engine.answer(q)
            validate_output_shape(ans)
            outputs.append(ans)
            report.questions_answered += 1
            if ans["agreement"] is None:
                report.unauthorized_or_empty_answers += 1
        report.question_processing_time_seconds = t_q_pre_elapsed + (
            time.perf_counter() - t_final_q_start
        )
        report.missing_answers = report.number_of_questions - report.questions_answered

        # Stage 9: UTF-8 output serialization (never embed operational logs)
        logger.info("Stage 9: Writing UTF-8 JSONL output to %s", config.output_path)
        t_out_start = time.perf_counter()
        try:
            config.output_path.parent.mkdir(parents=True, exist_ok=True)
            with config.output_path.open("w", encoding="utf-8", newline="\n") as out_fh:
                for row in outputs:
                    out_fh.write(
                        json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                        + "\n"
                    )
            if config.event_snapshots_path is not None and config.events_path is not None:
                config.event_snapshots_path.parent.mkdir(parents=True, exist_ok=True)
                with config.event_snapshots_path.open("w", encoding="utf-8", newline="\n") as snap_fh:
                    for snap in snapshot_records:
                        snap_fh.write(
                            json.dumps(snap, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                            + "\n"
                        )
        except OSError as exc:
            raise PipelineError(f"Output write failure for {config.output_path}: {exc}") from exc
        report.output_generation_time_seconds = time.perf_counter() - t_out_start

        # Stage 10: Official checker integration
        if config.run_checker:
            size = config.checker_size or DATASET_SIZES.get(config.dataset_name)
            if size not in ("1000", "10000"):
                raise PipelineError(
                    "Checker requested but dataset size could not be inferred; pass --checker-size 1000 or 10000"
                )
            checker_script = PROJECT_ROOT / "Renewal" / "check.py"
            data_root = PROJECT_ROOT / "Renewal" / "data"
            if not checker_script.is_file():
                raise PipelineError(f"Official checker not found: {checker_script}")
            logger.info("Stage 10: Running official checker for size %s", size)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(checker_script),
                    "renewal",
                    size,
                    str(config.output_path),
                    "--data",
                    str(data_root),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            passed = proc.returncode == 0
            report.checker_result = {
                "executed": True,
                "track": "renewal",
                "size": size,
                "returncode": proc.returncode,
                "passed": passed,
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
            }
            if not passed:
                msg = (
                    f"Official checker failed (exit {proc.returncode}): "
                    f"{proc.stderr.strip() or proc.stdout.strip()}"
                )
                report.errors.append(msg)
                raise PipelineError(msg)

        if report.events_failed > 0 or report.errors:
            report.status = "FAIL"
            exit_code = 1
        else:
            report.status = "PASS"
            exit_code = 0

    except (PipelineError, RenewalValidationError, OSError) as exc:
        if str(exc) not in report.errors:
            report.errors.append(str(exc))
        if isinstance(exc, RenewalValidationError) and report.records_rejected == 0:
            report.records_rejected += 1
        report.status = "FAIL"
        logger.error("Pipeline failed: %s", exc)
        exit_code = 2 if isinstance(exc, RenewalValidationError) else 1
    finally:
        # Stage 11 & 12: Performance metrics & execution report generation
        if report.number_of_questions > 0 and report.questions_answered < report.number_of_questions:
            report.missing_answers = report.number_of_questions - report.questions_answered
        report.processing_time_seconds = time.perf_counter() - t_pipeline_start
        report.memory_peak_rss_mib = peak_rss_mib()
        if not _write_utf8_report(config.report_path, report, logger):
            exit_code = 1

    return exit_code, report


def parse_args(argv: list[str] | None = None) -> PipelineConfig:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--dataset",
        choices=("pilot", "rollout"),
        help="Official dataset preset resolved relative to pipeline_runner.py",
    )
    group.add_argument(
        "--input-dir",
        "--data-dir",
        dest="data_dir",
        type=Path,
        help="Custom folder containing the 10 Renewal JSONL tables and questions.jsonl",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output JSONL path (defaults to <project>/<dataset>_pipeline.jsonl)",
    )
    parser.add_argument(
        "-r",
        "--report",
        type=Path,
        help="Execution report JSON path (defaults to <project>/<dataset>_report.json)",
    )
    parser.add_argument(
        "-e",
        "--events",
        type=Path,
        help="Optional incremental event stream JSONL using versioned envelopes",
    )
    parser.add_argument(
        "--event-snapshots",
        type=Path,
        help="Optional JSONL path to record per-event re-evaluation snapshots",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run the official Renewal/check.py grader on the generated output",
    )
    parser.add_argument(
        "--checker-size",
        choices=("1000", "10000"),
        help="Checker size when using --data-dir with --check",
    )
    parser.add_argument(
        "--continue-on-event-error",
        action="store_true",
        help="Skip invalid events, log them in failed_events, and still fail with non-zero exit code",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Emit stage logs to stderr",
    )

    args = parser.parse_args(argv)
    if args.dataset:
        dataset_name = args.dataset
        data_dir = DATASET_PATHS[args.dataset]
    else:
        data_dir = args.data_dir
        dataset_name = data_dir.name or "custom"

    default_prefix = args.dataset if args.dataset else "custom"
    output_path = args.output if args.output is not None else PROJECT_ROOT / f"{default_prefix}_pipeline.jsonl"
    report_path = args.report if args.report is not None else PROJECT_ROOT / f"{default_prefix}_report.json"

    return PipelineConfig(
        dataset_name=dataset_name,
        data_dir=data_dir,
        output_path=output_path,
        report_path=report_path,
        events_path=args.events,
        event_snapshots_path=args.event_snapshots,
        run_checker=args.check,
        checker_size=args.checker_size,
        continue_on_event_error=args.continue_on_event_error,
        verbose=args.verbose,
    )


def main(argv: list[str] | None = None) -> int:
    config = parse_args(argv)
    exit_code, report = run_pipeline(config)
    summary = (
        f"dataset={report.dataset} status={report.status} "
        f"answered={report.questions_answered}/{report.number_of_questions} "
        f"events={report.events_processed} rejected={report.records_rejected}"
    )
    if report.checker_result.get("executed"):
        summary += f" checker={'PASS' if report.checker_result.get('passed') else 'FAIL'}"
    print(summary, file=sys.stderr)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
