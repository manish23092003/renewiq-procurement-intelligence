"""Comprehensive FastAPI backend tests (RenewIQ Phase 3).

Covers all 20 required endpoints, security boundaries, evidence/timeline
consistency, incremental events, thread safety, and CLI parity.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

TESTS_ROOT = PROJECT_ROOT / "tests"
if str(TESTS_ROOT) not in sys.path:
    sys.path.insert(0, str(TESTS_ROOT))

from backend.app.config import ADMIN_DEMO_SCOPE_HEADER, ADMIN_DEMO_SCOPE_VALUE  # noqa: E402
from backend.app.registry import EngineRegistry  # noqa: E402
from backend.main import app, create_app  # noqa: E402
from renewal_solver import RenewalEngine, load_jsonl as baseline_load_jsonl  # noqa: E402
from renewal_solver_hardened import HardenedRenewalEngine  # noqa: E402
from test_renewal_hardened import make_fixture_data, make_question, write_fixture  # noqa: E402


def _write_temp_dataset(folder: Path, data: dict[str, list[dict]], questions: list[dict]) -> None:
    write_fixture(folder, data)
    with (folder / "questions.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for q in questions:
            fh.write(json.dumps(q) + "\n")


def _snapshot_dataset_hashes(folder: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for p in sorted(folder.glob("*.jsonl")):
        hashes[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashes


class BackendAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        pilot_folder = PROJECT_ROOT / "Renewal" / "data" / "1000" / "renewal"
        rollout_folder = PROJECT_ROOT / "Renewal" / "data" / "10000" / "renewal"

        pilot_baseline = RenewalEngine(pilot_folder)
        rollout_baseline = RenewalEngine(rollout_folder)

        cls.pilot_questions = {q["id"]: q for q in baseline_load_jsonl(pilot_folder, "questions")}
        cls.rollout_questions = {
            q["id"]: q for q in baseline_load_jsonl(rollout_folder, "questions")
        }
        cls.pilot_official = {
            q["id"]: pilot_baseline.answer(q) for q in cls.pilot_questions.values()
        }
        cls.rollout_official = {
            q["id"]: rollout_baseline.answer(q) for q in cls.rollout_questions.values()
        }

    def test_01_health_and_openapi_docs(self) -> None:
        fresh_app = create_app(EngineRegistry())
        local_client = TestClient(fresh_app)

        res = local_client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["ready"])
        self.assertEqual(body["loaded_datasets"], [])
        self.assertEqual(body["available_datasets"], ["pilot", "rollout"])

        # Swagger, ReDoc, and OpenAPI schema available
        self.assertEqual(local_client.get("/docs").status_code, 200)
        self.assertEqual(local_client.get("/redoc").status_code, 200)
        openapi_res = local_client.get("/openapi.json")
        self.assertEqual(openapi_res.status_code, 200)
        self.assertIn("/api/events", openapi_res.json()["paths"])

    def test_02_dataset_listing_actual_counts(self) -> None:
        res = self.client.get("/api/datasets")
        self.assertEqual(res.status_code, 200)
        datasets = {d["name"]: d for d in res.json()["datasets"]}
        self.assertEqual(set(datasets.keys()), {"pilot", "rollout"})
        self.assertEqual(datasets["pilot"]["question_count"], 121)
        self.assertEqual(datasets["pilot"]["record_counts"]["staff"], 1000)
        self.assertEqual(datasets["rollout"]["question_count"], 1201)
        self.assertEqual(datasets["rollout"]["record_counts"]["staff"], 10000)

    def test_03_pilot_summary_matches_official_outputs(self) -> None:
        # Unscoped summary access must fail closed for ordinary callers
        res_unscoped = self.client.get("/api/summary?dataset=pilot")
        self.assertEqual(res_unscoped.status_code, 403)
        self.assertEqual(res_unscoped.json()["code"], "ACCESS_DENIED")

        # Viewer-scoped ordinary user summary sees ONLY viewer xaa10b75e30fd's questions (11 of 121)
        res_v = self.client.get("/api/summary?dataset=pilot&org=TW&viewer=xaa10b75e30fd")
        self.assertEqual(res_v.status_code, 200)
        vbody = res_v.json()
        self.assertEqual(vbody["dataset"], "pilot")
        self.assertEqual(vbody["scope"], "viewer")
        self.assertEqual(vbody["org"], "TW")
        self.assertEqual(vbody["viewer"], "xaa10b75e30fd")
        self.assertEqual(vbody["total_questions"], 11)
        self.assertEqual(vbody["authorized_questions"], 11)
        self.assertEqual(vbody["unauthorized_or_unavailable"], 0)
        self.assertEqual(vbody["unique_authorized_tasks"], 2)

        # Operator demo summary requires explicit header boundary and matches full official totals
        self.assertEqual(self.client.get("/api/admin/summary?dataset=pilot").status_code, 403)
        res = self.client.get(
            "/api/admin/summary?dataset=pilot",
            headers={ADMIN_DEMO_SCOPE_HEADER: ADMIN_DEMO_SCOPE_VALUE},
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["dataset"], "pilot")
        self.assertEqual(body["scope"], "admin_demo_overview")
        self.assertEqual(body["total_questions"], 121)
        self.assertEqual(
            body["authorized_questions"] + body["unauthorized_or_unavailable"],
            121,
        )
        expected_states = {}
        expected_actions = {}
        for row in self.pilot_official.values():
            if row["agreement"] is not None:
                st = row["followup"]["state"]
                act = row["next"]["action"]
                expected_states[st] = expected_states.get(st, 0) + 1
                expected_actions[act] = expected_actions.get(act, 0) + 1
        self.assertEqual(body["reservation_states"], expected_states)
        self.assertEqual(body["next_actions"], expected_actions)

    def test_04_rollout_summary_matches_official_outputs(self) -> None:
        res_v = self.client.get("/api/summary?dataset=rollout&org=TW&viewer=xb1cbf3a989f9")
        self.assertEqual(res_v.status_code, 200)
        vbody = res_v.json()
        self.assertEqual(vbody["scope"], "viewer")
        self.assertEqual(vbody["total_questions"], 10)
        self.assertEqual(vbody["authorized_questions"], 10)

        res = self.client.get(
            "/api/admin/summary?dataset=rollout",
            headers={ADMIN_DEMO_SCOPE_HEADER: ADMIN_DEMO_SCOPE_VALUE},
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["dataset"], "rollout")
        self.assertEqual(body["scope"], "admin_demo_overview")
        self.assertEqual(body["total_questions"], 1201)
        self.assertEqual(
            body["authorized_questions"] + body["unauthorized_or_unavailable"],
            1201,
        )
        expected_actions = {}
        for row in self.rollout_official.values():
            if row["agreement"] is not None:
                act = row["next"]["action"]
                expected_actions[act] = expected_actions.get(act, 0) + 1
        self.assertEqual(body["next_actions"], expected_actions)

    def test_05_question_pagination_and_filtering(self) -> None:
        res1 = self.client.get("/api/questions?dataset=pilot&limit=10&offset=0")
        self.assertEqual(res1.status_code, 200)
        p1 = res1.json()
        self.assertEqual(p1["total"], 121)
        self.assertEqual(p1["limit"], 10)
        self.assertEqual(p1["offset"], 0)
        self.assertEqual(len(p1["items"]), 10)

        res2 = self.client.get("/api/questions?dataset=pilot&limit=10&offset=10")
        self.assertEqual(res2.status_code, 200)
        p2 = res2.json()
        self.assertEqual(len(p2["items"]), 10)
        self.assertNotEqual(
            {i["id"] for i in p1["items"]},
            {i["id"] for i in p2["items"]},
        )

        # Task filtering on Leena's opening task returns only authorized questions (6 of 7; 1 revoked viewer is hidden)
        res_task = self.client.get("/api/questions?dataset=pilot&task=x79d7179279ab")
        self.assertEqual(res_task.status_code, 200)
        pt = res_task.json()
        self.assertEqual(pt["total"], 6)
        self.assertTrue(all(item["task"] == "x79d7179279ab" and item["authorized"] for item in pt["items"]))

        # Invalid limit / offset bounds rejected cleanly
        self.assertEqual(self.client.get("/api/questions?dataset=pilot&limit=0").status_code, 422)
        self.assertEqual(self.client.get("/api/questions?dataset=pilot&limit=501").status_code, 422)
        self.assertEqual(self.client.get("/api/questions?dataset=pilot&offset=-1").status_code, 422)

    def test_06_invalid_dataset_rejection(self) -> None:
        for bad_ds in ("unknown", "../Renewal", "1000", "custom"):
            res = self.client.get(f"/api/summary?dataset={bad_ds}&org=TW&viewer=xaa10b75e30fd")
            self.assertEqual(res.status_code, 400)
            body = res.json()
            self.assertEqual(body["code"], "INVALID_DATASET")
            self.assertNotIn("Traceback", json.dumps(body))

    def test_07_missing_question_returns_404(self) -> None:
        for ep in (
            "/api/questions/nonexistent_q?dataset=pilot",
            "/api/questions/nonexistent_q/evidence?dataset=pilot",
            "/api/questions/nonexistent_q/timeline?dataset=pilot",
        ):
            res = self.client.get(ep)
            self.assertEqual(res.status_code, 404)
            self.assertEqual(res.json()["code"], "QUESTION_NOT_FOUND")

    def test_08_and_09_individual_answers_match_hardened_solver_and_five_groups(self) -> None:
        expected_groups = {"q", "agreement", "price", "approval", "followup", "next"}
        # Check representative pilot questions (opening, later closed, unauthorized)
        pilot_list = self.client.get("/api/questions?dataset=pilot&limit=200").json()["items"]
        unauth_q = next(i for i in pilot_list if not i["authorized"])
        sample_pilot_ids = ["x29e267e6f08b", unauth_q["id"], pilot_list[-1]["id"]]

        for qid in sample_pilot_ids:
            res = self.client.get(f"/api/questions/{qid}?dataset=pilot")
            self.assertEqual(res.status_code, 200)
            decision = res.json()["decision"]
            self.assertEqual(set(decision.keys()), expected_groups)
            self.assertEqual(decision, self.pilot_official[qid])

        # Check representative rollout question (opening case x3f117b2f2c07)
        res_r = self.client.get("/api/questions/x3f117b2f2c07?dataset=rollout")
        self.assertEqual(res_r.status_code, 200)
        decision_r = res_r.json()["decision"]
        self.assertEqual(set(decision_r.keys()), expected_groups)
        self.assertEqual(decision_r, self.rollout_official["x3f117b2f2c07"])

    def test_10_evidence_references_resolve_correctly(self) -> None:
        # Opening case at 16:12
        res = self.client.get("/api/questions/x29e267e6f08b/evidence?dataset=pilot")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["authorized"])
        by_id = {item["record_id"]: item for item in body["items"]}
        self.assertIn("xe0bab9171b00", by_id)  # agreement.source
        self.assertIn("xf193cf1f065f", by_id)  # agreement.riders
        self.assertIn("xd45d4a1e193d", by_id)  # price.quote
        self.assertIn("x644f190f879f", by_id)  # price.letter
        self.assertIn("xd08f8b22adbc", by_id)  # approval.policy
        self.assertIn("x31a1fa36f089", by_id)  # approval.finance
        self.assertIn("x89062471f7b3", by_id)  # approval.vp
        self.assertIn("xec21a9c1ba3a", by_id)  # approval.instruction
        self.assertIn("x414554e45b39", by_id)  # next.ledger

        # Closed question on same task at 16:48 also resolves handoff & reservation receipt
        task_qs = self.client.get("/api/questions?dataset=pilot&task=x79d7179279ab").json()["items"]
        closed_q = next(
            i for i in task_qs
            if i["decision_summary"] and i["decision_summary"]["action"] == "closed"
        )
        res_closed = self.client.get(f"/api/questions/{closed_q['id']}/evidence?dataset=pilot")
        self.assertEqual(res_closed.status_code, 200)
        closed_ids = {item["record_id"] for item in res_closed.json()["items"]}
        self.assertIn("x130512d1091d", closed_ids)  # accepted handoff
        self.assertIn("x1621e74b446a", closed_ids)  # delivered HOLD receipt

    def test_11_and_12_timeline_temporal_privacy_and_pune_progression(self) -> None:
        # P0: 4:12 snapshot timeline MUST contain zero future records (> 16:12)
        res_tl = self.client.get("/api/questions/x29e267e6f08b/timeline?dataset=pilot")
        self.assertEqual(res_tl.status_code, 200)
        items = res_tl.json()["items"]
        self.assertEqual(res_tl.json()["event_count"], len(items))
        self.assertGreater(len(items), 0)
        timestamps = [item["timestamp"] for item in items]
        self.assertEqual(timestamps, sorted(timestamps))
        self.assertTrue(all(ts <= "2026-12-14T16:12+05:30" for ts in timestamps))

        future_ids = {
            "x130512d1091d",  # 16:20 accepted handoff
            "x35ec18e5b3f6",  # 16:26 quote r3
            "x0ad7447ef945",  # 16:31 supplier email
            "xdbe476a463e2",  # 16:37 Finance sign-off
            "xeec63472343e",  # 16:42 VP sign-off
            "x1621e74b446a",  # 16:47 delivered HOLD
            "xaea2bfbc0ab2",  # 18:20 policy update
        }
        tl_ids_412 = {i["record_id"] for i in items}
        self.assertTrue(tl_ids_412.isdisjoint(future_ids))

        # Verify progressive visibility across all 6 official Pune snapshots
        pune_progression = [
            ("x29e267e6f08b", "2026-12-14T16:12+05:30", set(), future_ids),
            ("x954aca84c401", "2026-12-14T16:24+05:30", {"x130512d1091d"}, {"x35ec18e5b3f6", "x1621e74b446a", "xaea2bfbc0ab2"}),
            ("x95059ed16e61", "2026-12-14T16:36+05:30", {"x130512d1091d", "x35ec18e5b3f6", "x0ad7447ef945"}, {"xdbe476a463e2", "x1621e74b446a", "xaea2bfbc0ab2"}),
            ("x6f6af0e1c895", "2026-12-14T16:43+05:30", {"xdbe476a463e2", "xeec63472343e"}, {"x1621e74b446a", "xaea2bfbc0ab2"}),
            ("x708fb3f590a1", "2026-12-14T16:48+05:30", {"x1621e74b446a"}, {"xaea2bfbc0ab2"}),
            ("xf9f40e08dd4f", "2026-12-14T17:01+05:30", {"x1621e74b446a"}, {"xaea2bfbc0ab2"}),
        ]
        for qid, q_at, must_have, must_exclude in pune_progression:
            r = self.client.get(f"/api/questions/{qid}/timeline?dataset=pilot")
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertTrue(all(it["timestamp"] <= q_at for it in body["items"]))
            seen_ids = {it["record_id"] for it in body["items"]}
            self.assertTrue(must_have.issubset(seen_ids), msg=f"{qid} missing {must_have - seen_ids}")
            self.assertTrue(must_exclude.isdisjoint(seen_ids), msg=f"{qid} leaked {must_exclude & seen_ids}")

        # Historical decision and evidence at 16:12 remain unaffected by future records
        dec = self.client.get("/api/questions/x29e267e6f08b?dataset=pilot").json()["decision"]
        self.assertIsNone(dec["followup"]["receipt"])
        self.assertEqual(dec["next"]["action"], "request_hold")
        ev_ids = {
            item["record_id"]
            for item in self.client.get("/api/questions/x29e267e6f08b/evidence?dataset=pilot").json()["items"]
        }
        self.assertTrue(ev_ids.isdisjoint(future_ids))

    def test_13_unauthorized_privacy_across_endpoints(self) -> None:
        pilot_list = self.client.get("/api/questions?dataset=pilot&limit=200").json()["items"]
        unauth_q = next(i for i in pilot_list if not i["authorized"])

        # Listing must not leak task ID, text, or decision_summary for unauthorized questions
        self.assertIsNone(unauth_q["task"])
        self.assertIsNone(unauth_q["text"])
        self.assertIsNone(unauth_q["decision_summary"])

        res_detail = self.client.get(f"/api/questions/{unauth_q['id']}?dataset=pilot")
        self.assertEqual(res_detail.status_code, 200)
        detail = res_detail.json()
        self.assertFalse(detail["authorized"])
        self.assertIsNone(detail["question"]["task"])
        self.assertIsNone(detail["question"]["text"])
        self.assertIsNone(detail["decision"]["agreement"])

        for suffix in ("evidence", "timeline", "explain", "draft"):
            res = self.client.get(f"/api/questions/{unauth_q['id']}/{suffix}?dataset=pilot")
            self.assertEqual(res.status_code, 403, msg=suffix)
            self.assertEqual(res.json()["code"], "ACCESS_DENIED")

        # Summary must fail closed without org/viewer, reject unknown viewers, and isolate rooms
        self.assertEqual(self.client.get("/api/summary?dataset=pilot").status_code, 403)
        self.assertEqual(self.client.get("/api/summary?dataset=pilot&org=TW&viewer=unknown_user").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/summary?dataset=pilot").status_code, 403)
        summary = self.client.get("/api/summary?dataset=pilot&org=TW&viewer=xd4b1e9992de2").json()
        self.assertNotIn("unique_tasks_total", summary)
        self.assertEqual(summary["total_questions"], 10)
        self.assertEqual(summary["authorized_questions"], 7)
        self.assertEqual(summary["unauthorized_or_unavailable"], 3)

    def test_14_15_16_17_incremental_events_lifecycle_on_isolated_registry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ds_dir = Path(tmp) / "pilot_iso"
            ds_dir.mkdir()
            data = make_fixture_data()
            q_early = dict(make_question(at="2026-12-14T15:00+05:30"), id="q_early")
            q_late = dict(make_question(at="2026-12-14T16:12+05:30"), id="q_late")
            _write_temp_dataset(ds_dir, data, [q_early, q_late])

            iso_registry = EngineRegistry(
                dataset_paths={"pilot": ds_dir},
                dataset_sizes={"pilot": "1000"},
            )
            iso_client = TestClient(create_app(iso_registry))

            # 14. Valid incremental event (delivered HOLD at 15:20)
            ev_hold = {
                "schema_version": "1.0",
                "event_id": "ev_hold_1",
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
                    "body": "HOLD PN-N12 / Confirmed",
                    "files": [],
                    "delivery": "delivered",
                },
            }
            res_ok = iso_client.post("/api/events?dataset=pilot", json=ev_hold)
            self.assertEqual(res_ok.status_code, 200)
            ev_body = res_ok.json()
            self.assertEqual(ev_body["status"], "accepted")
            self.assertFalse(ev_body["duplicate_replay"])
            self.assertEqual(ev_body["changed_question_ids"], ["q_late"])

            # 16. Duplicate event replay
            ev_dup = dict(ev_hold, event_id="ev_hold_dup", sequence=2)
            res_dup = iso_client.post("/api/events?dataset=pilot", json=ev_dup)
            self.assertEqual(res_dup.status_code, 200)
            self.assertTrue(res_dup.json()["duplicate_replay"])
            self.assertEqual(res_dup.json()["changed_question_ids"], [])

            # 17. API responses after event match freshly built HardenedRenewalEngine
            ans_early = iso_client.get("/api/questions/q_early?dataset=pilot").json()["decision"]
            ans_late = iso_client.get("/api/questions/q_late?dataset=pilot").json()["decision"]
            self.assertIsNone(ans_early["followup"]["receipt"])
            self.assertEqual(ans_late["followup"]["receipt"], "mail_hold_ev")
            self.assertEqual(ans_late["next"]["action"], "closed")

            summary_after = iso_client.get("/api/summary?dataset=pilot&org=ORG1&viewer=staff_lead").json()
            self.assertEqual(summary_after["next_actions"]["closed"], 1)
            self.assertEqual(summary_after["next_actions"]["request_hold"], 1)

            # 15. Invalid event rejections leave engine uncorrupted
            bad_events = [
                # Replace disallowed on historical table 'mail' and 'documents'
                {
                    "schema_version": "1.0",
                    "sequence": 3,
                    "emitted_at": "2026-12-14T15:25+05:30",
                    "table": "mail",
                    "operation": "replace",
                    "record": dict(ev_hold["record"], body="tamper"),
                },
                # Replace disallowed on 'tasks' without explicit emitted_at
                {
                    "schema_version": "1.0",
                    "sequence": 3,
                    "table": "tasks",
                    "operation": "replace",
                    "record": dict(data["tasks"][0], due="2026-12-14T16:00+05:30"),
                },
                # Out-of-order sequence
                {
                    "schema_version": "1.0",
                    "sequence": 1,
                    "table": "chat",
                    "operation": "insert",
                    "record": {
                        "id": "ch_bad_seq",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T15:30+05:30",
                        "writer": "staff_vp",
                        "link": "task_1",
                        "text": "Pause supplier contact.",
                    },
                },
                # Invalid ISO timestamp
                {
                    "schema_version": "1.0",
                    "sequence": 4,
                    "table": "mail",
                    "operation": "insert",
                    "record": {
                        "id": "mail_bad_ts",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "bad-timestamp",
                        "delivery": "delivered",
                    },
                },
            ]
            for bad_ev in bad_events:
                res_bad = iso_client.post("/api/events?dataset=pilot", json=bad_ev)
                self.assertEqual(res_bad.status_code, 422)
                self.assertEqual(res_bad.json()["code"], "EVENT_REJECTED")

            # Verify engine answers remained completely unchanged after rejections
            self.assertEqual(
                iso_client.get("/api/questions/q_late?dataset=pilot").json()["decision"],
                ans_late,
            )

            # Compare against fresh engine rebuilt from equivalent complete dataset
            full_data = copy.deepcopy(data)
            full_data["mail"].append(ev_hold["record"])
            rebuild_dir = Path(tmp) / "rebuild"
            rebuild_dir.mkdir()
            _write_temp_dataset(rebuild_dir, full_data, [q_early, q_late])
            fresh_engine = HardenedRenewalEngine(rebuild_dir)
            self.assertEqual(ans_early, fresh_engine.answer(q_early))
            self.assertEqual(ans_late, fresh_engine.answer(q_late))

    def test_18_concurrent_query_and_update_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ds_dir = Path(tmp) / "conc_ds"
            ds_dir.mkdir()
            data = make_fixture_data()
            q = make_question(at="2026-12-14T16:12+05:30")
            _write_temp_dataset(ds_dir, data, [q])

            iso_registry = EngineRegistry(
                dataset_paths={"pilot": ds_dir},
                dataset_sizes={"pilot": "1000"},
            )
            iso_client = TestClient(create_app(iso_registry))

            def reader_task(idx: int) -> dict:
                r1 = iso_client.get("/api/questions/q_test?dataset=pilot")
                r2 = iso_client.get("/api/summary?dataset=pilot&org=ORG1&viewer=staff_lead")
                r3 = iso_client.get("/api/questions/q_test/evidence?dataset=pilot")
                r4 = iso_client.get("/api/questions/q_test/timeline?dataset=pilot")
                assert r1.status_code == 200
                assert r2.status_code == 200
                assert r3.status_code == 200
                assert r4.status_code == 200
                return r1.json()["decision"]

            def writer_task(idx: int) -> int:
                ev = {
                    "schema_version": "1.0",
                    "event_id": f"ev_c_{idx}",
                    "table": "signoffs",
                    "operation": "insert",
                    "record": {
                        "id": f"so_c_{idx}",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": f"2026-12-14T15:{10 + idx:02d}+05:30",
                        "quote": "doc_q1",
                        "by": "staff_fin",
                        "decision": "cleared",
                    },
                }
                resp = iso_client.post("/api/events?dataset=pilot", json=ev)
                assert resp.status_code == 200
                return resp.status_code

            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = []
                for i in range(20):
                    futures.append(pool.submit(reader_task, i))
                    if i < 10:
                        futures.append(pool.submit(writer_task, i))
                for fut in futures:
                    fut.result()

            final_dec = iso_client.get("/api/questions/q_test?dataset=pilot").json()["decision"]
            self.assertEqual(final_dec["approval"]["finance"], "so_c_9")

    def test_19_and_20_official_files_unmodified_and_cors_allowlist(self) -> None:
        pilot_dir = PROJECT_ROOT / "Renewal" / "data" / "1000" / "renewal"
        rollout_dir = PROJECT_ROOT / "Renewal" / "data" / "10000" / "renewal"
        before_pilot = _snapshot_dataset_hashes(pilot_dir)
        before_rollout = _snapshot_dataset_hashes(rollout_dir)

        # Exercise multiple read endpoints against official datasets
        self.assertEqual(self.client.get("/api/summary?dataset=pilot&org=TW&viewer=xaa10b75e30fd").status_code, 200)
        self.assertEqual(self.client.get("/api/summary?dataset=rollout&org=TW&viewer=xb1cbf3a989f9").status_code, 200)

        # CORS allows localhost dev origin, excludes arbitrary external origin
        res_ok_cors = self.client.get(
            "/api/health", headers={"Origin": "http://localhost:5173"}
        )
        self.assertEqual(
            res_ok_cors.headers.get("access-control-allow-origin"),
            "http://localhost:5173",
        )
        res_bad_cors = self.client.get(
            "/api/health", headers={"Origin": "https://untrusted.example"}
        )
        self.assertIsNone(res_bad_cors.headers.get("access-control-allow-origin"))

        # Preflight allows X-RenewIQ-Admin-Scope header from localhost dev origin
        res_preflight = self.client.options(
            "/api/admin/viewers",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": ADMIN_DEMO_SCOPE_HEADER,
            },
        )
        self.assertEqual(res_preflight.status_code, 200)
        self.assertIn(
            ADMIN_DEMO_SCOPE_HEADER.lower(),
            (res_preflight.headers.get("access-control-allow-headers") or "").lower(),
        )

        # Confirm zero mutations to official JSONL datasets
        self.assertEqual(before_pilot, _snapshot_dataset_hashes(pilot_dir))
        self.assertEqual(before_rollout, _snapshot_dataset_hashes(rollout_dir))

    def test_21_explainability_effective_date_and_rejection_reasons(self) -> None:
        res = self.client.get("/api/questions/x29e267e6f08b/explain?dataset=pilot")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["authorized"])
        claims_by_group = {c["group"]: c for c in body["claims"]}

        # Rider F (xe6e09bfb391c): recorded Dec 13, effective Jan 1 2027 -> rejected NOT_YET_EFFECTIVE
        ag_rej = {r["record_id"]: r for r in claims_by_group["agreement"]["rejected_candidates"]}
        self.assertIn("xe6e09bfb391c", ag_rej)
        self.assertEqual(ag_rej["xe6e09bfb391c"]["reason_code"], "NOT_YET_EFFECTIVE")
        self.assertFalse(ag_rej["xe6e09bfb391c"]["is_effective_at_question"])
        self.assertTrue(ag_rej["xe6e09bfb391c"]["effective_at"].startswith("2027-01-01"))

        # Timeline also exposes Rider F's effective vs recorded timestamp without applying it
        tl = self.client.get("/api/questions/x29e267e6f08b/timeline?dataset=pilot").json()
        rider_f_tl = next(i for i in tl["items"] if i["record_id"] == "xe6e09bfb391c")
        self.assertFalse(rider_f_tl["is_effective_at_question"])
        self.assertTrue(rider_f_tl["recorded_at"].startswith("2026-12-13"))
        self.assertTrue(rider_f_tl["effective_at"].startswith("2027-01-01"))

        # Wrong supplier identity x28727182cf36
        pr_rej = {r["record_id"]: r for r in claims_by_group["price"]["rejected_candidates"]}
        self.assertEqual(pr_rej["x28727182cf36"]["reason_code"], "WRONG_SUPPLIER_SENDER")

        # All five opening-case invalid reservation emails carry exact reason codes
        fu_rej = {r["record_id"]: r for r in claims_by_group["followup"]["rejected_candidates"]}
        self.assertEqual(fu_rej["x79b73aca416f"]["reason_code"], "MISSING_HOLD_PREFIX")
        self.assertEqual(fu_rej["xf95fe0476911"]["reason_code"], "WRONG_LOT_IN_HOLD")
        self.assertEqual(fu_rej["x5b4e22c39057"]["reason_code"], "WRONG_BOOKING_DESK")
        self.assertEqual(fu_rej["x4c1a9cfbfebc"]["reason_code"], "UNAUTHORIZED_RESERVATION_SENDER")
        self.assertEqual(fu_rej["xae6c6cc6e6b2"]["reason_code"], "MAIL_NOT_DELIVERED_BOUNCED")
        self.assertEqual(fu_rej["x1a9f7e83fac9"]["reason_code"], "MAIL_NOT_DELIVERED_DRAFT")

    def test_22_safe_action_drafts_and_reminder_logic(self) -> None:
        # 1) request_hold at 4:12 -> capacity-only supplier draft with NO pricing/limits
        d_hold = self.client.get("/api/questions/x29e267e6f08b/draft?dataset=pilot")
        self.assertEqual(d_hold.status_code, 200)
        j_hold = d_hold.json()
        self.assertEqual(j_hold["action"], "request_hold")
        self.assertTrue(j_hold["requires_human_review"])
        self.assertFalse(j_hold["side_effects_executed"])
        sd = j_hold["supplier_draft"]
        self.assertIsNotNone(sd)
        self.assertEqual(sd["to"], "pune.nights@copperleaf.example")
        self.assertTrue(sd["body"].startswith("HOLD PN-N12 / "))
        for secret_token in ("5808000", "5928000", "5,808,000", "58,08,000", "1000", "600", "5800000", "year_one", "max_bps"):
            self.assertNotIn(secret_token, sd["body"].lower())
        self.assertEqual(j_hold["internal_reminder"]["action"], "keep")
        self.assertEqual(j_hold["internal_reminder"]["ring"], "2026-12-14T15:15+05:30")

        # 2) pause_contact, review_price, closed, escalate -> ZERO supplier draft
        items = self.client.get("/api/questions?dataset=pilot&limit=200").json()["items"]
        seen_actions = set()
        for it in items:
            if not it["authorized"] or not it["decision_summary"]:
                continue
            act = it["decision_summary"]["action"]
            if act in ("pause_contact", "review_price", "closed", "escalate") and act not in seen_actions:
                seen_actions.add(act)
                dr = self.client.get(f"/api/questions/{it['id']}/draft?dataset=pilot").json()
                self.assertEqual(dr["action"], act)
                self.assertIsNone(dr["supplier_draft"], msg=f"{act} must not generate supplier draft")
                self.assertTrue(dr["requires_human_review"])
                self.assertFalse(dr["side_effects_executed"])
                dec = self.client.get(f"/api/questions/{it['id']}?dataset=pilot").json()["decision"]
                self.assertEqual(dr["internal_reminder"]["action"], dec["next"]["reminder"])
                self.assertEqual(dr["internal_reminder"]["ring"], dec["next"]["ring"])
        self.assertEqual(seen_actions, {"pause_contact", "review_price", "closed", "escalate"})

    def test_23_utf8_content_type_and_curly_apostrophe_preserved(self) -> None:
        res = self.client.get("/api/questions/x29e267e6f08b/timeline?dataset=pilot")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("content-type"), "application/json; charset=utf-8")
        raw_text = res.content.decode("utf-8")
        self.assertNotIn("Iâll", raw_text)
        body = res.json()
        arjun_chat = next(i for i in body["items"] if i["record_id"] == "x739c3b5e4ac7")
        self.assertIn("I\u2019ll", arjun_chat["description"])

    def test_24_historical_preservation_backdated_and_temporal_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ds_dir = Path(tmp) / "iso_hist"
            ds_dir.mkdir()
            data = make_fixture_data()
            data["reminders"].append(
                {
                    "id": "rem_open",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T15:02+05:30",
                    "task": "task_1",
                    "owner": "staff_buyer",
                    "due": "2026-12-14T15:15+05:30",
                    "status": "open",
                }
            )
            q_412 = dict(make_question(at="2026-12-14T16:12+05:30"), id="q_412")
            q_448 = dict(make_question(at="2026-12-14T16:48+05:30"), id="q_448")
            q_455 = dict(make_question(at="2026-12-14T16:55+05:30"), id="q_455")
            _write_temp_dataset(ds_dir, data, [q_412, q_448, q_455])

            iso_client = TestClient(
                create_app(EngineRegistry({"pilot": ds_dir}, {"pilot": "1000"}))
            )
            before_412 = iso_client.get("/api/questions/q_412?dataset=pilot").json()["decision"]
            self.assertEqual(before_412["next"]["ledger"], "rem_open")
            self.assertEqual(before_412["next"]["reminder"], "keep")

            # 1) Later reminder closure at 16:48
            res1 = iso_client.post(
                "/api/events?dataset=pilot",
                json={
                    "schema_version": "1.0",
                    "sequence": 1,
                    "emitted_at": "2026-12-14T16:48+05:30",
                    "table": "reminders",
                    "operation": "insert",
                    "record": {
                        "id": "rem_closed_448",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T16:48+05:30",
                        "task": "task_1",
                        "owner": "staff_buyer",
                        "due": "2026-12-14T15:15+05:30",
                        "status": "closed",
                    },
                },
            )
            self.assertEqual(res1.status_code, 200)
            self.assertEqual(iso_client.get("/api/questions/q_412?dataset=pilot").json()["decision"], before_412)
            self.assertEqual(iso_client.get("/api/questions/q_448?dataset=pilot").json()["decision"]["next"]["ledger"], "rem_closed_448")

            # 2) Late-arriving backdated event (emitted_at=16:50, record.at=16:05) must NOT leak into 16:12 or 16:48
            res2 = iso_client.post(
                "/api/events?dataset=pilot",
                json={
                    "schema_version": "1.0",
                    "sequence": 2,
                    "emitted_at": "2026-12-14T16:50+05:30",
                    "table": "mail",
                    "operation": "insert",
                    "record": {
                        "id": "mail_backdated",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T16:05+05:30",
                        "sender": "arjun@org1.example",
                        "to": "desk@copperleaf.example",
                        "body": "HOLD PN-N12 / Late ingested",
                        "files": [],
                        "delivery": "delivered",
                    },
                },
            )
            self.assertEqual(res2.status_code, 200)
            self.assertIsNone(iso_client.get("/api/questions/q_412?dataset=pilot").json()["decision"]["followup"]["receipt"])
            self.assertIsNone(iso_client.get("/api/questions/q_448?dataset=pilot").json()["decision"]["followup"]["receipt"])
            self.assertEqual(iso_client.get("/api/questions/q_455?dataset=pilot").json()["decision"]["followup"]["receipt"], "mail_backdated")

            # 3) Temporal staff deactivation at 16:52 preserves earlier 16:05 email validity at 16:55
            res3 = iso_client.post(
                "/api/events?dataset=pilot",
                json={
                    "schema_version": "1.0",
                    "sequence": 3,
                    "emitted_at": "2026-12-14T16:52+05:30",
                    "table": "staff",
                    "operation": "replace",
                    "record": dict(data["staff"][1], active=False),
                },
            )
            self.assertEqual(res3.status_code, 200)
            self.assertEqual(iso_client.get("/api/questions/q_455?dataset=pilot").json()["decision"]["followup"]["receipt"], "mail_backdated")

    def test_25_historical_staff_identity_on_timeline_and_draft(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ds_dir = Path(tmp) / "iso_staff_hist"
            ds_dir.mkdir()
            data = make_fixture_data()
            # Give employee initial identity: Name A, role buyer
            data["staff"][1] = {
                "id": "staff_buyer",
                "org": "ORG1",
                "name": "Arjun Initial",
                "email": "arjun@org1.example",
                "role": "buyer",
                "active": True,
            }
            data["chat"].append(
                {
                    "id": "ch_early",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T15:20+05:30",
                    "writer": "staff_buyer",
                    "link": "task_1",
                    "text": "Initial vendor check",
                }
            )
            q_early = dict(make_question(at="2026-12-14T16:12+05:30"), id="q_early")
            q_late = dict(make_question(at="2026-12-14T16:50+05:30"), id="q_late")
            _write_temp_dataset(ds_dir, data, [q_early, q_late])

            iso_client = TestClient(
                create_app(EngineRegistry({"pilot": ds_dir}, {"pilot": "1000"}))
            )

            # Before update: earlier timeline & draft reflect Name A (buyer)
            tl_before = iso_client.get("/api/questions/q_early/timeline?dataset=pilot").json()
            before_text = json.dumps(tl_before)
            self.assertIn("Arjun Initial (buyer)", before_text)

            # Later employee update at 16:40 changing name and role, plus a 16:45 follow-up event
            res_emp = iso_client.post(
                "/api/events?dataset=pilot",
                json={
                    "schema_version": "1.0",
                    "sequence": 1,
                    "emitted_at": "2026-12-14T16:40+05:30",
                    "table": "staff",
                    "operation": "replace",
                    "record": {
                        "id": "staff_buyer",
                        "org": "ORG1",
                        "name": "Arjun Promoted",
                        "email": "arjun@org1.example",
                        "role": "lead",
                        "active": True,
                    },
                },
            )
            self.assertEqual(res_emp.status_code, 200)
            res_chat = iso_client.post(
                "/api/events?dataset=pilot",
                json={
                    "schema_version": "1.0",
                    "sequence": 2,
                    "emitted_at": "2026-12-14T16:45+05:30",
                    "table": "chat",
                    "operation": "insert",
                    "record": {
                        "id": "ch_late",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T16:45+05:30",
                        "writer": "staff_buyer",
                        "link": "task_1",
                        "text": "Post-promotion update",
                    },
                },
            )
            self.assertEqual(res_chat.status_code, 200)

            # Earlier 16:12 timeline & draft MUST still show old identity and ZERO future details
            tl_early = iso_client.get("/api/questions/q_early/timeline?dataset=pilot").json()
            tl_early_dump = json.dumps(tl_early)
            self.assertIn("Arjun Initial (buyer)", tl_early_dump)
            self.assertNotIn("Arjun Promoted", tl_early_dump)
            draft_early = iso_client.get("/api/questions/q_early/draft?dataset=pilot").json()
            self.assertIn("Arjun Initial (buyer)", draft_early["internal_note"])
            self.assertNotIn("Arjun Promoted", json.dumps(draft_early))

            # Later 16:50 timeline shows old identity at historical event timestamps AND new identity at 16:45
            tl_late = iso_client.get("/api/questions/q_late/timeline?dataset=pilot").json()
            by_id = {item["record_id"]: item for item in tl_late["items"]}
            self.assertIn("Arjun Initial (buyer)", by_id["task_1"]["description"])
            self.assertIn("Arjun Initial (buyer)", by_id["ch_early"]["description"])
            self.assertIn("Arjun Promoted (lead)", by_id["ch_late"]["description"])
            draft_late = iso_client.get("/api/questions/q_late/draft?dataset=pilot").json()
            self.assertIn("Arjun Promoted (lead)", draft_late["internal_note"])

    def test_26_summary_cross_room_and_cross_org_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ds_dir = Path(tmp) / "iso_summary_auth"
            ds_dir.mkdir()
            data = make_fixture_data()
            # ORG1 / room_1: staff_alice (request_hold, within policy or missing policy check cleanly)
            # Add a second room ORG1 / room_2 for staff_bob ONLY (with VP pause + over_limit)
            # Add staff_no_access in ORG1 with zero room grants
            # Add ORG2 / room_x for staff_carol ONLY
            data["staff"].extend(
                [
                    {
                        "id": "staff_bob",
                        "org": "ORG1",
                        "name": "Bob",
                        "email": "bob@org1.example",
                        "role": "buyer",
                        "active": True,
                    },
                    {
                        "id": "staff_no_access",
                        "org": "ORG1",
                        "name": "Outsider",
                        "email": "out@org1.example",
                        "role": "buyer",
                        "active": True,
                    },
                    {
                        "id": "staff_carol",
                        "org": "ORG2",
                        "name": "Carol",
                        "email": "carol@org2.example",
                        "role": "lead",
                        "active": True,
                    },
                    {
                        "id": "staff_vp2",
                        "org": "ORG2",
                        "name": "VP2",
                        "email": "vp2@org2.example",
                        "role": "vp",
                        "active": True,
                    },
                    {
                        "id": "staff_fin2",
                        "org": "ORG2",
                        "name": "Fin2",
                        "email": "fin2@org2.example",
                        "role": "finance",
                        "active": True,
                    },
                ]
            )
            data["access"].extend(
                [
                    {
                        "id": "acc_bob_r2",
                        "org": "ORG1",
                        "room": "room_2",
                        "at": "2026-12-10T10:00+05:30",
                        "viewer": "staff_bob",
                        "state": "grant",
                    },
                    {
                        "id": "acc_carol_rx",
                        "org": "ORG2",
                        "room": "room_x",
                        "at": "2026-12-10T10:00+05:30",
                        "viewer": "staff_carol",
                        "state": "grant",
                    },
                ]
            )
            data["tasks"].extend(
                [
                    {
                        "id": "task_r2",
                        "org": "ORG1",
                        "room": "room_2",
                        "at": "2026-12-14T14:00+05:30",
                        "title": "Secret Room 2",
                        "owner": "staff_bob",
                        "due": "2026-12-14T15:30+05:30",
                        "source": "doc_ag_r2",
                    },
                    {
                        "id": "task_rx",
                        "org": "ORG2",
                        "room": "room_x",
                        "at": "2026-12-14T14:00+05:30",
                        "title": "ORG2 Task",
                        "owner": "staff_carol",
                        "due": "2026-12-14T15:30+05:30",
                        "source": "doc_ag_rx",
                    },
                ]
            )
            data["documents"].extend(
                [
                    {
                        "id": "doc_ag_r2",
                        "org": "ORG1",
                        "room": "room_2",
                        "at": "2026-12-10T10:00+05:30",
                        "effective": "2026-12-10T10:00+05:30",
                        "kind": "agreement",
                        "status": "signed",
                        "text": (
                            "Schedule PN-R2.\n"
                            "Fleet | INR 20,00,000 | year\n"
                            "Only offers from sup2@vendor.example count.\n"
                            "Write to desk2@vendor.example before 2026-12-14T17:00+05:30 to keep 10 buses."
                        ),
                    },
                    {
                        "id": "doc_q_r2",
                        "org": "ORG1",
                        "room": "room_2",
                        "at": "2026-12-14T15:00+05:30",
                        "effective": "2026-12-14T15:00+05:30",
                        "kind": "quotation",
                        "status": "issued",
                        "parent": "doc_ag_r2",
                        "lot": "PN-R2",
                        "revision": 1,
                        "text": "Fleet | INR 21,00,000 | year\nDispatch | INR 0 | month\nMobilisation | INR 0 | once\n",
                    },
                    {
                        "id": "doc_ag_rx",
                        "org": "ORG2",
                        "room": "room_x",
                        "at": "2026-12-10T10:00+05:30",
                        "effective": "2026-12-10T10:00+05:30",
                        "kind": "agreement",
                        "status": "signed",
                        "text": (
                            "Schedule OR-X1.\n"
                            "Fleet | INR 10,00,000 | year\n"
                            "Only offers from sup3@vendor.example count.\n"
                            "Write to desk3@vendor.example before 2026-12-14T16:00+05:30 to keep 5 buses."
                        ),
                    },
                ]
            )
            data["mail"].append(
                {
                    "id": "mail_q_r2",
                    "org": "ORG1",
                    "room": "room_2",
                    "at": "2026-12-14T15:05+05:30",
                    "sender": "sup2@vendor.example",
                    "to": "bob@org1.example",
                    "files": ["doc_q_r2"],
                    "delivery": "received",
                }
            )
            data["policy"].extend(
                [
                    {
                        "id": "pol_r2",
                        "org": "ORG1",
                        "room": "room_2",
                        "at": "2026-12-10T10:05+05:30",
                        "vp": "staff_vp",
                        "finance": "staff_fin",
                        "max_bps": 600,
                        "year_one_limit": 3000000,
                    },
                    {
                        "id": "pol_rx",
                        "org": "ORG2",
                        "room": "room_x",
                        "at": "2026-12-10T10:05+05:30",
                        "vp": "staff_vp2",
                        "finance": "staff_fin2",
                        "max_bps": 500,
                        "year_one_limit": 1200000,
                    },
                ]
            )
            data["chat"].append(
                {
                    "id": "chat_pause_r2",
                    "org": "ORG1",
                    "room": "room_2",
                    "at": "2026-12-14T15:20+05:30",
                    "writer": "staff_vp",
                    "link": "task_r2",
                    "text": "Pause supplier contact until further notice.",
                }
            )
            questions = [
                make_question(viewer="staff_lead", at="2026-12-14T16:12+05:30"),
                # staff_lead also tries probing room_2 without access
                {
                    "id": "q_lead_probe_r2",
                    "org": "ORG1",
                    "viewer": "staff_lead",
                    "task": "task_r2",
                    "at": "2026-12-14T16:12+05:30",
                    "text": "Unauthorized probe",
                },
                {
                    "id": "q_bob_r2",
                    "org": "ORG1",
                    "viewer": "staff_bob",
                    "task": "task_r2",
                    "at": "2026-12-14T16:12+05:30",
                    "text": "Room 2 status",
                },
                {
                    "id": "q_carol_rx",
                    "org": "ORG2",
                    "viewer": "staff_carol",
                    "task": "task_rx",
                    "at": "2026-12-14T16:12+05:30",
                    "text": "ORG2 status",
                },
            ]
            _write_temp_dataset(ds_dir, data, questions)

            iso_client = TestClient(
                create_app(EngineRegistry({"pilot": ds_dir}, {"pilot": "1000"}))
            )

            # 1) Unscoped / cross-org / nonexistent callers fail closed (403)
            self.assertEqual(iso_client.get("/api/summary?dataset=pilot").status_code, 403)
            self.assertEqual(iso_client.get("/api/summary?dataset=pilot&org=ORG1&viewer=staff_carol").status_code, 403)
            self.assertEqual(iso_client.get("/api/summary?dataset=pilot&org=ORG2&viewer=staff_lead").status_code, 403)

            # 2) staff_lead (room_1 only): sees ONLY task_1; probing room_2 gives 0 business details from room_2 or ORG2
            s_lead = iso_client.get("/api/summary?dataset=pilot&org=ORG1&viewer=staff_lead").json()
            self.assertEqual(s_lead["total_questions"], 2)
            self.assertEqual(s_lead["authorized_questions"], 1)
            self.assertEqual(s_lead["unauthorized_or_unavailable"], 1)
            self.assertEqual(s_lead["unique_authorized_tasks"], 1)
            self.assertEqual(s_lead["next_actions"], {"request_hold": 1})
            self.assertEqual(s_lead["financial_risk_distribution"], {"over_limit": 1})

            # 3) staff_bob (room_2 only): sees ONLY within_limit & pause_contact; zero room_1 or ORG2 disclosure
            s_bob = iso_client.get("/api/summary?dataset=pilot&org=ORG1&viewer=staff_bob").json()
            self.assertEqual(s_bob["total_questions"], 1)
            self.assertEqual(s_bob["authorized_questions"], 1)
            self.assertEqual(s_bob["unique_authorized_tasks"], 1)
            self.assertEqual(s_bob["approval_statuses"], {"vp_paused": 1})
            self.assertEqual(s_bob["next_actions"], {"pause_contact": 1})
            self.assertEqual(s_bob["financial_risk_distribution"], {"within_limit": 1})

            # 4) staff_no_access (no rooms granted): all zeros, zero hidden room/org disclosure
            s_none = iso_client.get("/api/summary?dataset=pilot&org=ORG1&viewer=staff_no_access").json()
            self.assertEqual(s_none["total_questions"], 0)
            self.assertEqual(s_none["authorized_questions"], 0)
            self.assertEqual(s_none["unique_authorized_tasks"], 0)
            self.assertEqual(s_none["next_actions"], {})
            self.assertEqual(s_none["financial_risk_distribution"], {})

            # 5) ORG2 staff_carol: isolated to ORG2 escalate task
            s_carol = iso_client.get("/api/summary?dataset=pilot&org=ORG2&viewer=staff_carol").json()
            self.assertEqual(s_carol["total_questions"], 1)
            self.assertEqual(s_carol["authorized_questions"], 1)
            self.assertEqual(s_carol["next_actions"], {"escalate": 1})

            # 6) Explicit admin endpoint boundary
            self.assertEqual(iso_client.get("/api/admin/summary?dataset=pilot").status_code, 403)
            self.assertEqual(
                iso_client.get(
                    "/api/admin/summary?dataset=pilot",
                    headers={ADMIN_DEMO_SCOPE_HEADER: "wrong"},
                ).status_code,
                403,
            )
            s_admin = iso_client.get(
                "/api/admin/summary?dataset=pilot",
                headers={ADMIN_DEMO_SCOPE_HEADER: ADMIN_DEMO_SCOPE_VALUE},
            ).json()
            self.assertEqual(s_admin["scope"], "admin_demo_overview")
            self.assertEqual(s_admin["authorized_questions"], 3)
            self.assertEqual(s_admin["next_actions"], {"escalate": 1, "pause_contact": 1, "request_hold": 1})

    def test_27_admin_viewer_discovery_pagination_and_security(self) -> None:
        # 1) Unprivileged / ordinary callers cannot access full directory
        res_unauth = self.client.get("/api/admin/viewers?dataset=rollout")
        self.assertEqual(res_unauth.status_code, 403)
        self.assertEqual(res_unauth.json()["code"], "ACCESS_DENIED")

        res_bad_hdr = self.client.get(
            "/api/admin/viewers?dataset=rollout",
            headers={ADMIN_DEMO_SCOPE_HEADER: "ordinary-user"},
        )
        self.assertEqual(res_bad_hdr.status_code, 403)

        # 2) Ordinary single-viewer context returns ONLY caller's single session identity
        ctx = self.client.get("/api/viewer/context?dataset=pilot").json()
        self.assertEqual(ctx["org"], "TW")
        self.assertEqual(ctx["viewer"], "xaa10b75e30fd")
        self.assertNotIn("items", ctx)
        self.assertEqual(
            self.client.get("/api/viewer/context?dataset=pilot&org=TW&viewer=unknown_v").status_code,
            403,
        )

        # 3) Authorized local operator paginates through ALL 200 Rollout viewers (including beyond first 250 questions)
        first_250_viewers = {
            q["viewer"] for q in list(self.rollout_questions.values())[:250]
        }
        all_rollout_viewers = {
            q["viewer"] for q in self.rollout_questions.values()
        }
        beyond_250_only = all_rollout_viewers - first_250_viewers
        self.assertGreater(len(beyond_250_only), 0)

        discovered: list[dict] = []
        offset = 0
        while True:
            page = self.client.get(
                f"/api/admin/viewers?dataset=rollout&limit=100&offset={offset}",
                headers={ADMIN_DEMO_SCOPE_HEADER: ADMIN_DEMO_SCOPE_VALUE},
            )
            self.assertEqual(page.status_code, 200)
            body = page.json()
            self.assertEqual(body["total"], len(all_rollout_viewers))
            discovered.extend(body["items"])
            if offset + 100 >= body["total"]:
                break
            offset += 100

        discovered_ids = {item["viewer"] for item in discovered}
        self.assertEqual(discovered_ids, all_rollout_viewers)
        self.assertTrue(beyond_250_only.issubset(discovered_ids))

        # 4) Isolated multi-org directory strictly isolates by ?org=
        with tempfile.TemporaryDirectory() as tmp:
            ds_dir = Path(tmp) / "iso_orgs"
            ds_dir.mkdir()
            data = make_fixture_data()
            data["staff"].append(
                {
                    "id": "staff_org2_v",
                    "org": "ORG2",
                    "name": "Org2 User",
                    "email": "u@org2.example",
                    "role": "lead",
                    "active": True,
                }
            )
            questions = [
                make_question(viewer="staff_lead", at="2026-12-14T16:12+05:30"),
                {
                    "id": "q_org2",
                    "org": "ORG2",
                    "viewer": "staff_org2_v",
                    "task": "task_1",
                    "at": "2026-12-14T16:12+05:30",
                    "text": "Cross org probe",
                },
            ]
            _write_temp_dataset(ds_dir, data, questions)
            iso_client = TestClient(
                create_app(EngineRegistry({"pilot": ds_dir}, {"pilot": "1000"}))
            )
            r_org1 = iso_client.get(
                "/api/admin/viewers?dataset=pilot&org=ORG1",
                headers={ADMIN_DEMO_SCOPE_HEADER: ADMIN_DEMO_SCOPE_VALUE},
            ).json()
            self.assertEqual([v["viewer"] for v in r_org1["items"]], ["staff_lead"])
            self.assertEqual(r_org1["total"], 1)

    def test_28_dataset_wide_question_filtering_sorting_and_privacy(self) -> None:
        # 1) Dataset-wide filtering on 1,201-question Rollout dataset matches official outputs across ALL pages
        expected_closed = [
            q_id
            for q_id, row in self.rollout_official.items()
            if row["agreement"] is not None and row["next"]["action"] == "closed"
        ]
        res_closed_p1 = self.client.get(
            "/api/questions?dataset=rollout&action=closed&limit=100&offset=0&sort_by=at&sort_dir=desc"
        )
        self.assertEqual(res_closed_p1.status_code, 200)
        body_p1 = res_closed_p1.json()
        self.assertEqual(body_p1["total"], len(expected_closed))
        self.assertEqual(len(body_p1["items"]), min(100, len(expected_closed)))
        timestamps = [it["at"] for it in body_p1["items"]]
        self.assertEqual(timestamps, sorted(timestamps, reverse=True))
        self.assertTrue(all(it["decision_summary"]["action"] == "closed" for it in body_p1["items"]))

        # Pagination after filtering advances cleanly without losing filter total
        if len(expected_closed) > 100:
            res_closed_p2 = self.client.get(
                "/api/questions?dataset=rollout&action=closed&limit=100&offset=100&sort_by=at&sort_dir=desc"
            ).json()
            self.assertEqual(res_closed_p2["total"], len(expected_closed))
            self.assertTrue(
                {i["id"] for i in body_p1["items"]}.isdisjoint({i["id"] for i in res_closed_p2["items"]})
            )

        # 2) Risk + State combined filter on Pilot
        res_combo = self.client.get(
            "/api/questions?dataset=pilot&risk=over_limit&state=overdue&limit=50"
        ).json()
        expected_combo = [
            row["q"]
            for row in self.pilot_official.values()
            if row["agreement"] is not None
            and row["approval"] is not None
            and row["approval"]["over_limit"]
            and row["followup"]["state"] == "overdue"
        ]
        self.assertEqual(res_combo["total"], len(expected_combo))

        # 3) Search & filters NEVER match hidden unauthorized text or task IDs
        with tempfile.TemporaryDirectory() as tmp:
            ds_dir = Path(tmp) / "iso_search_privacy"
            ds_dir.mkdir()
            data = make_fixture_data()
            data["access"].append(
                {
                    "id": "acc_revoke_later",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T16:00+05:30",
                    "viewer": "staff_lead",
                    "state": "revoke",
                }
            )
            q_hidden = dict(
                make_question(at="2026-12-14T16:12+05:30"),
                id="q_secret",
                text="CONFIDENTIAL SECRET KEYWORD",
            )
            _write_temp_dataset(ds_dir, data, [q_hidden])
            iso_client = TestClient(
                create_app(EngineRegistry({"pilot": ds_dir}, {"pilot": "1000"}))
            )
            # Probing unauthorized secret prompt or task returns 0 matches!
            r_probe_text = iso_client.get(
                "/api/questions?dataset=pilot&search=CONFIDENTIAL"
            ).json()
            self.assertEqual(r_probe_text["total"], 0)
            r_probe_task = iso_client.get(
                "/api/questions?dataset=pilot&search=task_1"
            ).json()
            self.assertEqual(r_probe_task["total"], 0)
            r_probe_action = iso_client.get(
                "/api/questions?dataset=pilot&action=request_hold"
            ).json()
            self.assertEqual(r_probe_action["total"], 0)
            # Cross-org viewer scope rejected fail-closed
            self.assertEqual(
                iso_client.get("/api/questions?dataset=pilot&org=ORG1&viewer=unknown").status_code,
                403,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
