"""Final pre-frontend hardening tests for engine, pipeline, and privacy guarantees."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from renewal_solver_hardened import HardenedRenewalEngine, parse_time  # noqa: E402
from test_renewal_hardened import make_fixture_data, make_question, write_fixture  # noqa: E402


def _write_dataset(folder: Path, data: dict[str, list[dict]], questions: list[dict]) -> None:
    write_fixture(folder, data)
    with (folder / "questions.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for q in questions:
            fh.write(json.dumps(q) + "\n")


class HardeningSprintTests(unittest.TestCase):
    def test_withdrawn_signoff_maintains_formal_state_and_redacts_private_content(self) -> None:
        data = make_fixture_data()
        data["signoffs"].extend(
            [
                {
                    "id": "so_fin_1",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T15:50+05:30",
                    "quote": "doc_q1",
                    "by": "staff_fin",
                    "decision": "cleared",
                },
                {
                    "id": "so_vp_ok",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T15:55+05:30",
                    "quote": "doc_q1",
                    "by": "staff_vp",
                    "decision": "exception",
                },
                {
                    "id": "so_vp_withdrawn",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T16:00+05:30",
                    "quote": "doc_q1",
                    "by": "staff_vp",
                    "decision": "withdrawn",
                    "note": "CONFIDENTIAL PRIVATE REASON DO NOT EXPOSE",
                    "comment": "Internal disciplinary note",
                },
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            _write_dataset(folder, data, [make_question()])
            engine = HardenedRenewalEngine(folder)
            trace = engine.explain(make_question())

        # Official approval rule: latest 'withdrawn' revokes approval cleanly.
        ap = trace["decision"]["approval"]
        self.assertEqual(ap["vp"], "so_vp_withdrawn")
        self.assertFalse(ap["cleared"])

        # Private note/comment must NEVER leak into explain trace or sanitized record.
        serialized_trace = json.dumps(trace)
        self.assertNotIn("CONFIDENTIAL PRIVATE REASON", serialized_trace)
        self.assertNotIn("Internal disciplinary note", serialized_trace)
        ap_claim = next(c for c in trace["claims"] if c["group"] == "approval")
        vp_sup = next(r for r in ap_claim["supporting_records"] if r["record_id"] == "so_vp_withdrawn")
        self.assertTrue(vp_sup["private_content_redacted"])
        self.assertEqual(vp_sup["decision"], "withdrawn")

    def test_cross_org_and_cross_room_isolation_in_engine_and_explain(self) -> None:
        data = make_fixture_data()
        # Add second org and second room with active access and sensitive records
        data["staff"].append(
            {
                "id": "staff_other_org",
                "org": "ORG2",
                "name": "Other Org Lead",
                "email": "lead@org2.example",
                "role": "lead",
                "active": True,
            }
        )
        data["access"].append(
            {
                "id": "acc_org2",
                "org": "ORG2",
                "room": "room_1",
                "at": "2026-12-10T10:00+05:30",
                "viewer": "staff_other_org",
                "state": "grant",
            }
        )
        data["mail"].append(
            {
                "id": "mail_other_room",
                "org": "ORG1",
                "room": "room_2",
                "at": "2026-12-14T15:20+05:30",
                "sender": "leena@org1.example",
                "to": "desk@copperleaf.example",
                "body": "HOLD PN-N12 / Secret room 2",
                "files": [],
                "delivery": "delivered",
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            _write_dataset(folder, data, [make_question()])
            engine = HardenedRenewalEngine(folder)

            # Cross-org viewer asking about ORG1 task_1 -> denied & zero trace leakage
            cross_org_q = {
                "id": "q_cross_org",
                "org": "ORG2",
                "viewer": "staff_other_org",
                "task": "task_1",
                "at": "2026-12-14T16:12+05:30",
                "text": "Cross org probe",
            }
            trace_co = engine.explain(cross_org_q)
            self.assertFalse(trace_co["authorized"])
            self.assertIsNone(trace_co["decision"]["agreement"])
            self.assertEqual(trace_co["claims"], [])

            # Authorized ORG1 question must never see room_2 mail
            trace_ok = engine.explain(make_question())
            self.assertNotIn("mail_other_room", json.dumps(trace_ok))
            self.assertIsNone(trace_ok["decision"]["followup"]["receipt"])

    def test_temporal_preservation_across_quotations_documents_ownership_and_staff(self) -> None:
        data = make_fixture_data()
        q_412 = dict(make_question(at="2026-12-14T16:12+05:30"), id="q_412")
        q_448 = dict(make_question(at="2026-12-14T16:48+05:30"), id="q_448")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            _write_dataset(folder, data, [q_412, q_448])
            engine = HardenedRenewalEngine(folder)
            snap_412 = engine.answer(q_412)

            # 1) Later quotation r2 at 16:26 + email at 16:31
            engine.apply_record(
                "documents",
                {
                    "id": "doc_q2",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T16:26+05:30",
                    "effective": "2026-12-14T16:26+05:30",
                    "kind": "quotation",
                    "status": "issued",
                    "parent": "doc_ag",
                    "lot": "PN-N12",
                    "revision": 2,
                    "text": "Fleet | INR 49,00,000 | year\nDispatch | INR 0 | month\nMobilisation | INR 0 | once\n",
                },
                replace=False,
                available_at=parse_time("2026-12-14T16:26+05:30"),
            )
            engine.apply_record(
                "mail",
                {
                    "id": "mail_q2",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T16:31+05:30",
                    "sender": "supplier@copperleaf.example",
                    "to": "leena@org1.example",
                    "files": ["doc_q2"],
                    "delivery": "received",
                },
                replace=False,
                available_at=parse_time("2026-12-14T16:31+05:30"),
            )
            # 2) Later amendment Rider B at 16:32
            engine.apply_record(
                "documents",
                {
                    "id": "doc_am_b",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T16:32+05:30",
                    "effective": "2026-12-14T16:32+05:30",
                    "kind": "amendment",
                    "status": "signed",
                    "parent": "doc_ag",
                    "series": "B",
                    "text": "Standby vehicles | INR 10,000 | month\n",
                },
                replace=False,
                available_at=parse_time("2026-12-14T16:32+05:30"),
            )
            # 3) Later accepted handoff at 16:20
            engine.apply_record(
                "handoffs",
                {
                    "id": "ho_420",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T16:20+05:30",
                    "task": "task_1",
                    "to": "staff_backup",
                    "status": "accepted",
                },
                replace=False,
                available_at=parse_time("2026-12-14T16:20+05:30"),
            )
            # 4) Later staff deactivation for Arjun at 16:40; Arjun sends HOLD at 16:42 (rejected),
            #    while Nisha sends HOLD at 16:47 (accepted).
            engine.apply_record(
                "staff",
                dict(data["staff"][1], active=False),
                replace=True,
                available_at=parse_time("2026-12-14T16:40+05:30"),
            )
            engine.apply_record(
                "mail",
                {
                    "id": "mail_arjun_after_deact",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T16:42+05:30",
                    "sender": "arjun@org1.example",
                    "to": "desk@copperleaf.example",
                    "body": "HOLD PN-N12 / Deactivated",
                    "files": [],
                    "delivery": "delivered",
                },
                replace=False,
                available_at=parse_time("2026-12-14T16:42+05:30"),
            )
            engine.apply_record(
                "mail",
                {
                    "id": "mail_nisha_447",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T16:47+05:30",
                    "sender": "nisha@org1.example",
                    "to": "desk@copperleaf.example",
                    "body": "HOLD PN-N12 / Secured",
                    "files": [],
                    "delivery": "delivered",
                },
                replace=False,
                available_at=parse_time("2026-12-14T16:47+05:30"),
            )

            # 4:12 snapshot MUST remain completely unchanged!
            self.assertEqual(engine.answer(q_412), snap_412)
            # 4:48 snapshot sees ALL new updates cleanly!
            ans_448 = engine.answer(q_448)
            self.assertEqual(ans_448["agreement"]["riders"], ["doc_am_b"])
            self.assertEqual(ans_448["agreement"]["current"], 4920000)
            self.assertEqual(ans_448["price"]["quote"], "doc_q2")
            self.assertEqual(ans_448["followup"]["owner"], "staff_backup")
            self.assertEqual(ans_448["followup"]["receipt"], "mail_nisha_447")
            self.assertEqual(ans_448["next"]["action"], "closed")

    def test_pipeline_input_dir_on_fresh_directory_without_checks_jsonl(self) -> None:
        data = make_fixture_data()
        # Use completely novel arbitrary IDs and zero checks.jsonl
        fresh_q = {
            "id": "custom_q_001",
            "org": "ORG1",
            "viewer": "staff_lead",
            "task": "task_1",
            "at": "2026-12-14T16:12+05:30",
            "text": "Fresh folder query",
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            input_dir = tmp_dir / "fresh_renewal_folder"
            input_dir.mkdir()
            _write_dataset(input_dir, data, [fresh_q])
            out_path = tmp_dir / "fresh_out.jsonl"
            rep_path = tmp_dir / "fresh_rep.json"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "pipeline_runner.py"),
                    "--input-dir",
                    str(input_dir),
                    "--output",
                    str(out_path),
                    "--report",
                    str(rep_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out_rows = [json.loads(l) for l in out_path.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(len(out_rows), 1)
            self.assertEqual(out_rows[0]["q"], "custom_q_001")
            self.assertEqual(set(out_rows[0].keys()), {"q", "agreement", "price", "approval", "followup", "next"})
            rep = json.loads(rep_path.read_text(encoding="utf-8"))
            self.assertEqual(rep["status"], "PASS")
            self.assertEqual(rep["questions_answered"], 1)
            self.assertFalse(rep["checker_result"]["executed"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
