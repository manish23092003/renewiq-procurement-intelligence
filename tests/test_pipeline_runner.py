"""Comprehensive tests for pipeline_runner.py (WorkElate RenewIQ Phase 2)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from pipeline_runner import OFFICIAL_OUTPUT_KEYS, PipelineConfig, run_pipeline  # noqa: E402
from renewal_solver import RenewalEngine, load_jsonl as baseline_load_jsonl  # noqa: E402
from test_renewal_hardened import (  # noqa: E402
    make_fixture_data,
    make_question,
    write_fixture,
)


@cache
def _baseline_rows(size_label: str) -> list[dict]:
    folder = ROOT / "Renewal" / "data" / size_label / "renewal"
    engine = RenewalEngine(folder)
    return [engine.answer(q) for q in baseline_load_jsonl(folder, "questions")]


def write_custom_dataset(folder: Path, data: dict[str, list[dict]], questions: list[dict]) -> None:
    write_fixture(folder, data)
    with (folder / "questions.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for q in questions:
            fh.write(json.dumps(q) + "\n")


class PipelineRunnerTests(unittest.TestCase):
    def test_pilot_execution_utf8_contract_checker_and_equivalence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            out_path = tmp_dir / "pilot_out.jsonl"
            rep_path = tmp_dir / "pilot_rep.json"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "pipeline_runner.py"),
                    "--dataset",
                    "pilot",
                    "--output",
                    str(out_path),
                    "--report",
                    str(rep_path),
                    "--check",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

            raw_bytes = out_path.read_bytes()
            self.assertFalse(raw_bytes.startswith(b"\xef\xbb\xbf"), "Output must not contain UTF-8 BOM")
            self.assertNotIn(b"\r\n", raw_bytes, "Output must use LF line endings")

            out_rows = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(out_rows), 121)
            for row in out_rows:
                self.assertEqual(set(row.keys()), OFFICIAL_OUTPUT_KEYS)

            official_rows = _baseline_rows("1000")
            self.assertEqual(out_rows, official_rows)

            report = json.loads(rep_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["dataset"], "pilot")
            self.assertEqual(report["number_of_questions"], 121)
            self.assertEqual(report["questions_answered"], 121)
            self.assertEqual(report["missing_answers"], 0)
            self.assertEqual(report["records_rejected"], 0)
            self.assertTrue(report["checker_result"]["executed"])
            self.assertTrue(report["checker_result"]["passed"])
            self.assertEqual(report["checker_result"]["returncode"], 0)
            for key in (
                "input_record_counts",
                "records_validated",
                "events_processed",
                "processing_time_seconds",
                "ingestion_time_seconds",
                "indexing_time_seconds",
                "output_generation_time_seconds",
                "memory_peak_rss_mib",
                "errors",
                "warnings",
            ):
                self.assertIn(key, report)

    def test_rollout_execution_checker_and_equivalence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            out_path = tmp_dir / "rollout_out.jsonl"
            rep_path = tmp_dir / "rollout_rep.json"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "pipeline_runner.py"),
                    "--dataset",
                    "rollout",
                    "--output",
                    str(out_path),
                    "--report",
                    str(rep_path),
                    "--check",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

            out_rows = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(out_rows), 1201)
            official_rows = _baseline_rows("10000")
            self.assertEqual(out_rows, official_rows)

            report = json.loads(rep_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["questions_answered"], 1201)
            self.assertTrue(report["checker_result"]["passed"])

    def test_reproducibility_and_different_working_directory_execution(self) -> None:
        with tempfile.TemporaryDirectory() as outer_cwd:
            cwd_path = Path(outer_cwd)
            out1 = cwd_path / "run1.jsonl"
            rep1 = cwd_path / "rep1.json"
            out2 = cwd_path / "run2.jsonl"
            rep2 = cwd_path / "rep2.json"

            for out_p, rep_p in ((out1, rep1), (out2, rep2)):
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "pipeline_runner.py"),
                        "--dataset",
                        "pilot",
                        "--output",
                        out_p.name,
                        "--report",
                        rep_p.name,
                        "--check",
                    ],
                    cwd=str(cwd_path),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)

            self.assertEqual(out1.read_bytes(), out2.read_bytes())

    def test_missing_dataset_and_missing_files_fail_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # 1) Non-existent dataset directory
            cfg_missing_dir = PipelineConfig(
                dataset_name="missing",
                data_dir=tmp_dir / "does_not_exist",
                output_path=tmp_dir / "out.jsonl",
                report_path=tmp_dir / "rep_missing.json",
            )
            rc, rep = run_pipeline(cfg_missing_dir)
            self.assertNotEqual(rc, 0)
            self.assertEqual(rep.status, "FAIL")
            self.assertTrue(rep.errors)
            self.assertFalse(cfg_missing_dir.output_path.exists())

            # 2) Existing folder missing required JSONL file
            partial_dir = tmp_dir / "partial"
            partial_dir.mkdir()
            (partial_dir / "access.jsonl").write_text("", encoding="utf-8")
            cfg_missing_files = PipelineConfig(
                dataset_name="partial",
                data_dir=partial_dir,
                output_path=tmp_dir / "out2.jsonl",
                report_path=tmp_dir / "rep_partial.json",
            )
            rc2, rep2 = run_pipeline(cfg_missing_files)
            self.assertNotEqual(rc2, 0)
            self.assertEqual(rep2.status, "FAIL")
            self.assertIn("Missing required JSONL files", rep2.errors[0])

    def test_malformed_jsonl_and_output_write_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            data_dir = tmp_dir / "ds"
            data_dir.mkdir()
            data = make_fixture_data()
            write_custom_dataset(data_dir, data, [make_question()])
            # Inject malformed JSON line into mail.jsonl
            with (data_dir / "mail.jsonl").open("a", encoding="utf-8") as fh:
                fh.write("{bad json\n")

            cfg = PipelineConfig(
                dataset_name="bad_jsonl",
                data_dir=data_dir,
                output_path=tmp_dir / "out.jsonl",
                report_path=tmp_dir / "rep.json",
            )
            rc, rep = run_pipeline(cfg)
            self.assertNotEqual(rc, 0)
            self.assertEqual(rep.status, "FAIL")
            self.assertIn("Invalid JSON", rep.errors[0])

            # Valid dataset, but output path points beneath an existing regular file -> OSError
            valid_dir = tmp_dir / "valid_ds"
            valid_dir.mkdir()
            write_custom_dataset(valid_dir, make_fixture_data(), [make_question()])
            blocker = tmp_dir / "file_blocker"
            blocker.write_text("x", encoding="utf-8")
            cfg_write_err = PipelineConfig(
                dataset_name="write_err",
                data_dir=valid_dir,
                output_path=blocker / "out.jsonl",
                report_path=tmp_dir / "rep_write_err.json",
            )
            rc_w, rep_w = run_pipeline(cfg_write_err)
            self.assertNotEqual(rc_w, 0)
            self.assertEqual(rep_w.status, "FAIL")
            self.assertTrue(any("Output write failure" in e for e in rep_w.errors))

    def test_optional_event_processing_respects_question_timestamps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            data_dir = tmp_dir / "ds"
            data_dir.mkdir()
            data = make_fixture_data()
            q_early = dict(make_question(at="2026-12-14T15:00+05:30"), id="q_early")
            q_late = dict(make_question(at="2026-12-14T16:12+05:30"), id="q_late")
            write_custom_dataset(data_dir, data, [q_early, q_late])

            events_file = tmp_dir / "events.jsonl"
            # Event 1: insert delivered HOLD at 15:20 -> affects q_late (16:12), MUST NOT affect q_early (15:00).
            # Event 2: explicit replace on tasks due time.
            events = [
                {
                    "schema_version": "1.0",
                    "event_id": "ev_hold",
                    "sequence": 1,
                    "emitted_at": "2026-12-14T15:20+05:30",
                    "table": "mail",
                    "operation": "insert",
                    "record": {
                        "id": "mail_hold_ev",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T15:20+05:30",
                        "sender": "arjun@org1.example",
                        "to": "desk@copperleaf.example",
                        "body": "HOLD PN-N12 / Buses",
                        "files": [],
                        "delivery": "delivered",
                    },
                },
                {
                    "schema_version": "1.0",
                    "event_id": "ev_task_due",
                    "sequence": 2,
                    "emitted_at": "2026-12-14T15:25+05:30",
                    "table": "tasks",
                    "operation": "replace",
                    "record": dict(data["tasks"][0], due="2026-12-14T16:00+05:30"),
                },
            ]
            events_file.write_text(
                "\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8"
            )

            out_path = tmp_dir / "out.jsonl"
            rep_path = tmp_dir / "rep.json"
            snap_path = tmp_dir / "snaps.jsonl"
            rc, rep = run_pipeline(
                PipelineConfig(
                    dataset_name="custom",
                    data_dir=data_dir,
                    output_path=out_path,
                    report_path=rep_path,
                    events_path=events_file,
                    event_snapshots_path=snap_path,
                )
            )
            self.assertEqual(rc, 0, msg=rep.errors)
            self.assertEqual(rep.status, "PASS")
            self.assertEqual(rep.events_processed, 2)
            self.assertEqual(rep.events_inserted, 1)
            self.assertEqual(rep.events_replaced, 1)
            self.assertEqual(rep.events_failed, 0)

            rows = {
                r["q"]: r
                for r in (json.loads(l) for l in out_path.read_text(encoding="utf-8").splitlines())
            }
            # q_early (15:00) must NOT see the 15:20 HOLD email!
            self.assertIsNone(rows["q_early"]["followup"]["receipt"])
            self.assertEqual(rows["q_early"]["next"]["action"], "request_hold")
            # q_late (16:12) sees both the 15:20 HOLD and the replaced 16:00 due time.
            self.assertEqual(rows["q_late"]["followup"]["receipt"], "mail_hold_ev")
            self.assertEqual(rows["q_late"]["followup"]["state"], "kept")
            self.assertEqual(rows["q_late"]["followup"]["due"], "2026-12-14T16:00+05:30")
            self.assertEqual(rows["q_late"]["next"]["action"], "closed")

            # Original dataset files on disk remain completely unmodified.
            orig_mail_lines = (data_dir / "mail.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(orig_mail_lines), len(data["mail"]))
            self.assertTrue(snap_path.is_file())

    def test_incremental_event_replay_on_official_pilot_passes_checker(self) -> None:
        pilot_mail_path = ROOT / "Renewal" / "data" / "1000" / "renewal" / "mail.jsonl"
        receipt_row = None
        for line in pilot_mail_path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("id") == "x1621e74b446a":
                receipt_row = row
                break
        self.assertIsNotNone(receipt_row)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            events_file = tmp_dir / "replay.jsonl"
            envelope = {
                "schema_version": "1.0",
                "event_id": "dup_replay_1",
                "table": "mail",
                "operation": "insert",
                "record": receipt_row,
            }
            events_file.write_text(json.dumps(envelope) + "\n", encoding="utf-8")

            out_path = tmp_dir / "pilot_replay.jsonl"
            rep_path = tmp_dir / "pilot_replay_rep.json"
            rc, rep = run_pipeline(
                PipelineConfig(
                    dataset_name="pilot",
                    data_dir=ROOT / "Renewal" / "data" / "1000" / "renewal",
                    output_path=out_path,
                    report_path=rep_path,
                    events_path=events_file,
                    run_checker=True,
                )
            )
            self.assertEqual(rc, 0, msg=rep.errors)
            self.assertEqual(rep.status, "PASS")
            self.assertEqual(rep.events_processed, 1)
            self.assertEqual(rep.events_duplicate_replayed, 1)
            self.assertTrue(rep.checker_result["passed"])
            out_rows = [json.loads(l) for l in out_path.read_text(encoding="utf-8").splitlines()]
            official_rows = _baseline_rows("1000")
            self.assertEqual(out_rows, official_rows)

    def test_failed_event_atomicity_ordering_and_envelope_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            data_dir = tmp_dir / "ds"
            data_dir.mkdir()
            data = make_fixture_data()
            write_custom_dataset(data_dir, data, [make_question()])

            # Construct stream with:
            # 1) valid insert
            # 2) invalid replace on append-only 'mail'
            # 3) out-of-order sequence
            # 4) replace on non-existent document ID
            # 5) conflicting insert sharing existing ID
            # 6) invalid timestamp inside engine validation
            # 7) valid second insert (processed when continue_on_event_error=True)
            bad_events = [
                {
                    "schema_version": "1.0",
                    "event_id": "ev_ok_1",
                    "sequence": 10,
                    "table": "signoffs",
                    "operation": "insert",
                    "record": {
                        "id": "so_fin_1",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T15:50+05:30",
                        "quote": "doc_q1",
                        "by": "staff_fin",
                        "decision": "cleared",
                    },
                },
                {
                    "schema_version": "1.0",
                    "event_id": "ev_bad_replace_mail",
                    "sequence": 11,
                    "table": "mail",
                    "operation": "replace",
                    "record": dict(data["mail"][0], body="tampered"),
                },
                {
                    "schema_version": "1.0",
                    "event_id": "ev_bad_seq",
                    "sequence": 5,
                    "table": "chat",
                    "operation": "insert",
                    "record": {
                        "id": "ch_1",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T15:51+05:30",
                        "writer": "staff_vp",
                        "link": "task_1",
                        "text": "Pause supplier contact.",
                    },
                },
                {
                    "schema_version": "1.0",
                    "event_id": "ev_bad_missing_replace",
                    "sequence": 12,
                    "table": "documents",
                    "operation": "replace",
                    "record": dict(data["documents"][1], id="doc_does_not_exist"),
                },
                {
                    "schema_version": "1.0",
                    "event_id": "ev_bad_conflicting_insert",
                    "sequence": 13,
                    "table": "documents",
                    "operation": "insert",
                    "record": dict(data["documents"][1], revision=99),
                },
                {
                    "schema_version": "1.0",
                    "event_id": "ev_bad_timestamp",
                    "sequence": 14,
                    "table": "mail",
                    "operation": "insert",
                    "record": {
                        "id": "mail_bad_ts",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "not-a-timestamp",
                        "delivery": "delivered",
                    },
                },
                {
                    "schema_version": "1.0",
                    "event_id": "ev_ok_2",
                    "sequence": 15,
                    "table": "signoffs",
                    "operation": "insert",
                    "record": {
                        "id": "so_vp_1",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T15:55+05:30",
                        "quote": "doc_q1",
                        "by": "staff_vp",
                        "decision": "exception",
                    },
                },
            ]
            events_file = tmp_dir / "mixed_events.jsonl"
            events_file.write_text("\n".join(json.dumps(e) for e in bad_events) + "\n", encoding="utf-8")

            # Mode A: default abort on first failed event -> nonzero exit, valid ev_ok_1 applied before failure, no output written.
            out_abort = tmp_dir / "out_abort.jsonl"
            rep_abort = tmp_dir / "rep_abort.json"
            rc_a, r_a = run_pipeline(
                PipelineConfig(
                    dataset_name="custom",
                    data_dir=data_dir,
                    output_path=out_abort,
                    report_path=rep_abort,
                    events_path=events_file,
                    continue_on_event_error=False,
                )
            )
            self.assertNotEqual(rc_a, 0)
            self.assertEqual(r_a.status, "FAIL")
            self.assertEqual(r_a.events_processed, 1)
            self.assertEqual(r_a.events_failed, 1)
            self.assertEqual(len(r_a.failed_events), 1)
            self.assertFalse(out_abort.exists())

            # Mode B: continue_on_event_error -> all 5 bad events rejected atomically, ev_ok_1 & ev_ok_2 applied cleanly, still exits nonzero.
            out_skip = tmp_dir / "out_skip.jsonl"
            rep_skip = tmp_dir / "rep_skip.json"
            rc_b, r_b = run_pipeline(
                PipelineConfig(
                    dataset_name="custom",
                    data_dir=data_dir,
                    output_path=out_skip,
                    report_path=rep_skip,
                    events_path=events_file,
                    continue_on_event_error=True,
                )
            )
            self.assertNotEqual(rc_b, 0)
            self.assertEqual(r_b.status, "FAIL")
            self.assertEqual(r_b.events_processed, 2)
            self.assertEqual(r_b.events_failed, 5)
            self.assertEqual(r_b.records_rejected, 5)
            self.assertEqual(len(r_b.failed_events), 5)

            out_rows = [json.loads(l) for l in out_skip.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(out_rows), 1)
            # Both valid signoffs took effect, and none of the failed events polluted state.
            self.assertTrue(out_rows[0]["approval"]["cleared"])
            self.assertEqual(out_rows[0]["price"]["quote"], "doc_q1")
            self.assertFalse(out_rows[0]["approval"]["paused"])
            self.assertEqual(out_rows[0]["next"]["action"], "review_price")

    def test_checker_failure_produces_nonzero_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # Create a modified copy of pilot data with one wrong quotation amount so checker fails.
            bad_pilot = tmp_dir / "bad_pilot"
            bad_pilot.mkdir()
            src_pilot = ROOT / "Renewal" / "data" / "1000" / "renewal"
            for name in (
                "access",
                "chat",
                "documents",
                "handoffs",
                "mail",
                "policy",
                "reminders",
                "signoffs",
                "staff",
                "tasks",
                "questions",
            ):
                content = (src_pilot / f"{name}.jsonl").read_text(encoding="utf-8")
                if name == "documents":
                    # Alter Leena's opening selected quotation (xd45d4a1e193d) so price mismatches checks.jsonl
                    lines = []
                    changed = False
                    for l in content.splitlines():
                        row = json.loads(l)
                        if row.get("id") == "xd45d4a1e193d":
                            row["text"] = row["text"].replace("INR 4,75,200", "INR 4,75,300")
                            changed = True
                        lines.append(json.dumps(row))
                    self.assertTrue(changed)
                    content = "\n".join(lines) + "\n"
                (bad_pilot / f"{name}.jsonl").write_text(content, encoding="utf-8")

            out_path = tmp_dir / "bad_out.jsonl"
            rep_path = tmp_dir / "bad_rep.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "pipeline_runner.py"),
                    "--data-dir",
                    str(bad_pilot),
                    "--output",
                    str(out_path),
                    "--report",
                    str(rep_path),
                    "--check",
                    "--checker-size",
                    "1000",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            rep = json.loads(rep_path.read_text(encoding="utf-8"))
            self.assertEqual(rep["status"], "FAIL")
            self.assertTrue(rep["checker_result"]["executed"])
            self.assertFalse(rep["checker_result"]["passed"])
            self.assertNotEqual(rep["checker_result"]["returncode"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
