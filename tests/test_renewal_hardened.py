"""Isolated synthetic unit & edge-case tests for renewal_solver_hardened.py.

Uses Python standard library ``unittest`` and ``tempfile.TemporaryDirectory`` so
official datasets and checkers remain completely untouched.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from renewal_solver_hardened import (  # noqa: E402
    HardenedRenewalEngine,
    RenewalValidationError,
    TABLES,
    parse_time,
)

BASE_CONTRACT_TEXT = (
    "Pune / Copperleaf Coaches / Night shift renewal\n"
    "Schedule PN-N12. Service for the night shift. Signed by both parties.\n"
    "Fleet | INR 4,00,000 | month\n"
    "Refundable deposit | INR 1,25,000 | once\n"
    "Only offers from supplier@copperleaf.example count.\n"
    "Write to desk@copperleaf.example before 2026-12-14T17:00+05:30 to keep 12 buses."
)


def make_fixture_data() -> dict[str, list[dict]]:
    """Return a minimal valid, isolated dataset across all 10 tables."""
    return {
        "staff": [
            {
                "id": "staff_lead",
                "org": "ORG1",
                "name": "Leena",
                "email": "leena@org1.example",
                "role": "lead",
                "active": True,
            },
            {
                "id": "staff_buyer",
                "org": "ORG1",
                "name": "Arjun",
                "email": "arjun@org1.example",
                "role": "buyer",
                "active": True,
            },
            {
                "id": "staff_backup",
                "org": "ORG1",
                "name": "Nisha",
                "email": "nisha@org1.example",
                "role": "backup",
                "active": True,
            },
            {
                "id": "staff_vp",
                "org": "ORG1",
                "name": "Vikram",
                "email": "vikram@org1.example",
                "role": "vp",
                "active": True,
            },
            {
                "id": "staff_fin",
                "org": "ORG1",
                "name": "Neha",
                "email": "neha@org1.example",
                "role": "finance",
                "active": True,
            },
        ],
        "access": [
            {
                "id": "acc_1",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-10T10:00+05:30",
                "viewer": "staff_lead",
                "state": "grant",
            }
        ],
        "tasks": [
            {
                "id": "task_1",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-12T10:00+05:30",
                "source": "doc_ag",
                "origin": "mail_0",
                "owner": "staff_buyer",
                "due": "2026-12-14T15:30+05:30",
                "title": "Confirm hold",
                "summary": "Hold 12 buses",
            }
        ],
        "documents": [
            {
                "id": "doc_ag",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-01T10:00+05:30",
                "effective": "2026-12-01T10:00+05:30",
                "kind": "agreement",
                "status": "signed",
                "parent": None,
                "series": None,
                "lot": None,
                "revision": None,
                "access_ends": None,
                "text": BASE_CONTRACT_TEXT,
            },
            {
                "id": "doc_q1",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T12:00+05:30",
                "effective": "2026-12-14T12:00+05:30",
                "kind": "quotation",
                "status": "issued",
                "parent": "doc_ag",
                "series": None,
                "lot": "PN-N12",
                "revision": 1,
                "access_ends": None,
                "text": (
                    "Fleet | INR 50,00,000 | year\n"
                    "Dispatch | INR 2,40,000 | year\n"
                    "Mobilisation | INR 1,00,000 | once\n"
                ),
            },
        ],
        "mail": [
            {
                "id": "mail_q1",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T12:05+05:30",
                "thread": "th_1",
                "sender": "supplier@copperleaf.example",
                "to": "leena@org1.example",
                "subject": "Offer",
                "body": "Attached offer",
                "files": ["doc_q1"],
                "delivery": "received",
            }
        ],
        "policy": [
            {
                "id": "pol_1",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-10T09:00+05:30",
                "vp": "staff_vp",
                "finance": "staff_fin",
                "max_bps": 600,
                "year_one_limit": 5200000,
            }
        ],
        "signoffs": [],
        "chat": [],
        "handoffs": [],
        "reminders": [],
    }


def write_fixture(folder: Path, data: dict[str, list[dict]]) -> None:
    for table in TABLES:
        rows = data.get(table, [])
        with (folder / f"{table}.jsonl").open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")


def make_question(at: str = "2026-12-14T16:12+05:30", viewer: str = "staff_lead") -> dict:
    return {
        "id": "q_test",
        "org": "ORG1",
        "viewer": viewer,
        "task": "task_1",
        "at": at,
        "text": "Status?",
    }


class HardenedSolverTests(unittest.TestCase):
    def _run_fixture(self, data: dict[str, list[dict]], question: dict | None = None) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_fixture(folder, data)
            engine = HardenedRenewalEngine(folder)
            return engine.answer(question or make_question())

    def test_vp_pause_without_valid_quotation(self) -> None:
        data = make_fixture_data()
        # Remove all received supplier emails so no eligible quotation exists (price=None).
        data["mail"] = []
        data["chat"].append(
            {
                "id": "chat_pause",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:50+05:30",
                "writer": "staff_vp",
                "link": "task_1",
                "text": "  Pause supplier contact until further review.",
            }
        )
        ans = self._run_fixture(data)
        self.assertIsNone(ans["price"])
        self.assertEqual(ans["approval"]["instruction"], "chat_pause")
        self.assertTrue(ans["approval"]["paused"])
        self.assertEqual(ans["next"]["action"], "pause_contact")

        # Subsequent non-pause instruction from the same VP clears pause.
        data["chat"].append(
            {
                "id": "chat_resume",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T16:05+05:30",
                "writer": "staff_vp",
                "link": "task_1",
                "text": "Resume normal hold follow-up.",
            }
        )
        ans2 = self._run_fixture(data)
        self.assertEqual(ans2["approval"]["instruction"], "chat_resume")
        self.assertFalse(ans2["approval"]["paused"])
        self.assertEqual(ans2["next"]["action"], "request_hold")

    def test_task_queried_before_creation_returns_all_nulls(self) -> None:
        data = make_fixture_data()
        # Access granted 12-10, agreement signed 12-01, task created 12-12 10:00.
        ans = self._run_fixture(data, make_question(at="2026-12-11T12:00+05:30"))
        self.assertEqual(
            ans,
            {
                "q": "q_test",
                "agreement": None,
                "price": None,
                "approval": None,
                "followup": None,
                "next": None,
            },
        )

    def test_simultaneous_grant_and_revoke_is_fail_closed(self) -> None:
        # Case 1: grant ID sorts lexicographically higher than revoke ID.
        data1 = make_fixture_data()
        data1["access"] = [
            {
                "id": "zzz_grant",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T16:00+05:30",
                "viewer": "staff_lead",
                "state": "grant",
            },
            {
                "id": "aaa_revoke",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T16:00+05:30",
                "viewer": "staff_lead",
                "state": "revoke",
            },
        ]
        ans1 = self._run_fixture(data1)
        self.assertIsNone(ans1["agreement"])
        self.assertIsNone(ans1["next"])

        # Case 2: revoke ID sorts higher than grant ID.
        data2 = make_fixture_data()
        data2["access"] = [
            {
                "id": "aaa_grant",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T16:00+05:30",
                "viewer": "staff_lead",
                "state": "grant",
            },
            {
                "id": "zzz_revoke",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T16:00+05:30",
                "viewer": "staff_lead",
                "state": "revoke",
            },
        ]
        ans2 = self._run_fixture(data2)
        self.assertIsNone(ans2["agreement"])

    def test_null_mail_fields_and_null_chat_text_do_not_crash(self) -> None:
        data = make_fixture_data()
        data["mail"].extend(
            [
                {
                    "id": "mail_null_rx",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T13:00+05:30",
                    "sender": None,
                    "to": None,
                    "body": None,
                    "files": None,
                    "delivery": "received",
                },
                {
                    "id": "mail_null_tx",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T14:00+05:30",
                    "sender": None,
                    "to": None,
                    "body": None,
                    "files": None,
                    "delivery": "delivered",
                },
            ]
        )
        data["chat"].append(
            {
                "id": "chat_null",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:40+05:30",
                "writer": "staff_vp",
                "link": "task_1",
                "text": None,
            }
        )
        ans = self._run_fixture(data)
        self.assertIsNotNone(ans["agreement"])
        self.assertEqual(ans["approval"]["instruction"], "chat_null")
        self.assertFalse(ans["approval"]["paused"])
        self.assertIsNone(ans["followup"]["receipt"])

    def test_zero_and_negative_baseline_rejected(self) -> None:
        # Zero Fleet line on agreement
        data_zero = make_fixture_data()
        data_zero["documents"][0]["text"] = BASE_CONTRACT_TEXT.replace(
            "Fleet | INR 4,00,000 | month", "Fleet | INR 0 | month"
        )
        with self.assertRaises(RenewalValidationError):
            self._run_fixture(data_zero)

        # Service credit reducing current annual spend to <= 0
        data_neg = make_fixture_data()
        data_neg["documents"].append(
            {
                "id": "doc_credit",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-13T10:00+05:30",
                "effective": "2026-12-13T10:00+05:30",
                "kind": "amendment",
                "status": "signed",
                "parent": "doc_ag",
                "series": "C",
                "text": "Service credit | INR 5,00,000 | month\n",
            }
        )
        with self.assertRaises(RenewalValidationError):
            self._run_fixture(data_neg)

    def test_duplicate_money_lines_rejected(self) -> None:
        data = make_fixture_data()
        data["documents"][1]["text"] = (
            "Fleet | INR 50,00,000 | year\n"
            "Dispatch | INR 1,20,000 | year\n"
            "Dispatch | INR 2,40,000 | year\n"
        )
        with self.assertRaises(RenewalValidationError):
            self._run_fixture(data)

    def test_wrong_price_units_rejected(self) -> None:
        # Unknown unit 'week'
        data_week = make_fixture_data()
        data_week["documents"][1]["text"] = "Fleet | INR 1,00,000 | week\n"
        with self.assertRaises(RenewalValidationError):
            self._run_fixture(data_week)

        # Recurring key 'Fleet' using 'once'
        data_once = make_fixture_data()
        data_once["documents"][1]["text"] = "Fleet | INR 50,00,000 | once\n"
        with self.assertRaises(RenewalValidationError):
            self._run_fixture(data_once)

        # One-time key 'Mobilisation' using 'month'
        data_mob = make_fixture_data()
        data_mob["documents"][1]["text"] = (
            "Fleet | INR 50,00,000 | year\nMobilisation | INR 10,000 | month\n"
        )
        with self.assertRaises(RenewalValidationError):
            self._run_fixture(data_mob)

    def test_invalid_quotation_revisions_rejected(self) -> None:
        for bad_rev in ("v2", None, True, 2.5, ""):
            data = make_fixture_data()
            data["documents"][1]["revision"] = bad_rev
            with self.subTest(bad_rev=bad_rev):
                with self.assertRaises(RenewalValidationError):
                    self._run_fixture(data)

    def test_ambiguous_supplier_and_staff_identities(self) -> None:
        # Lookalike supplier domain does not qualify
        data_spoof = make_fixture_data()
        data_spoof["mail"][0]["sender"] = "supplier@copperleaf-freight.example"
        ans = self._run_fixture(data_spoof)
        self.assertIsNone(ans["price"])

        # Inactive duplicate staff row does not mask an active buyer row
        data_inactive_dup = make_fixture_data()
        data_inactive_dup["staff"].append(
            {
                "id": "staff_buyer_old",
                "org": "ORG1",
                "name": "Arjun Old",
                "email": "arjun@org1.example",
                "role": "staff",
                "active": False,
            }
        )
        data_inactive_dup["mail"].append(
            {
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
        )
        ans_ok = self._run_fixture(data_inactive_dup)
        self.assertEqual(ans_ok["followup"]["receipt"], "mail_hold")
        self.assertEqual(ans_ok["followup"]["state"], "kept")

        # Two active distinct staff rows sharing the same email raise RenewalValidationError
        data_ambig_staff = make_fixture_data()
        data_ambig_staff["staff"].append(
            {
                "id": "staff_buyer_clone",
                "org": "ORG1",
                "name": "Arjun Clone",
                "email": "arjun@org1.example",
                "role": "buyer",
                "active": True,
            }
        )
        data_ambig_staff["mail"].append(
            {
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
        )
        with self.assertRaises(RenewalValidationError):
            self._run_fixture(data_ambig_staff)

        # Ambiguous supplier sender clause in contract raises RenewalValidationError
        data_ambig_contract = make_fixture_data()
        data_ambig_contract["documents"][0]["text"] += (
            "\nOnly offers from alt@copperleaf.example count."
        )
        with self.assertRaises(RenewalValidationError):
            self._run_fixture(data_ambig_contract)

    def test_duplicate_reservation_event_is_idempotent(self) -> None:
        hold_row = {
            "id": "mail_hold_1",
            "org": "ORG1",
            "room": "room_1",
            "at": "2026-12-14T15:20+05:30",
            "sender": "arjun@org1.example",
            "to": "desk@copperleaf.example",
            "body": "HOLD PN-N12 / Confirm",
            "files": [],
            "delivery": "delivered",
        }
        data_once = make_fixture_data()
        data_once["mail"].append(hold_row)
        ans_once = self._run_fixture(data_once)

        # Replay identical row AND replay a second retry row with a new ID later.
        data_dup = make_fixture_data()
        data_dup["mail"].extend(
            [
                dict(hold_row),
                dict(hold_row),
                dict(hold_row, id="mail_hold_retry", at="2026-12-14T15:25+05:30"),
            ]
        )
        ans_dup = self._run_fixture(data_dup)
        self.assertEqual(ans_once, ans_dup)
        self.assertEqual(ans_dup["followup"]["receipt"], "mail_hold_1")
        self.assertEqual(ans_dup["next"]["action"], "closed")

    def test_reservation_at_or_after_cutoff_does_not_count(self) -> None:
        data = make_fixture_data()
        # Cutoff is 17:00+05:30 (exclusive). Exactly at 17:00 must NOT qualify.
        data["mail"].append(
            {
                "id": "mail_at_cutoff",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T17:00+05:30",
                "sender": "arjun@org1.example",
                "to": "desk@copperleaf.example",
                "body": "HOLD PN-N12 / Late",
                "files": [],
                "delivery": "delivered",
            }
        )
        ans = self._run_fixture(data, make_question(at="2026-12-14T17:01+05:30"))
        self.assertIsNone(ans["followup"]["receipt"])
        self.assertEqual(ans["followup"]["state"], "expired")
        self.assertEqual(ans["next"]["action"], "escalate")

    def test_accepted_and_proposed_handoffs(self) -> None:
        data = make_fixture_data()
        data["handoffs"].append(
            {
                "id": "ho_prop",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:10+05:30",
                "task": "task_1",
                "to": "staff_backup",
                "status": "proposed",
            }
        )
        # Backup sends HOLD while handoff is only proposed -> rejected!
        data["mail"].append(
            {
                "id": "mail_backup_early",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:15+05:30",
                "sender": "nisha@org1.example",
                "to": "desk@copperleaf.example",
                "body": "HOLD PN-N12 / Early",
                "files": [],
                "delivery": "delivered",
            }
        )
        ans_prop = self._run_fixture(data, make_question(at="2026-12-14T15:20+05:30"))
        self.assertEqual(ans_prop["followup"]["owner"], "staff_buyer")
        self.assertIsNone(ans_prop["followup"]["handoff"])
        self.assertIsNone(ans_prop["followup"]["receipt"])

        # Accepted handoff at 15:25; old buyer sends at 15:30 (rejected), backup sends at 15:40 (accepted, late).
        data["handoffs"].append(
            {
                "id": "ho_acc",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:25+05:30",
                "task": "task_1",
                "to": "staff_backup",
                "status": "accepted",
            }
        )
        data["mail"].extend(
            [
                {
                    "id": "mail_old_owner",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T15:30+05:30",
                    "sender": "arjun@org1.example",
                    "to": "desk@copperleaf.example",
                    "body": "HOLD PN-N12 / Old owner",
                    "files": [],
                    "delivery": "delivered",
                },
                {
                    "id": "mail_new_owner",
                    "org": "ORG1",
                    "room": "room_1",
                    "at": "2026-12-14T15:40+05:30",
                    "sender": "nisha@org1.example",
                    "to": "desk@copperleaf.example",
                    "body": "HOLD PN-N12 / New owner",
                    "files": [],
                    "delivery": "delivered",
                },
            ]
        )
        ans_acc = self._run_fixture(data, make_question(at="2026-12-14T15:45+05:30"))
        self.assertEqual(ans_acc["followup"]["owner"], "staff_backup")
        self.assertEqual(ans_acc["followup"]["handoff"], "ho_acc")
        self.assertEqual(ans_acc["followup"]["receipt"], "mail_new_owner")
        self.assertEqual(ans_acc["followup"]["state"], "late")

    def test_literal_lead_authorization_within_org(self) -> None:
        data = make_fixture_data()
        # Lead has role=="lead" in ORG1 and sends valid HOLD even though not task owner.
        data["mail"].append(
            {
                "id": "mail_lead_hold",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:20+05:30",
                "sender": "leena@org1.example",
                "to": "desk@copperleaf.example",
                "body": "HOLD PN-N12 / Lead override",
                "files": [],
                "delivery": "delivered",
            }
        )
        ans = self._run_fixture(data)
        self.assertEqual(ans["followup"]["receipt"], "mail_lead_hold")
        self.assertEqual(ans["followup"]["state"], "kept")

    def test_reminder_cancellation_and_none(self) -> None:
        data = make_fixture_data()
        data["reminders"].append(
            {
                "id": "rem_open",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:00+05:30",
                "task": "task_1",
                "owner": "staff_buyer",
                "due": "2026-12-14T15:15+05:30",
                "status": "open",
            }
        )
        data["mail"].append(
            {
                "id": "mail_hold",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:20+05:30",
                "sender": "arjun@org1.example",
                "to": "desk@copperleaf.example",
                "body": "HOLD PN-N12 / Confirmed",
                "files": [],
                "delivery": "delivered",
            }
        )
        ans_cancel = self._run_fixture(data)
        self.assertEqual(ans_cancel["next"]["action"], "closed")
        self.assertEqual(ans_cancel["next"]["reminder"], "cancel")
        self.assertIsNone(ans_cancel["next"]["ring"])
        self.assertEqual(ans_cancel["next"]["ledger"], "rem_open")

        # Once reminder row is closed, action remains closed and reminder becomes 'none'.
        data["reminders"].append(
            {
                "id": "rem_closed",
                "org": "ORG1",
                "room": "room_1",
                "at": "2026-12-14T15:25+05:30",
                "task": "task_1",
                "owner": "staff_buyer",
                "due": "2026-12-14T15:15+05:30",
                "status": "closed",
            }
        )
        ans_none = self._run_fixture(data)
        self.assertEqual(ans_none["next"]["reminder"], "none")
        self.assertEqual(ans_none["next"]["ledger"], "rem_closed")

    def test_agreement_punctuation_whitespace_and_malformed_text(self) -> None:
        # Harmless punctuation/whitespace differences should parse cleanly.
        data_ok = make_fixture_data()
        data_ok["documents"][0]["text"] = (
            "Schedule: (PN-N12),\n"
            "Fleet | INR 4,00,000 | month\n"
            "Only   offers\nfrom <Supplier@Copperleaf.Example> count;\n"
            "Write to <Desk@Copperleaf.Example> before (2026-12-14t17:00+0530), to hold buses.\n"
            "Use HOLD followed by the schedule code."
        )
        ans = self._run_fixture(data_ok)
        self.assertEqual(ans["agreement"]["lot"], "PN-N12")
        self.assertEqual(ans["agreement"]["desk"], "Desk@Copperleaf.Example")
        self.assertEqual(ans["agreement"]["cutoff"], "2026-12-14T17:00+05:30")
        self.assertIsNotNone(ans["price"])

        # Malformed or ambiguous clauses must fail loudly with RenewalValidationError.
        bad_clauses = [
            BASE_CONTRACT_TEXT.replace("Schedule PN-N12.", "No schedule header."),
            BASE_CONTRACT_TEXT + "\nSchedule PN-N99.",
            BASE_CONTRACT_TEXT.replace("supplier@copperleaf.example", "not-an-email"),
            BASE_CONTRACT_TEXT.replace("2026-12-14T17:00+05:30", "2026-12-14T17:00"),  # naive cutoff
            BASE_CONTRACT_TEXT.replace("2026-12-14T17:00+05:30", "2026-12-14T25:00+05:30"),
        ]
        for idx, bad_text in enumerate(bad_clauses):
            data_bad = make_fixture_data()
            data_bad["documents"][0]["text"] = bad_text
            with self.subTest(bad_clause=idx):
                with self.assertRaises(RenewalValidationError):
                    self._run_fixture(data_bad)

    def test_iso_timestamp_normalization_and_mandatory_fields(self) -> None:
        dt_z = parse_time("2026-12-14T11:30:00.5z")
        dt_no_colon = parse_time("2026-12-14T17:00:00.50+0530")
        self.assertEqual(dt_z, dt_no_colon)

        with self.assertRaises(RenewalValidationError):
            parse_time("2026-12-14T17:00:00")  # naive timestamp rejected

        data_missing = make_fixture_data()
        del data_missing["tasks"][0]["due"]
        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data_missing)
            with self.assertRaises(RenewalValidationError):
                HardenedRenewalEngine(Path(tmp))

    def test_incremental_apply_record_matches_full_reload(self) -> None:
        base = make_fixture_data()
        new_mail = {
            "id": "mail_hold_inc",
            "org": "ORG1",
            "room": "room_1",
            "at": "2026-12-14T15:20+05:30",
            "sender": "arjun@org1.example",
            "to": "desk@copperleaf.example",
            "body": "HOLD PN-N12 / Incremental",
            "files": [],
            "delivery": "delivered",
        }
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            write_fixture(Path(tmp1), base)
            eng_inc = HardenedRenewalEngine(Path(tmp1))
            eng_inc.apply_record("mail", new_mail)
            ans_inc = eng_inc.answer(make_question())

            full = make_fixture_data()
            full["mail"].append(new_mail)
            write_fixture(Path(tmp2), full)
            eng_full = HardenedRenewalEngine(Path(tmp2))
            ans_full = eng_full.answer(make_question())

            self.assertEqual(ans_inc, ans_full)
            self.assertEqual(ans_inc["followup"]["receipt"], "mail_hold_inc")

    def test_exact_half_away_bps_and_conflicting_duplicate_id(self) -> None:
        from renewal_solver_hardened import round_ratio_half_away

        self.assertEqual(round_ratio_half_away(5, 2), 3)
        self.assertEqual(round_ratio_half_away(-5, 2), -3)
        self.assertEqual(round_ratio_half_away(1, 2), 1)
        self.assertEqual(round_ratio_half_away(-1, 2), -1)

        data = make_fixture_data()
        # Conflicting record with identical ID must fail loudly rather than silently overwrite.
        bad_mail = dict(data["mail"][0], delivery="bounced")
        data["mail"].append(bad_mail)
        with tempfile.TemporaryDirectory() as tmp:
            write_fixture(Path(tmp), data)
            with self.assertRaises(RenewalValidationError):
                HardenedRenewalEngine(Path(tmp))


if __name__ == "__main__":
    unittest.main(verbosity=2)
