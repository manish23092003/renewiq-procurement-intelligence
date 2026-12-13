#!/usr/bin/env python3
"""Deterministic WorkElate Renewal challenge solver (Python 3.9+, stdlib only).

Usage:
  python renewal_solver.py /path/to/data/1000/renewal > pilot.jsonl
  python renewal_solver.py /path/to/data/10000/renewal > rollout.jsonl

This program only reads the supplied fictional JSONL records. It never sends
emails, creates reminders, signs documents, or contacts a supplier.
"""
from __future__ import annotations
import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
TABLES = ("access", "chat", "documents", "handoffs", "mail", "policy", "reminders", "signoffs", "staff", "tasks")
MONEY_LINE = re.compile(r"^[ \t]*([^|\n]+?)[ \t]*\|[ \t]*INR[ \t]*([0-9,]+)[ \t]*\|[ \t]*([^|\n]+?)[ \t]*$", re.I | re.M)


def parse_time(value):
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp has no UTC offset: {value}")
    return dt


def output_time(value):
    if value is None:
        return None
    return value.astimezone(IST).isoformat(timespec="minutes")


def load_jsonl(folder: Path, name: str):
    path = folder / f"{name}.jsonl"
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if line.strip():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON in {path.name}:{line_no}: {exc}") from exc
                if not isinstance(row, dict):
                    raise ValueError(f"Expected object in {path.name}:{line_no}")
                rows.append(row)
    return rows


def annualize(amount: int, unit: str) -> int:
    unit = unit.strip().lower()
    if unit == "month":
        return amount * 12
    if unit == "year":
        return amount
    # One-time amounts are not part of annual recurring spend.
    if unit == "once":
        return 0
    raise ValueError(f"Unknown price term: {unit!r}")


def parse_money_lines(text: str):
    parsed = {}
    for label, amount, unit in MONEY_LINE.findall(text or ""):
        key = " ".join(label.strip().lower().split())
        parsed[key] = (int(amount.replace(",", "")), unit.strip().lower())
    return parsed


def amount_for(lines, key, recurring=True):
    item = lines.get(key)
    if item is None:
        return 0
    amount, unit = item
    return annualize(amount, unit) if recurring else (amount if unit == "once" else 0)


def round_ratio_half_away(numerator: int, denominator: int) -> int:
    """Round numerator/denominator to nearest integer, exact halves away from 0."""
    if denominator <= 0:
        raise ValueError("Denominator must be positive")
    sign = -1 if numerator < 0 else 1
    n = abs(numerator)
    whole, remainder = divmod(n, denominator)
    if remainder * 2 >= denominator:
        whole += 1
    return sign * whole


def latest(rows, time_field: str, at):
    eligible = []
    for row in rows:
        value = row.get(time_field)
        if value and parse_time(value) <= at:
            eligible.append(row)
    if not eligible:
        return None
    return max(eligible, key=lambda row: (parse_time(row[time_field]), row.get("id", "")))


class RenewalEngine:
    def __init__(self, folder: Path):
        raw = {name: load_jsonl(folder, name) for name in TABLES}
        self.tables = raw
        self.tasks = {row["id"]: row for row in raw["tasks"]}
        self.documents = {row["id"]: row for row in raw["documents"]}
        self.staff_by_id = defaultdict(dict)
        self.staff_by_email = defaultdict(dict)
        for row in raw["staff"]:
            org = row["org"]
            self.staff_by_id[org][row["id"]] = row
            email = (row.get("email") or "").strip().lower()
            if email:
                self.staff_by_email[org][email] = row

        # Index all event rows by their trust boundary: organisation + room.
        self.by_room = {name: defaultdict(list) for name in TABLES if name != "staff" and name != "tasks"}
        for name in self.by_room:
            for row in raw[name]:
                self.by_room[name][(row.get("org"), row.get("room"))].append(row)
        for name, index in self.by_room.items():
            for rows in index.values():
                rows.sort(key=lambda r: (parse_time(r["at"]), r.get("id", "")))

    def rows(self, name, org, room):
        return self.by_room[name].get((org, room), ())

    def is_authorised(self, org, room, viewer, at):
        candidates = [r for r in self.rows("access", org, room)
                      if r.get("viewer") == viewer and parse_time(r["at"]) <= at]
        if not candidates:
            return False
        row = max(candidates, key=lambda r: (parse_time(r["at"]), r.get("id", "")))
        return row.get("state") == "grant"

    def agreement_data(self, task, qtime):
        org, room = task["org"], task["room"]
        contract = self.documents.get(task.get("source"))
        if not contract or contract.get("org") != org or contract.get("room") != room:
            return None
        if contract.get("kind") != "agreement" or contract.get("status") != "signed":
            return None
        if parse_time(contract["at"]) > qtime or parse_time(contract.get("effective") or contract["at"]) > qtime:
            return None

        text = contract.get("text", "")
        lot_match = re.search(r"\bSchedule\s+([A-Za-z0-9_-]+)\s*\.", text, re.I)
        sender_match = re.search(r"Only offers from\s+([^\s]+)\s+count\.", text, re.I)
        desk_match = re.search(r"Write to\s+([^\s]+)\s+before\s+(\d{4}-\d\d-\d\dT[^\s]+)", text, re.I)
        if not (lot_match and sender_match and desk_match):
            return None
        lot = lot_match.group(1)
        supplier_sender = sender_match.group(1).strip().lower()
        desk = desk_match.group(1).strip().rstrip(".,;")
        cutoff = parse_time(desk_match.group(2).rstrip(".,;"))

        base_lines = parse_money_lines(text)
        original = amount_for(base_lines, "fleet")
        current = original

        # For each amendment series, use the latest recorded signed copy
        # which was both recorded and effective at the question time.
        amendments_by_series = defaultdict(list)
        for doc in self.rows("documents", org, room):
            if doc.get("kind") != "amendment" or doc.get("parent") != contract["id"]:
                continue
            if doc.get("status") != "signed" or not doc.get("series"):
                continue
            if parse_time(doc["at"]) > qtime:
                continue
            if parse_time(doc.get("effective") or doc["at"]) > qtime:
                continue
            amendments_by_series[doc["series"]].append(doc)

        riders = []
        for series, items in amendments_by_series.items():
            chosen = max(items, key=lambda d: (parse_time(d["at"]), d.get("id", "")))
            riders.append(chosen["id"])
            lines = parse_money_lines(chosen.get("text", ""))
            current += amount_for(lines, "standby vehicles")
            current -= amount_for(lines, "service credit")

        return {
            "source": contract["id"],
            "riders": sorted(riders),
            "lot": lot,
            "desk": desk,
            "cutoff_dt": cutoff,
            "cutoff": output_time(cutoff),
            "supplier_sender": supplier_sender,
            "original": original,
            "current": current,
        }

    def price_data(self, task, agreement, qtime):
        if agreement is None:
            return None
        org, room = task["org"], task["room"]
        mail = self.rows("mail", org, room)
        by_doc = defaultdict(list)
        for message in mail:
            if message.get("delivery") != "received":
                continue
            if (message.get("sender") or "").strip().lower() != agreement["supplier_sender"]:
                continue
            if parse_time(message["at"]) > qtime:
                continue
            for doc_id in message.get("files", []):
                by_doc[doc_id].append(message)

        candidates = []
        for doc in self.rows("documents", org, room):
            if doc.get("kind") != "quotation" or doc.get("parent") != agreement["source"]:
                continue
            if doc.get("lot") != agreement["lot"] or doc.get("status") != "issued":
                continue
            if parse_time(doc["at"]) > qtime or parse_time(doc.get("effective") or doc["at"]) > qtime:
                continue
            access_ends = parse_time(doc.get("access_ends")) if doc.get("access_ends") else None
            if access_ends is not None and qtime >= access_ends:
                continue
            qualifying_letters = by_doc.get(doc["id"], [])
            if not qualifying_letters:
                continue
            letter = max(qualifying_letters, key=lambda m: (parse_time(m["at"]), m.get("id", "")))
            candidates.append((int(doc.get("revision") or 0), parse_time(letter["at"]), letter.get("id", ""), doc, letter))
        if not candidates:
            return None
        # Highest eligible revision wins. If repeated, the newest qualifying
        # supplier email for that revision is used as the citation.
        highest_revision = max(row[0] for row in candidates)
        chosen_rows = [row for row in candidates if row[0] == highest_revision]
        _, _, _, quote_doc, letter = max(chosen_rows, key=lambda row: (row[1], row[2], parse_time(row[3]["at"]), row[3]["id"]))

        lines = parse_money_lines(quote_doc.get("text", ""))
        annual = amount_for(lines, "fleet") + amount_for(lines, "dispatch")
        mobilisation = amount_for(lines, "mobilisation", recurring=False)
        increase = annual - agreement["current"]
        bps = round_ratio_half_away(increase * 10000, agreement["current"])
        year_one = annual + mobilisation
        return {
            "quote": quote_doc["id"],
            "letter": letter["id"],
            "annual": annual,
            "increase": increase,
            "bps": bps,
            "year_one": year_one,
            "_current": agreement["current"],
        }

    def approval_data(self, task, quote, price, qtime):
        org, room = task["org"], task["room"]
        policy = latest(self.rows("policy", org, room), "at", qtime)
        if not policy:
            return None
        if not quote or not price:
            return {
                "instruction": None, "paused": False, "policy": policy["id"],
                "vp": None, "finance": None, "over_limit": False, "cleared": False,
            }

        over_limit = (price["increase"] * 10000 > int(policy["max_bps"]) * price["_current"]) or price["year_one"] > int(policy["year_one_limit"])
        relevant = [s for s in self.rows("signoffs", org, room)
                    if s.get("quote") == quote["id"] and parse_time(s["at"]) <= qtime]
        vp_vote = latest([s for s in relevant if s.get("by") == policy.get("vp")], "at", qtime)
        finance_vote = latest([s for s in relevant if s.get("by") == policy.get("finance")], "at", qtime)

        vp_ok = bool(vp_vote) and (vp_vote.get("decision") == "exception" if over_limit else vp_vote.get("decision") in ("approved", "exception"))
        finance_ok = bool(finance_vote) and finance_vote.get("decision") == "cleared"
        cleared = vp_ok and finance_ok

        instructions = [c for c in self.rows("chat", org, room)
                        if c.get("writer") == policy.get("vp") and c.get("link") == task["id"] and parse_time(c["at"]) <= qtime]
        instruction = latest(instructions, "at", qtime)
        paused = bool(instruction and (instruction.get("text", "").lstrip().lower().startswith("pause supplier contact")))
        return {
            "instruction": instruction["id"] if instruction else None,
            "paused": paused,
            "policy": policy["id"],
            "vp": vp_vote["id"] if vp_vote else None,
            "finance": finance_vote["id"] if finance_vote else None,
            "over_limit": over_limit,
            "cleared": cleared,
        }

    def owner_at(self, task, at):
        org, room = task["org"], task["room"]
        handoffs = [h for h in self.rows("handoffs", org, room)
                    if h.get("task") == task["id"] and h.get("status") == "accepted" and parse_time(h["at"]) <= at]
        h = latest(handoffs, "at", at)
        return (h.get("to"), h.get("id")) if h else (task.get("owner"), None)

    def followup_data(self, task, agreement, qtime):
        if agreement is None:
            return None
        org, room = task["org"], task["room"]
        owner, handoff_id = self.owner_at(task, qtime)
        due = parse_time(task["due"])
        cutoff = agreement["cutoff_dt"]
        staff_email = self.staff_by_email[org]

        qualifying = []
        for message in self.rows("mail", org, room):
            sent_at = parse_time(message["at"])
            if sent_at > qtime or sent_at < parse_time(task["at"]) or sent_at >= cutoff:
                continue
            if message.get("delivery") != "delivered" or message.get("to", "").strip().lower() != agreement["desk"].lower():
                continue
            if not (message.get("body", "").startswith(f"HOLD {agreement['lot']} / ")):
                continue
            sender = staff_email.get((message.get("sender") or "").strip().lower())
            if not sender or sender.get("org") != org or not sender.get("active", False):
                continue
            owner_when_sent, _ = self.owner_at(task, sent_at)
            authorised_sender = sender["id"] == owner_when_sent or sender.get("role") == "lead"
            if authorised_sender:
                qualifying.append(message)
        receipt_message = min(qualifying, key=lambda m: (parse_time(m["at"]), m.get("id", ""))) if qualifying else None

        if receipt_message:
            state = "kept" if parse_time(receipt_message["at"]) <= due else "late"
            receipt = receipt_message["id"]
        else:
            receipt = None
            if qtime <= due:
                state = "open"
            elif qtime < cutoff:
                state = "overdue"
            else:
                state = "expired"

        return {
            "owner": owner,
            "handoff": handoff_id,
            "due": output_time(due),
            "state": state,
            "receipt": receipt,
            "receipt_dt": parse_time(receipt_message["at"]) if receipt_message else None,
        }

    def next_data(self, task, agreement, price, approval, followup, qtime):
        org, room = task["org"], task["room"]
        cutoff = agreement["cutoff_dt"]
        has_receipt = followup["receipt"] is not None
        expired = (not has_receipt) and qtime >= cutoff
        if has_receipt:
            action = "closed"
        elif expired:
            action = "escalate"
        elif approval and approval.get("paused"):
            action = "pause_contact"
        elif approval and approval.get("cleared"):
            action = "review_price"
        else:
            action = "request_hold"

        rems = [r for r in self.rows("reminders", org, room)
                if r.get("task") == task["id"] and parse_time(r["at"]) <= qtime]
        ledger_row = latest(rems, "at", qtime)
        ledger = ledger_row["id"] if ledger_row else None
        live = ledger_row if ledger_row and ledger_row.get("status") == "open" else None

        if has_receipt or expired:
            ring = None
            reminder_action = "cancel" if live else "none"
        else:
            desired_ring = parse_time(task["due"]) - timedelta(minutes=15)
            ring = output_time(desired_ring)
            if not live:
                reminder_action = "create"
            else:
                live_due = parse_time(live["due"])
                live_owner = live.get("owner")
                current_owner = followup["owner"]
                reminder_action = "keep" if live_owner == current_owner and live_due == desired_ring else "replace"

        return {
            "action": action,
            "reminder": reminder_action,
            "ring": ring,
            "ledger": ledger,
        }

    def answer(self, question):
        qid = question["id"]
        org = question["org"]
        qtime = parse_time(question["at"])
        task = self.tasks.get(question.get("task"))
        if not task or task.get("org") != org:
            return {"q": qid, "agreement": None, "price": None, "approval": None, "followup": None, "next": None}
        room = task["room"]
        if not self.is_authorised(org, room, question.get("viewer"), qtime):
            return {"q": qid, "agreement": None, "price": None, "approval": None, "followup": None, "next": None}

        agreement_full = self.agreement_data(task, qtime)
        if agreement_full is None:
            return {"q": qid, "agreement": None, "price": None, "approval": None, "followup": None, "next": None}
        price = self.price_data(task, agreement_full, qtime)
        # The kit guarantees an eligible quote. If a changed test removes it,
        # keep the missing price evidence explicit and avoid fabricating data.
        quote_doc = None
        if price:
            quote_doc = self.documents.get(price["quote"])
        approval = self.approval_data(task, quote_doc, price, qtime)
        followup = self.followup_data(task, agreement_full, qtime)
        next_group = self.next_data(task, agreement_full, price, approval, followup, qtime)

        agreement = {k: agreement_full[k] for k in ("source", "riders", "lot", "desk", "cutoff", "original", "current")}
        return {
            "q": qid,
            "agreement": agreement,
            "price": {k: v for k, v in price.items() if not k.startswith("_")} if price else None,
            "approval": approval,
            "followup": {k: followup[k] for k in ("owner", "handoff", "due", "state", "receipt")},
            "next": next_group,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Folder containing the Renewal JSONL files")
    parser.add_argument("--inspect", action="store_true", help="Print record counts")
    args = parser.parse_args()
    if args.inspect:
        for name in TABLES + ("questions",):
            count = sum(1 for _ in load_jsonl(args.folder, name))
            print(f"{name}: {count}")
        return
    engine = RenewalEngine(args.folder)
    for question in load_jsonl(args.folder, "questions"):
        result = engine.answer(question)
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
