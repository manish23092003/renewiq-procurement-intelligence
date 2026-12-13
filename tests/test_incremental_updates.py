"""Isolated incremental-update & cache-consistency tests for renewal_solver_hardened.py.

Every test creates isolated temporary JSONL folders via ``tempfile.TemporaryDirectory``
and verifies that ``HardenedRenewalEngine.apply_record()`` matches a freshly built
engine from the complete updated dataset without leaving stale caches or partial state.
"""
from __future__ import annotations

import copy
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

from renewal_solver_hardened import HardenedRenewalEngine, RenewalValidationError  # noqa: E402
from test_renewal_hardened import (  # noqa: E402
    BASE_CONTRACT_TEXT,
    make_fixture_data,
    make_question,
    write_fixture,
)


class IncrementalUpdateTests(unittest.TestCase):
    def _assert_matches_fresh_engine(
        self,
        engine: HardenedRenewalEngine,
        full_data: dict[str, list[dict]],
        questions: list[dict],
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_fixture(folder, full_data)
            fresh = HardenedRenewalEngine(folder)
            for q in questions:
                self.assertEqual(engine.answer(q), fresh.answer(q), msg=f"Mismatch for {q}")

    def test_1_new_mail_updates_received_and_delivered_indexes(self) -> None:
        data = make_fixture_data()
        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))

            q = make_question(at="2026-12-14T16:12+05:30")
            # Add a newer received email for doc_q1 -> price.letter must update.
            newer_rx = {
                "id": "mail_q1_later",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T13:00+05:30",
                "sender": "supplier@copperleaf.example",
                "to": "leena@org1.example",
                "body": "Resending attached offer",
                "files": ["doc_q1"],
                "delivery": "received",
            }
            engine.apply_record("mail", newer_rx)
            data["mail"].append(newer_rx)
            ans1 = engine.answer(q)
            self.assertEqual(ans1["price"]["letter"], "mail_q1_later")
            self._assert_matches_fresh_engine(engine, data, [q])

            # Add a valid delivered HOLD email -> followup & next update.
            hold_tx = {
                "id": "mail_hold_tx",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:20+05:30",
                "sender": "arjun@org1.example",
                "to": "desk@copperleaf.example",
                "body": "HOLD PN-N12 / Buses",
                "files": [],
                "delivery": "delivered",
            }
            engine.apply_record("mail", hold_tx)
            data["mail"].append(hold_tx)
            ans2 = engine.answer(q)
            self.assertEqual(ans2["followup"]["receipt"], "mail_hold_tx")
            self.assertEqual(ans2["next"]["action"], "closed")
            self._assert_matches_fresh_engine(engine, data, [q])

    def test_2_new_signoff_updates_approval_and_action(self) -> None:
        data = make_fixture_data()
        q = make_question(at="2026-12-14T16:12+05:30")
        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))
            self.assertFalse(engine.answer(q)["approval"]["cleared"])
            self.assertEqual(engine.answer(q)["next"]["action"], "request_hold")

            fin_signoff = {
                "id": "so_fin",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:55+05:30",
                "quote": "doc_q1",
                "by": "staff_fin",
                "decision": "cleared",
            }
            vp_signoff = {
                "id": "so_vp",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T16:00+05:30",
                "quote": "doc_q1",
                "by": "staff_vp",
                "decision": "exception",
            }
            engine.apply_record("signoffs", fin_signoff)
            engine.apply_record("signoffs", vp_signoff)
            data["signoffs"].extend([fin_signoff, vp_signoff])

            ans = engine.answer(q)
            self.assertEqual(ans["approval"]["finance"], "so_fin")
            self.assertEqual(ans["approval"]["vp"], "so_vp")
            self.assertTrue(ans["approval"]["over_limit"])
            self.assertTrue(ans["approval"]["cleared"])
            self.assertEqual(ans["next"]["action"], "review_price")
            self._assert_matches_fresh_engine(engine, data, [q])

    def test_3_new_accepted_handoff_updates_ownership_and_reminders(self) -> None:
        data = make_fixture_data()
        data["reminders"].append(
            {
                "id": "rem_1",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:00+05:30",
                "task": "task_1",
                "owner": "staff_buyer",
                "due": "2026-12-14T15:15+05:30",
                "status": "open",
            }
        )
        # Backup sent a HOLD at 15:40; initially unauthorized because Arjun owns task.
        data["mail"].append(
            {
                "id": "mail_backup",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:40+05:30",
                "sender": "nisha@org1.example",
                "to": "desk@copperleaf.example",
                "body": "HOLD PN-N12 / Transfer",
                "files": [],
                "delivery": "delivered",
            }
        )
        q_before = make_question(at="2026-12-14T15:35+05:30")
        q_after = make_question(at="2026-12-14T15:45+05:30")

        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))
            self.assertEqual(engine.answer(q_before)["next"]["reminder"], "keep")
            self.assertIsNone(engine.answer(q_after)["followup"]["receipt"])

            ho_prop = {
                "id": "ho_prop",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:25+05:30",
                "task": "task_1",
                "to": "staff_backup",
                "status": "proposed",
            }
            engine.apply_record("handoffs", ho_prop)
            data["handoffs"].append(ho_prop)
            self.assertEqual(engine.answer(q_before)["followup"]["owner"], "staff_buyer")

            ho_acc = {
                "id": "ho_acc",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:30+05:30",
                "task": "task_1",
                "to": "staff_backup",
                "status": "accepted",
            }
            engine.apply_record("handoffs", ho_acc)
            data["handoffs"].append(ho_acc)

            self.assertEqual(engine.answer(q_before)["followup"]["owner"], "staff_backup")
            self.assertEqual(engine.answer(q_before)["followup"]["handoff"], "ho_acc")
            self.assertEqual(engine.answer(q_before)["next"]["reminder"], "replace")
            self.assertEqual(engine.answer(q_after)["followup"]["receipt"], "mail_backup")
            self.assertEqual(engine.answer(q_after)["followup"]["state"], "late")
            self._assert_matches_fresh_engine(engine, data, [q_before, q_after])

    def test_4_reservation_and_reminder_lifecycle(self) -> None:
        data = make_fixture_data()
        rem_open = {
            "id": "rem_open",
            "org": "ORG1",
            "room": "room_1",
            "at": "2026-12-14T15:00+05:30",
            "task": "task_1",
            "owner": "staff_buyer",
            "due": "2026-12-14T15:15+05:30",
            "status": "open",
        }
        data["reminders"].append(rem_open)
        q = make_question(at="2026-12-14T16:12+05:30")

        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))
            self.assertEqual(engine.answer(q)["next"]["action"], "request_hold")
            self.assertEqual(engine.answer(q)["next"]["reminder"], "keep")

            hold_mail = {
                "id": "mail_hold_res",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:45+05:30",
                "sender": "arjun@org1.example",
                "to": "desk@copperleaf.example",
                "body": "HOLD PN-N12 / Confirmed",
                "files": [],
                "delivery": "delivered",
            }
            engine.apply_record("mail", hold_mail)
            data["mail"].append(hold_mail)
            ans = engine.answer(q)
            self.assertEqual(ans["followup"]["state"], "late")
            self.assertEqual(ans["next"]["action"], "closed")
            self.assertEqual(ans["next"]["reminder"], "cancel")
            self.assertIsNone(ans["next"]["ring"])

            rem_closed = {
                "id": "rem_closed",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:46+05:30",
                "task": "task_1",
                "owner": "staff_buyer",
                "due": "2026-12-14T15:15+05:30",
                "status": "closed",
            }
            engine.apply_record("reminders", rem_closed)
            data["reminders"].append(rem_closed)
            ans2 = engine.answer(q)
            self.assertEqual(ans2["next"]["reminder"], "none")
            self.assertEqual(ans2["next"]["ledger"], "rem_closed")
            self._assert_matches_fresh_engine(engine, data, [q])

    def test_5_new_quotation_and_amendment_update_eligibility(self) -> None:
        data = make_fixture_data()
        q = make_question(at="2026-12-14T16:12+05:30")

        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))

            # Add quote r2 first, then its received email (also exercises quote-before-mail order).
            quote_r2 = {
                "id": "doc_q2",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:50+05:30",
                "effective": "2026-12-14T15:55+05:30",
                "kind": "quotation",
                "status": "issued",
                "parent": "doc_ag",
                "series": None,
                "lot": "PN-N12",
                "revision": 2,
                "access_ends": None,
                "text": "Fleet | INR 49,00,000 | year\nDispatch | INR 1,00,000 | year\nMobilisation | INR 0 | once\n",
            }
            mail_q2 = {
                "id": "mail_q2",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:56+05:30",
                "sender": "supplier@copperleaf.example",
                "to": "leena@org1.example",
                "body": "Revised quote r2",
                "files": ["doc_q2"],
                "delivery": "received",
            }
            engine.apply_record("documents", quote_r2)
            data["documents"].append(quote_r2)
            # Still r1 until supplier email arrives.
            self.assertEqual(engine.answer(q)["price"]["quote"], "doc_q1")

            engine.apply_record("mail", mail_q2)
            data["mail"].append(mail_q2)
            ans_q2 = engine.answer(q)
            self.assertEqual(ans_q2["price"]["quote"], "doc_q2")
            self.assertEqual(ans_q2["price"]["annual"], 5000000)

            # Add signed amendment adding Standby vehicles -> baseline current & bps update.
            amend_b = {
                "id": "doc_am_b",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-13T10:00+05:30",
                "effective": "2026-12-13T12:00+05:30",
                "kind": "amendment",
                "status": "signed",
                "parent": "doc_ag",
                "series": "B",
                "text": "Standby vehicles | INR 20,000 | month\n",
            }
            engine.apply_record("documents", amend_b)
            data["documents"].append(amend_b)
            ans_am = engine.answer(q)
            self.assertEqual(ans_am["agreement"]["riders"], ["doc_am_b"])
            self.assertEqual(ans_am["agreement"]["current"], 5040000)
            self.assertEqual(ans_am["price"]["increase"], -40000)
            self._assert_matches_fresh_engine(engine, data, [q])

    def test_6_new_policy_updates_policy_and_vp_chat(self) -> None:
        data = make_fixture_data()
        data["staff"].append(
            {
                "id": "staff_vp2",
                "org": "ORG1",
                "name": "VP Two",
                "email": "vp2@org1.example",
                "role": "vp",
                "active": True,
            }
        )
        data["chat"].append(
            {
                "id": "chat_vp2_pause",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:50+05:30",
                "writer": "staff_vp2",
                "link": "task_1",
                "text": "Pause supplier contact pending review.",
            }
        )
        q = make_question(at="2026-12-14T16:12+05:30")

        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))
            self.assertEqual(engine.answer(q)["approval"]["policy"], "pol_1")
            self.assertFalse(engine.answer(q)["approval"]["paused"])

            pol_2 = {
                "id": "pol_2",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T16:00+05:30",
                "vp": "staff_vp2",
                "finance": "staff_fin",
                "max_bps": 2000,
                "year_one_limit": 6000000,
            }
            engine.apply_record("policy", pol_2)
            data["policy"].append(pol_2)
            ans = engine.answer(q)
            self.assertEqual(ans["approval"]["policy"], "pol_2")
            self.assertFalse(ans["approval"]["over_limit"])
            self.assertEqual(ans["approval"]["instruction"], "chat_vp2_pause")
            self.assertTrue(ans["approval"]["paused"])
            self.assertEqual(ans["next"]["action"], "pause_contact")
            self._assert_matches_fresh_engine(engine, data, [q])

    def test_7_duplicate_events_do_not_produce_duplicate_actions(self) -> None:
        data = make_fixture_data()
        q = make_question(at="2026-12-14T16:12+05:30")
        hold_mail = {
            "id": "mail_hold",
            "org": "ORG1",
            "room": "room_1",
            "at": "2026-12-14T15:20+05:30",
            "sender": "arjun@org1.example",
            "to": "desk@copperleaf.example",
            "body": "HOLD PN-N12 / Buses",
            "files": [],
            "delivery": "delivered",
        }
        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))
            engine.apply_record("mail", hold_mail)
            first = engine.answer(q)
            # Replay exact duplicate row twice.
            engine.apply_record("mail", copy.deepcopy(hold_mail))
            engine.apply_record("mail", copy.deepcopy(hold_mail))
            self.assertEqual(engine.answer(q), first)
            # No duplicate entries in index.
            self.assertEqual(len(engine._delivered_mail_by_room[("ORG1", "room_1")].entries), 1)

            # Delayed retry with new ID still preserves earliest receipt.
            retry_mail = dict(hold_mail, id="mail_hold_retry", at="2026-12-14T15:22+05:30")
            engine.apply_record("mail", retry_mail)
            self.assertEqual(engine.answer(q), first)

    def test_8_replacing_existing_records_clears_stale_caches_and_indexes(self) -> None:
        data = make_fixture_data()
        data["handoffs"].append(
            {
                "id": "ho_1",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:10+05:30",
                "task": "task_1",
                "to": "staff_backup",
                "status": "proposed",
            }
        )
        data["reminders"].append(
            {
                "id": "rem_1",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:00+05:30",
                "task": "task_1",
                "owner": "staff_buyer",
                "due": "2026-12-14T15:15+05:30",
                "status": "open",
            }
        )
        data["chat"].append(
            {
                "id": "chat_1",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:40+05:30",
                "writer": "staff_vp",
                "link": "task_1",
                "text": "Pause supplier contact now.",
            }
        )
        data["signoffs"].append(
            {
                "id": "so_vp",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:50+05:30",
                "quote": "doc_q1",
                "by": "staff_vp",
                "decision": "exception",
            }
        )
        data["signoffs"].append(
            {
                "id": "so_fin",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:51+05:30",
                "quote": "doc_q1",
                "by": "staff_fin",
                "decision": "cleared",
            }
        )
        q = make_question(at="2026-12-14T16:12+05:30")

        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))
            # Prime all caches.
            _ = engine.answer(q)

            # 1) Replace base agreement text (updated Fleet & schedule & cutoff -> clears clause & money caches).
            new_ag = dict(
                data["documents"][0],
                text=(
                    "Schedule PN-N12-R. Updated.\n"
                    "Fleet | INR 5,00,000 | month\n"
                    "Only offers from supplier@copperleaf.example count.\n"
                    "Write to desk2@copperleaf.example before 2026-12-14T18:00+05:30.\n"
                ),
            )
            # Update quotation lot to match PN-N12-R and lower price; add access_ends after qtime.
            new_q1 = dict(
                data["documents"][1],
                lot="PN-N12-R",
                revision=3,
                text="Fleet | INR 63,00,000 | year\nDispatch | INR 0 | month\nMobilisation | INR 0 | once\n",
            )
            # 2) Replace mail_q1 files & timestamp; 3) Replace handoff proposed -> accepted;
            # 4) Replace chat pause -> normal; 5) Replace signoff exception -> hold;
            # 6) Replace policy max_bps; 7) Replace reminder open -> closed;
            # 8) Replace task due time; 9) Replace staff email/active;
            # 10) Replace access grant -> grant at different timestamp.
            new_ho = dict(data["handoffs"][0], status="accepted", at="2026-12-14T15:12+05:30")
            new_chat = dict(data["chat"][0], text="Proceed with capacity hold.")
            new_so = dict(data["signoffs"][0], decision="hold")
            new_pol = dict(data["policy"][0], max_bps=900, year_one_limit=7000000)
            new_rem = dict(data["reminders"][0], status="closed", at="2026-12-14T15:05+05:30")
            new_task = dict(data["tasks"][0], due="2026-12-14T16:00+05:30")
            new_staff = dict(data["staff"][2], email="nisha.new@org1.example")
            new_mail_hold = {
                "id": "mail_hold_rep",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:55+05:30",
                "sender": "nisha.new@org1.example",
                "to": "desk2@copperleaf.example",
                "body": "HOLD PN-N12-R / Confirmed",
                "files": [],
                "delivery": "draft",
            }
            # Insert as draft first, then replace same ID with delivery="delivered".
            engine.apply_record("mail", new_mail_hold)
            new_mail_hold_delivered = dict(new_mail_hold, delivery="delivered")

            updates = [
                ("documents", new_ag),
                ("documents", new_q1),
                ("handoffs", new_ho),
                ("chat", new_chat),
                ("signoffs", new_so),
                ("policy", new_pol),
                ("reminders", new_rem),
                ("tasks", new_task),
                ("staff", new_staff),
                ("mail", new_mail_hold_delivered),
            ]
            for tbl, row in updates:
                engine.apply_record(tbl, row)

            # Mirror replacements into full_data and verify exact equality with fresh engine.
            full = copy.deepcopy(data)
            full["documents"][0] = new_ag
            full["documents"][1] = new_q1
            full["handoffs"][0] = new_ho
            full["chat"][0] = new_chat
            full["signoffs"][0] = new_so
            full["policy"][0] = new_pol
            full["reminders"][0] = new_rem
            full["tasks"][0] = new_task
            full["staff"][2] = new_staff
            full["mail"].append(new_mail_hold_delivered)

            self._assert_matches_fresh_engine(engine, full, [q])

            # Verify access replacement grant -> revoke clears access cleanly.
            revoked = dict(data["access"][0], state="revoke", at="2026-12-14T16:05+05:30")
            engine.apply_record("access", revoked)
            full["access"][0] = revoked
            self.assertIsNone(engine.answer(q)["agreement"])
            self._assert_matches_fresh_engine(engine, full, [q])

    def test_9_failed_updates_do_not_corrupt_engine_or_caches(self) -> None:
        data = make_fixture_data()
        q = make_question(at="2026-12-14T16:12+05:30")

        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))
            baseline_ans = engine.answer(q)

            invalid_ops = [
                ("unknown_table", {"id": "x1", "org": "ORG1"}),
                ("mail", "not-a-dict"),
                (
                    "mail",
                    {
                        "id": "bad_ts_mail",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "invalid-iso",
                        "delivery": "delivered",
                    },
                ),
                (
                    "mail",
                    {
                        "id": "bad_files_mail",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T15:20+05:30",
                        "delivery": "received",
                        "files": "doc_q1",  # must be list or null
                    },
                ),
                (
                    "policy",
                    {
                        "id": "bad_pol",
                        "org": "ORG1",
                        "room": "room_1",
                        "at": "2026-12-14T16:00+05:30",
                        "vp": "staff_vp",
                        "finance": "staff_fin",
                        "max_bps": True,
                        "year_one_limit": 5000000,
                    },
                ),
                (
                    "documents",
                    dict(
                        data["documents"][0],
                        text=BASE_CONTRACT_TEXT.replace(
                            "Fleet | INR 4,00,000 | month", "Fleet | INR 0 | month"
                        ),
                    ),
                ),
                (
                    "documents",
                    dict(
                        data["documents"][1],
                        revision="v99",
                    ),
                ),
                (
                    "documents",
                    dict(
                        data["documents"][1],
                        text="Fleet | INR 50,00,000 | week\n",
                    ),
                ),
                (
                    "documents",
                    dict(
                        data["documents"][1],
                        text="Fleet | INR 50,00,000 | year\nFleet | INR 52,00,000 | year\n",
                    ),
                ),
            ]

            for tbl, bad_row in invalid_ops:
                with self.subTest(tbl=tbl, bad_row=bad_row):
                    with self.assertRaises(RenewalValidationError):
                        engine.apply_record(tbl, bad_row)  # type: ignore[arg-type]
                    # Engine state & answers remain untouched after each failed update.
                    self.assertEqual(engine.answer(q), baseline_ans)

            # A previously failed ID ("bad_ts_mail") was NOT poisoned in _seen_rows and can
            # subsequently succeed when supplied with valid data.
            fixed_mail = {
                "id": "bad_ts_mail",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:20+05:30",
                "sender": "arjun@org1.example",
                "to": "desk@copperleaf.example",
                "body": "HOLD PN-N12 / Fixed",
                "files": [],
                "delivery": "delivered",
            }
            engine.apply_record("mail", fixed_mail)
            # Mutating caller dict afterwards must not affect engine internals.
            fixed_mail["body"] = "CORRUPTED"
            self.assertEqual(engine.answer(q)["followup"]["receipt"], "bad_ts_mail")
            self.assertEqual(
                engine._seen_rows["mail"]["bad_ts_mail"]["body"], "HOLD PN-N12 / Fixed"
            )

    def test_10_replace_false_rejects_conflicting_id_atomically(self) -> None:
        data = make_fixture_data()
        q = make_question(at="2026-12-14T16:12+05:30")
        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            engine = HardenedRenewalEngine(Path(tmp))
            baseline = engine.answer(q)

            conflicting = dict(data["mail"][0], delivery="bounced")
            with self.assertRaises(RenewalValidationError):
                engine.apply_record("mail", conflicting, replace=False)
            self.assertEqual(engine.answer(q), baseline)


if __name__ == "__main__":
    unittest.main(verbosity=2)
