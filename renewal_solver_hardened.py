#!/usr/bin/env python3
"""Hardened deterministic WorkElate Renewal challenge solver (Python 3.9+, stdlib only).

This module preserves the exact output schema and challenge semantics of
``renewal_solver.py`` while adding:
  - Quote-independent evaluation of VP chat pause instructions.
  - Strict task creation lower-bound checks (no pre-creation task leakage).
  - Fail-closed deterministic tie-breaking for simultaneous access events.
  - Safe handling of JSON null fields without swallowing invalid financial data.
  - Explicit validation diagnostics (``RenewalValidationError``) for zero/negative
    baselines, duplicate money lines, invalid units, non-numeric revisions,
    missing mandatory fields, malformed/ambiguous agreements, and bad timestamps.
  - Pre-parsed timestamps, ``bisect``-indexed per-room/entity lookups, parsed
    contract/money-line caching, and incremental single-record updates.

It only reads supplied JSONL records and never performs external network/API or
booking/email side effects.
"""
from __future__ import annotations

import argparse
import bisect
import copy
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))
TABLES = (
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
)

VALID_UNITS = frozenset(("month", "year", "once"))
RECURRING_LINE_KEYS = frozenset(("fleet", "dispatch", "standby vehicles", "service credit"))
ONCE_LINE_KEYS = frozenset(("mobilisation",))

# Pipe-delimited money lines inside contract/amendment/quotation text.
# Captures the raw INR token so malformed amounts fail loudly rather than
# silently failing to match.
MONEY_LINE = re.compile(
    r"^[ \t]*([^|\n]+?)[ \t]*\|[ \t]*INR[ \t]*([^|\n]+?)[ \t]*\|[ \t]*([^|\n]+?)[ \t]*$",
    re.I | re.M,
)
INT_AMOUNT_RE = re.compile(r"^[0-9][0-9,]*$")
EMAIL_RE = re.compile(r"^[^@\s<>()]+@[^@\s<>()]+\.[^@\s<>()]+$")
INT_REVISION_RE = re.compile(r"^[+-]?\d+$")

# Agreement clause extractors: tolerate harmless punctuation/whitespace/brackets
# while rejecting missing, malformed, or conflicting clauses.
LOT_CLAUSE_RE = re.compile(
    r"(?:^|(?<=[.!?\n\r]))[ \t]*Schedule\b\s*(?:[:#]\s*)?\(?([A-Za-z0-9_-]+)\)?(?=\s*(?:[.,;:\n\r)]|$))",
    re.I | re.M,
)
SUPPLIER_CLAUSE_RE = re.compile(
    r"\bOnly\s+offers\s+from\s+[<\"]?([^\s<>()\"]+)[>\"]?\s+count\b[.,;:]*",
    re.I,
)
DESK_CUTOFF_CLAUSE_RE = re.compile(
    r"\bWrite\s+to\s+[<\"]?([^\s<>()\"]+)[>\"]?\s+before\s+\(?(\d{4}-\d\d-\d\d[Tt ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|z|[+-]\d\d:?\d\d))\)?(?=\s|[.,;:]|$)",
    re.I,
)

# Python 3.9/3.10 compatible ISO-8601 timestamp normalizer.
ISO_TS_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[Tt ](\d{2}:\d{2}(?::\d{2})?)(?:\.(\d+))?(Z|z|[+-]\d{2}:?\d{2})$"
)


class RenewalValidationError(ValueError):
    """Raised when financial, temporal, identity, or structural validation fails."""


def parse_time(value: Any, *, context: str = "timestamp") -> datetime:
    """Parse an aware ISO-8601 timestamp in a Python 3.9+ compatible way."""
    if not isinstance(value, str) or not value.strip():
        raise RenewalValidationError(f"Missing or invalid ISO timestamp for {context}: {value!r}")
    raw = value.strip()
    m = ISO_TS_RE.match(raw)
    if m:
        date_part, time_part, frac, tz_part = m.groups()
        if tz_part in ("Z", "z"):
            tz_norm = "+00:00"
        elif len(tz_part) == 5 and ":" not in tz_part:
            tz_norm = f"{tz_part[:3]}:{tz_part[3:]}"
        else:
            tz_norm = tz_part
        frac_norm = ""
        if frac is not None:
            frac_norm = "." + (frac[:6].ljust(6, "0"))
        normalized = f"{date_part}T{time_part}{frac_norm}{tz_norm}"
        try:
            dt = datetime.fromisoformat(normalized)
        except ValueError as exc:
            raise RenewalValidationError(f"Invalid ISO timestamp for {context}: {value!r}") from exc
    else:
        try:
            candidate = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
            dt = datetime.fromisoformat(candidate)
        except ValueError as exc:
            raise RenewalValidationError(f"Invalid ISO timestamp for {context}: {value!r}") from exc

    if dt.tzinfo is None:
        raise RenewalValidationError(f"Timestamp has no UTC offset for {context}: {value!r}")
    return dt


def parse_optional_time(value: Any, *, context: str = "timestamp") -> datetime | None:
    """Parse an optional ISO timestamp, returning None only when absent or empty."""
    if value is None or value == "":
        return None
    return parse_time(value, context=context)


def output_time(value: datetime | None) -> str | None:
    """Format an aware datetime in IST to minute precision."""
    if value is None:
        return None
    return value.astimezone(IST).isoformat(timespec="minutes")


def _require_non_empty_str(row: dict[str, Any], field: str, *, context: str) -> str:
    val = row.get(field)
    if not isinstance(val, str) or not val.strip():
        raise RenewalValidationError(f"Missing mandatory field {field!r} in {context}")
    return val


def _require_int(value: Any, *, context: str) -> int:
    if isinstance(value, bool):
        raise RenewalValidationError(f"Expected integer, got bool in {context}: {value!r}")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and INT_REVISION_RE.match(value.strip()):
        return int(value.strip())
    raise RenewalValidationError(f"Expected integer in {context}: {value!r}")


def load_jsonl(folder: Path, name: str) -> list[dict[str, Any]]:
    path = folder / f"{name}.jsonl"
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if line.strip():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise RenewalValidationError(f"Invalid JSON in {path.name}:{line_no}: {exc}") from exc
                if not isinstance(row, dict):
                    raise RenewalValidationError(f"Expected JSON object in {path.name}:{line_no}")
                rows.append(row)
    return rows


def annualize(amount: int, unit: str, *, key: str = "", doc_id: str = "") -> int:
    unit_norm = unit.strip().lower()
    if unit_norm == "month":
        return amount * 12
    if unit_norm == "year":
        return amount
    if unit_norm == "once":
        if key in RECURRING_LINE_KEYS:
            raise RenewalValidationError(
                f"Recurring line {key!r} cannot use one-time unit 'once' in document {doc_id}"
            )
        return 0
    raise RenewalValidationError(f"Unknown price term {unit!r} in document {doc_id}")


def parse_money_lines(text: str | None, *, doc_id: str = "") -> dict[str, tuple[int, str]]:
    """Parse pipe-delimited INR lines and reject duplicate labels, bad amounts, or unknown units."""
    parsed: dict[str, tuple[int, str]] = {}
    for label, raw_amount, raw_unit in MONEY_LINE.findall(text or ""):
        key = " ".join(label.strip().lower().split())
        if not key:
            raise RenewalValidationError(f"Empty financial line label in document {doc_id}")
        if key in parsed:
            raise RenewalValidationError(f"Duplicate financial line label {key!r} in document {doc_id}")
        amt_str = raw_amount.strip()
        if not INT_AMOUNT_RE.match(amt_str):
            raise RenewalValidationError(
                f"Invalid INR amount {raw_amount!r} for line {key!r} in document {doc_id}"
            )
        unit = raw_unit.strip().lower()
        if unit not in VALID_UNITS:
            raise RenewalValidationError(
                f"Invalid price unit {raw_unit!r} for line {key!r} in document {doc_id}"
            )
        parsed[key] = (int(amt_str.replace(",", "")), unit)
    return parsed


def amount_for(
    lines: dict[str, tuple[int, str]],
    key: str,
    *,
    recurring: bool = True,
    doc_id: str = "",
) -> int:
    item = lines.get(key)
    if item is None:
        return 0
    amount, unit = item
    if recurring:
        return annualize(amount, unit, key=key, doc_id=doc_id)
    if unit != "once":
        raise RenewalValidationError(
            f"One-time line {key!r} must use unit 'once', got {unit!r}, in document {doc_id}"
        )
    return amount


def round_ratio_half_away(numerator: int, denominator: int) -> int:
    """Round numerator/denominator to nearest integer, exact halves away from 0."""
    if denominator <= 0:
        raise RenewalValidationError(f"Baseline annual cost must be positive, got {denominator}")
    sign = -1 if numerator < 0 else 1
    n = abs(numerator)
    whole, remainder = divmod(n, denominator)
    if remainder * 2 >= denominator:
        whole += 1
    return sign * whole


def parse_agreement_clauses(text: str, *, doc_id: str) -> tuple[str, str, str, datetime]:
    """Extract and validate schedule lot, supplier sender, booking desk, and cutoff."""
    lots = LOT_CLAUSE_RE.findall(text)
    if not lots:
        raise RenewalValidationError(f"Missing schedule code clause in agreement {doc_id}")
    if len(set(lots)) > 1:
        raise RenewalValidationError(f"Ambiguous schedule codes {lots!r} in agreement {doc_id}")
    lot = lots[0].strip()

    raw_senders = [s.rstrip(".,;:\"')") for s in SUPPLIER_CLAUSE_RE.findall(text)]
    valid_senders = [s for s in raw_senders if EMAIL_RE.match(s)]
    if not valid_senders:
        raise RenewalValidationError(f"Missing or invalid supplier sender clause in agreement {doc_id}")
    sender_norms = {s.lower() for s in valid_senders}
    if len(sender_norms) > 1:
        raise RenewalValidationError(f"Ambiguous supplier sender addresses in agreement {doc_id}")
    supplier_sender = next(iter(sender_norms))

    raw_desks = [
        (addr.rstrip(".,;:\"')"), ts_raw.rstrip(".,;:\"')"))
        for addr, ts_raw in DESK_CUTOFF_CLAUSE_RE.findall(text)
    ]
    valid_desks: list[tuple[str, datetime]] = []
    for addr, ts_raw in raw_desks:
        if not EMAIL_RE.match(addr):
            raise RenewalValidationError(f"Invalid booking desk email {addr!r} in agreement {doc_id}")
        cutoff_dt = parse_time(ts_raw, context=f"agreement {doc_id} cutoff")
        valid_desks.append((addr, cutoff_dt))
    if not valid_desks:
        raise RenewalValidationError(f"Missing or malformed booking desk/cutoff clause in agreement {doc_id}")
    if len({(addr.lower(), dt) for addr, dt in valid_desks}) > 1:
        raise RenewalValidationError(f"Ambiguous booking desk/cutoff clauses in agreement {doc_id}")
    desk, cutoff_dt = valid_desks[0]
    return lot, supplier_sender, desk, cutoff_dt


class TimeIndex:
    """Sorted event bucket supporting O(log k) visibility queries and temporal ordering."""

    __slots__ = ("dts", "keys", "entries", "has_out_of_order_at")

    def __init__(self) -> None:
        self.dts: list[datetime] = []
        self.keys: list[tuple[datetime, int, str]] = []
        # Each entry is (visible_at, business_at, tie, row_id, row).
        self.entries: list[tuple[datetime, datetime, int, str, dict[str, Any]]] = []
        self.has_out_of_order_at: bool = False

    def append_unsorted(
        self,
        dt: datetime,
        tie: int,
        row_id: str,
        row: dict[str, Any],
        *,
        visible_at: datetime | None = None,
    ) -> None:
        vis = visible_at if visible_at is not None and visible_at > dt else dt
        if vis != dt:
            self.has_out_of_order_at = True
        self.entries.append((vis, dt, tie, row_id, row))

    def finalize(self) -> None:
        self.entries.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
        self.dts = [item[0] for item in self.entries]
        self.keys = [(item[0], item[2], item[3]) for item in self.entries]

    def insert(
        self,
        dt: datetime,
        tie: int,
        row_id: str,
        row: dict[str, Any],
        *,
        visible_at: datetime | None = None,
    ) -> None:
        vis = visible_at if visible_at is not None and visible_at > dt else dt
        if vis != dt:
            self.has_out_of_order_at = True
        key = (vis, tie, row_id)
        # Search self.keys so dict payloads in self.entries are never compared.
        pos = bisect.bisect_right(self.keys, key)
        self.keys.insert(pos, key)
        self.dts.insert(pos, vis)
        self.entries.insert(pos, (vis, dt, tie, row_id, row))

    def remove(
        self,
        dt: datetime,
        tie: int,
        row_id: str,
        *,
        visible_at: datetime | None = None,
    ) -> bool:
        vis = visible_at if visible_at is not None and visible_at > dt else dt
        key = (vis, tie, row_id)
        pos = bisect.bisect_left(self.keys, key)
        if pos < len(self.keys) and self.keys[pos] == key:
            self.keys.pop(pos)
            self.dts.pop(pos)
            self.entries.pop(pos)
            return True
        return False

    def latest_le(self, at: datetime) -> dict[str, Any] | None:
        idx = bisect.bisect_right(self.dts, at)
        if idx == 0:
            return None
        if not self.has_out_of_order_at:
            return self.entries[idx - 1][4]
        chosen = max(self.entries[:idx], key=lambda item: (item[1], item[2], item[3]))
        return chosen[4]

    def slice_le(self, at: datetime) -> list[tuple[datetime, int, str, dict[str, Any]]]:
        idx = bisect.bisect_right(self.dts, at)
        visible = self.entries[:idx]
        if self.has_out_of_order_at:
            visible = sorted(visible, key=lambda item: (item[1], item[2], item[3]))
        return [(item[1], item[2], item[3], item[4]) for item in visible]

    def range_bounds(self, start_inclusive: datetime, end_inclusive: datetime) -> tuple[int, int]:
        if self.has_out_of_order_at:
            return 0, bisect.bisect_right(self.dts, end_inclusive)
        lo = bisect.bisect_left(self.dts, start_inclusive)
        hi = bisect.bisect_right(self.dts, end_inclusive)
        return lo, hi


class HardenedRenewalEngine:
    """Validated, bisect-indexed Renewal snapshot engine with incremental updates."""

    def __init__(self, folder: Path):
        self.tasks: dict[str, dict[str, Any]] = {}
        self.documents: dict[str, dict[str, Any]] = {}
        self.staff_by_email: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
            lambda: defaultdict(list)
        )

        # Pre-parsed datetime caches keyed by (table_name, row_id) or doc_id.
        self._task_times: dict[str, tuple[datetime, datetime]] = {}
        self._doc_times: dict[str, tuple[datetime, datetime, datetime | None]] = {}
        self._reminder_dues: dict[str, datetime | None] = {}

        # Temporal availability & versioned-entity tracking for safe incremental history.
        self._record_available_at: dict[tuple[str, str], datetime] = {}
        self._task_versions: dict[str, list[tuple[datetime | None, dict[str, Any], datetime, datetime]]] = {}
        self._staff_versions: dict[str, list[tuple[datetime | None, dict[str, Any]]]] = {}
        self._has_versioned_tasks: bool = False
        self._has_versioned_staff: bool = False

        # Parsed document content caches (invalidated cleanly on incremental update).
        self._money_cache: dict[str, dict[str, tuple[int, str]]] = {}
        self._agreement_clause_cache: dict[str, tuple[str, str, str, datetime]] = {}

        # Secondary indexes partitioned by trust boundary (org, room) and keys.
        self._access_idx: dict[tuple[str, str, str], TimeIndex] = defaultdict(TimeIndex)
        self._policy_idx: dict[tuple[str, str], TimeIndex] = defaultdict(TimeIndex)
        self._signoff_idx: dict[tuple[str, str, str, str], TimeIndex] = defaultdict(TimeIndex)
        self._chat_idx: dict[tuple[str, str, str, str], TimeIndex] = defaultdict(TimeIndex)
        self._handoff_idx: dict[tuple[str, str, str], TimeIndex] = defaultdict(TimeIndex)
        self._reminder_idx: dict[tuple[str, str, str], TimeIndex] = defaultdict(TimeIndex)
        self._amendments_by_parent: dict[tuple[str, str, str], TimeIndex] = defaultdict(TimeIndex)
        self._quotes_by_parent: dict[tuple[str, str, str], TimeIndex] = defaultdict(TimeIndex)
        self._received_mail_by_doc: dict[tuple[str, str, str], TimeIndex] = defaultdict(TimeIndex)
        self._delivered_mail_by_room: dict[tuple[str, str], TimeIndex] = defaultdict(TimeIndex)

        # Track seen record IDs per table for idempotent duplicate handling,
        # conflict detection, and clean record replacement.
        self._seen_rows: dict[str, dict[str, dict[str, Any]]] = {name: {} for name in TABLES}

        for name in TABLES:
            for row in load_jsonl(folder, name):
                self._ingest_row(
                    name,
                    row,
                    defer_sort=True,
                    allow_replace=False,
                    copy_row=False,
                    available_at=None,
                )

        for idx_map in (
            self._access_idx,
            self._policy_idx,
            self._signoff_idx,
            self._chat_idx,
            self._handoff_idx,
            self._reminder_idx,
            self._amendments_by_parent,
            self._quotes_by_parent,
            self._received_mail_by_doc,
            self._delivered_mail_by_room,
        ):
            for idx in idx_map.values():
                idx.finalize()

    def _add_to_index(
        self,
        index_obj: TimeIndex,
        dt: datetime,
        tie: int,
        row_id: str,
        row: dict[str, Any],
        *,
        defer_sort: bool,
        visible_at: datetime | None = None,
    ) -> None:
        if defer_sort:
            index_obj.append_unsorted(dt, tie, row_id, row, visible_at=visible_at)
        else:
            index_obj.insert(dt, tie, row_id, row, visible_at=visible_at)

    def _prepare_row(
        self, table_name: str, row: dict[str, Any], *, copy_row: bool
    ) -> dict[str, Any]:
        """Validate a row and parse all derived artifacts without mutating engine state."""
        if table_name not in self._seen_rows:
            raise RenewalValidationError(f"Unknown table name: {table_name!r}")
        if not isinstance(row, dict):
            raise RenewalValidationError(f"Expected object for {table_name} record")

        row_copy = copy.deepcopy(row) if copy_row else row
        row_id = _require_non_empty_str(row_copy, "id", context=table_name)
        org = _require_non_empty_str(row_copy, "org", context=f"{table_name}:{row_id}")

        if table_name == "staff":
            email = (row_copy.get("email") or "").strip().lower()
            return {"table": table_name, "id": row_id, "org": org, "row": row_copy, "email": email}

        room = _require_non_empty_str(row_copy, "room", context=f"{table_name}:{row_id}")
        at_dt = parse_time(row_copy.get("at"), context=f"{table_name}:{row_id}.at")
        prepared: dict[str, Any] = {
            "table": table_name,
            "id": row_id,
            "org": org,
            "room": room,
            "at_dt": at_dt,
            "row": row_copy,
        }

        if table_name == "tasks":
            due_dt = parse_time(row_copy.get("due"), context=f"tasks:{row_id}.due")
            _require_non_empty_str(row_copy, "owner", context=f"tasks:{row_id}")
            _require_non_empty_str(row_copy, "source", context=f"tasks:{row_id}")
            prepared["due_dt"] = due_dt
            return prepared

        if table_name == "access":
            viewer = _require_non_empty_str(row_copy, "viewer", context=f"access:{row_id}")
            state = _require_non_empty_str(row_copy, "state", context=f"access:{row_id}")
            # Fail-closed tie-breaking: on identical timestamps, any non-grant
            # state (such as "revoke") strictly outranks "grant".
            prepared["viewer"] = viewer
            prepared["tie"] = 0 if state == "grant" else 1
            return prepared

        if table_name == "documents":
            kind = _require_non_empty_str(row_copy, "kind", context=f"documents:{row_id}")
            status = _require_non_empty_str(row_copy, "status", context=f"documents:{row_id}")
            eff_dt = (
                parse_optional_time(row_copy.get("effective"), context=f"documents:{row_id}.effective")
                or at_dt
            )
            ends_dt = parse_optional_time(
                row_copy.get("access_ends"), context=f"documents:{row_id}.access_ends"
            )
            money_lines = None
            clauses = None
            if (kind in ("agreement", "amendment") and status == "signed") or (
                kind == "quotation" and status == "issued"
            ):
                money_lines = parse_money_lines(row_copy.get("text"), doc_id=row_id)
                if kind == "agreement":
                    text = row_copy.get("text")
                    if not isinstance(text, str) or not text.strip():
                        raise RenewalValidationError(f"Agreement {row_id} has empty or missing text")
                    clauses = parse_agreement_clauses(text, doc_id=row_id)
                    if "fleet" not in money_lines:
                        raise RenewalValidationError(f"Missing Fleet line in agreement {row_id}")
                    orig = amount_for(money_lines, "fleet", recurring=True, doc_id=row_id)
                    if orig <= 0:
                        raise RenewalValidationError(
                            f"Agreement {row_id} original Fleet annual cost must be positive, got {orig}"
                        )
                elif kind == "amendment":
                    amount_for(money_lines, "standby vehicles", recurring=True, doc_id=row_id)
                    amount_for(money_lines, "service credit", recurring=True, doc_id=row_id)
                elif kind == "quotation":
                    _require_int(row_copy.get("revision"), context=f"quotation:{row_id}.revision")
                    amount_for(money_lines, "fleet", recurring=True, doc_id=row_id)
                    amount_for(money_lines, "dispatch", recurring=True, doc_id=row_id)
                    amount_for(money_lines, "mobilisation", recurring=False, doc_id=row_id)

            parent = row_copy.get("parent")
            prepared.update(
                {
                    "kind": kind,
                    "eff_dt": eff_dt,
                    "ends_dt": ends_dt,
                    "parent": parent if isinstance(parent, str) and parent else None,
                    "money_lines": money_lines,
                    "clauses": clauses,
                }
            )
            return prepared

        if table_name == "mail":
            delivery = _require_non_empty_str(row_copy, "delivery", context=f"mail:{row_id}")
            files = row_copy.get("files")
            if files is not None and not isinstance(files, list):
                raise RenewalValidationError(f"Expected list or null for mail:{row_id}.files")
            unique_files: list[str] = []
            if delivery == "received" and files:
                seen_files: set[str] = set()
                for doc_id in files:
                    if isinstance(doc_id, str) and doc_id and doc_id not in seen_files:
                        seen_files.add(doc_id)
                        unique_files.append(doc_id)
            prepared["delivery"] = delivery
            prepared["unique_files"] = unique_files
            return prepared

        if table_name == "policy":
            _require_non_empty_str(row_copy, "vp", context=f"policy:{row_id}")
            _require_non_empty_str(row_copy, "finance", context=f"policy:{row_id}")
            _require_int(row_copy.get("max_bps"), context=f"policy:{row_id}.max_bps")
            _require_int(row_copy.get("year_one_limit"), context=f"policy:{row_id}.year_one_limit")
            return prepared

        if table_name == "signoffs":
            prepared["quote"] = _require_non_empty_str(row_copy, "quote", context=f"signoffs:{row_id}")
            prepared["by"] = _require_non_empty_str(row_copy, "by", context=f"signoffs:{row_id}")
            _require_non_empty_str(row_copy, "decision", context=f"signoffs:{row_id}")
            return prepared

        if table_name == "chat":
            prepared["writer"] = _require_non_empty_str(row_copy, "writer", context=f"chat:{row_id}")
            prepared["link"] = _require_non_empty_str(row_copy, "link", context=f"chat:{row_id}")
            return prepared

        if table_name == "handoffs":
            prepared["task"] = _require_non_empty_str(row_copy, "task", context=f"handoffs:{row_id}")
            _require_non_empty_str(row_copy, "to", context=f"handoffs:{row_id}")
            prepared["status"] = _require_non_empty_str(row_copy, "status", context=f"handoffs:{row_id}")
            return prepared

        if table_name == "reminders":
            prepared["task"] = _require_non_empty_str(row_copy, "task", context=f"reminders:{row_id}")
            status = _require_non_empty_str(row_copy, "status", context=f"reminders:{row_id}")
            due_dt = parse_optional_time(row_copy.get("due"), context=f"reminders:{row_id}.due")
            if status == "open":
                _require_non_empty_str(row_copy, "owner", context=f"reminders:{row_id}")
                if due_dt is None:
                    raise RenewalValidationError(f"Open reminder {row_id} is missing due timestamp")
            prepared["due_dt"] = due_dt
            return prepared

        raise RenewalValidationError(f"Unhandled table name: {table_name!r}")

    def _remove_row_artifacts(self, table_name: str, old_row: dict[str, Any]) -> None:
        """Remove all index entries and caches belonging to a previously ingested row."""
        row_id = old_row["id"]
        org = old_row["org"]
        old_vis = self._record_available_at.pop((table_name, row_id), None)

        if table_name == "staff":
            self._staff_versions.pop(row_id, None)
            email = (old_row.get("email") or "").strip().lower()
            if email and org in self.staff_by_email:
                bucket = self.staff_by_email[org].get(email)
                if bucket:
                    self.staff_by_email[org][email] = [r for r in bucket if r["id"] != row_id]
                    if not self.staff_by_email[org][email]:
                        del self.staff_by_email[org][email]
            return

        room = old_row["room"]
        if table_name == "tasks":
            self.tasks.pop(row_id, None)
            self._task_times.pop(row_id, None)
            self._task_versions.pop(row_id, None)
            return

        if table_name == "documents":
            old_times = self._doc_times.pop(row_id, None)
            self._money_cache.pop(row_id, None)
            self._agreement_clause_cache.pop(row_id, None)
            self.documents.pop(row_id, None)
            if old_times is not None:
                old_at_dt = old_times[0]
                old_parent = old_row.get("parent")
                old_kind = old_row.get("kind")
                if isinstance(old_parent, str) and old_parent:
                    if old_kind == "amendment":
                        idx = self._amendments_by_parent.get((org, room, old_parent))
                        if idx:
                            idx.remove(old_at_dt, 0, row_id, visible_at=old_vis)
                    elif old_kind == "quotation":
                        idx = self._quotes_by_parent.get((org, room, old_parent))
                        if idx:
                            idx.remove(old_at_dt, 0, row_id, visible_at=old_vis)
            return

        old_at_dt = parse_time(old_row["at"], context=f"{table_name}:{row_id}.old_at")

        if table_name == "access":
            old_tie = 0 if old_row.get("state") == "grant" else 1
            idx = self._access_idx.get((org, room, old_row["viewer"]))
            if idx:
                idx.remove(old_at_dt, old_tie, row_id, visible_at=old_vis)
            return

        if table_name == "mail":
            old_delivery = old_row.get("delivery")
            if old_delivery == "received":
                for doc_id in old_row.get("files") or ():
                    if isinstance(doc_id, str) and doc_id:
                        idx = self._received_mail_by_doc.get((org, room, doc_id))
                        if idx:
                            idx.remove(old_at_dt, 0, row_id, visible_at=old_vis)
            elif old_delivery == "delivered":
                idx = self._delivered_mail_by_room.get((org, room))
                if idx:
                    idx.remove(old_at_dt, 0, row_id, visible_at=old_vis)
            return

        if table_name == "policy":
            idx = self._policy_idx.get((org, room))
            if idx:
                idx.remove(old_at_dt, 0, row_id, visible_at=old_vis)
            return

        if table_name == "signoffs":
            idx = self._signoff_idx.get((org, room, old_row["quote"], old_row["by"]))
            if idx:
                idx.remove(old_at_dt, 0, row_id, visible_at=old_vis)
            return

        if table_name == "chat":
            idx = self._chat_idx.get((org, room, old_row["link"], old_row["writer"]))
            if idx:
                idx.remove(old_at_dt, 0, row_id, visible_at=old_vis)
            return

        if table_name == "handoffs":
            if old_row.get("status") == "accepted":
                idx = self._handoff_idx.get((org, room, old_row["task"]))
                if idx:
                    idx.remove(old_at_dt, 0, row_id, visible_at=old_vis)
            return

        if table_name == "reminders":
            self._reminder_dues.pop(row_id, None)
            idx = self._reminder_idx.get((org, room, old_row["task"]))
            if idx:
                idx.remove(old_at_dt, 0, row_id, visible_at=old_vis)

    def _commit_row(
        self,
        prep: dict[str, Any],
        *,
        defer_sort: bool,
        available_at: datetime | None = None,
    ) -> None:
        table_name = prep["table"]
        row_id = prep["id"]
        org = prep["org"]
        row = prep["row"]

        self._seen_rows[table_name][row_id] = row
        if available_at is not None:
            self._record_available_at[(table_name, row_id)] = available_at

        if table_name == "staff":
            email = prep["email"]
            if email:
                bucket = self.staff_by_email[org][email]
                if not any(r["id"] == row_id for r in bucket):
                    bucket.append(row)
            versions = self._staff_versions.setdefault(row_id, [])
            versions.append((available_at, row))
            if len(versions) > 1 or available_at is not None:
                self._has_versioned_staff = True
            return

        room = prep["room"]
        at_dt = prep["at_dt"]

        if table_name == "tasks":
            self.tasks[row_id] = row
            self._task_times[row_id] = (at_dt, prep["due_dt"])
            t_versions = self._task_versions.setdefault(row_id, [])
            t_versions.append((available_at, row, at_dt, prep["due_dt"]))
            if len(t_versions) > 1 or (available_at is not None and available_at > at_dt):
                self._has_versioned_tasks = True
            return

        if table_name == "access":
            self._add_to_index(
                self._access_idx[(org, room, prep["viewer"])],
                at_dt,
                prep["tie"],
                row_id,
                row,
                defer_sort=defer_sort,
                visible_at=available_at,
            )
            return

        if table_name == "documents":
            self.documents[row_id] = row
            self._doc_times[row_id] = (at_dt, prep["eff_dt"], prep["ends_dt"])
            if prep["money_lines"] is not None:
                self._money_cache[row_id] = prep["money_lines"]
            else:
                self._money_cache.pop(row_id, None)
            if prep["clauses"] is not None:
                self._agreement_clause_cache[row_id] = prep["clauses"]
            else:
                self._agreement_clause_cache.pop(row_id, None)
            parent = prep["parent"]
            if parent:
                if prep["kind"] == "amendment":
                    self._add_to_index(
                        self._amendments_by_parent[(org, room, parent)],
                        at_dt,
                        0,
                        row_id,
                        row,
                        defer_sort=defer_sort,
                        visible_at=available_at,
                    )
                elif prep["kind"] == "quotation":
                    self._add_to_index(
                        self._quotes_by_parent[(org, room, parent)],
                        at_dt,
                        0,
                        row_id,
                        row,
                        defer_sort=defer_sort,
                        visible_at=available_at,
                    )
            return

        if table_name == "mail":
            delivery = prep["delivery"]
            if delivery == "received":
                for doc_id in prep["unique_files"]:
                    self._add_to_index(
                        self._received_mail_by_doc[(org, room, doc_id)],
                        at_dt,
                        0,
                        row_id,
                        row,
                        defer_sort=defer_sort,
                        visible_at=available_at,
                    )
            elif delivery == "delivered":
                self._add_to_index(
                    self._delivered_mail_by_room[(org, room)],
                    at_dt,
                    0,
                    row_id,
                    row,
                    defer_sort=defer_sort,
                    visible_at=available_at,
                )
            return

        if table_name == "policy":
            self._add_to_index(
                self._policy_idx[(org, room)],
                at_dt,
                0,
                row_id,
                row,
                defer_sort=defer_sort,
                visible_at=available_at,
            )
            return

        if table_name == "signoffs":
            self._add_to_index(
                self._signoff_idx[(org, room, prep["quote"], prep["by"])],
                at_dt,
                0,
                row_id,
                row,
                defer_sort=defer_sort,
                visible_at=available_at,
            )
            return

        if table_name == "chat":
            self._add_to_index(
                self._chat_idx[(org, room, prep["link"], prep["writer"])],
                at_dt,
                0,
                row_id,
                row,
                defer_sort=defer_sort,
                visible_at=available_at,
            )
            return

        if table_name == "handoffs":
            if prep["status"] == "accepted":
                self._add_to_index(
                    self._handoff_idx[(org, room, prep["task"])],
                    at_dt,
                    0,
                    row_id,
                    row,
                    defer_sort=defer_sort,
                    visible_at=available_at,
                )
            return

        if table_name == "reminders":
            self._reminder_dues[row_id] = prep["due_dt"]
            self._add_to_index(
                self._reminder_idx[(org, room, prep["task"])],
                at_dt,
                0,
                row_id,
                row,
                defer_sort=defer_sort,
                visible_at=available_at,
            )

    def _ingest_row(
        self,
        table_name: str,
        row: dict[str, Any],
        *,
        defer_sort: bool,
        allow_replace: bool,
        copy_row: bool,
        available_at: datetime | None = None,
    ) -> None:
        # Validate and parse everything before checking or mutating state so any
        # validation failure leaves all indexes and caches completely untouched.
        prep = self._prepare_row(table_name, row, copy_row=copy_row)
        row_id = prep["id"]
        existing = self._seen_rows[table_name].get(row_id)
        if existing is not None:
            if existing == prep["row"]:
                return
            if not allow_replace:
                raise RenewalValidationError(
                    f"Conflicting duplicate record id {row_id!r} in {table_name}"
                )
            if available_at is not None and table_name in ("tasks", "staff"):
                # Append-only temporal versioning: keep prior version for earlier snapshots.
                if table_name == "tasks":
                    prev_versions = self._task_versions.get(row_id, [])
                    if prev_versions:
                        last_avail = prev_versions[-1][0]
                        if last_avail is not None and available_at < last_avail:
                            raise RenewalValidationError(
                                f"Out-of-order temporal replacement for tasks:{row_id}"
                            )
                elif table_name == "staff":
                    prev_versions = self._staff_versions.get(row_id, [])
                    if prev_versions:
                        last_avail = prev_versions[-1][0]
                        if last_avail is not None and available_at < last_avail:
                            raise RenewalValidationError(
                                f"Out-of-order temporal replacement for staff:{row_id}"
                            )
                self._commit_row(prep, defer_sort=defer_sort, available_at=available_at)
                return
            self._remove_row_artifacts(table_name, existing)
        self._commit_row(prep, defer_sort=defer_sort, available_at=available_at)

    def apply_record(
        self,
        table_name: str,
        row: dict[str, Any],
        *,
        replace: bool = True,
        available_at: datetime | None = None,
    ) -> None:
        """Atomically validate and insert or replace a record in all affected indexes and caches.

        Exact duplicate replays (identical ID and payload) are idempotent no-ops.
        When ``available_at`` is provided on ``tasks`` or ``staff`` replacements,
        previous versions are preserved in temporal history so earlier snapshots are
        never rewritten; on other event tables, ``available_at`` bounds visibility
        so backdated events cannot leak into earlier question timestamps.
        """
        self._ingest_row(
            table_name,
            row,
            defer_sort=False,
            allow_replace=replace,
            copy_row=True,
            available_at=available_at,
        )

    def _money_lines(self, doc: dict[str, Any]) -> dict[str, tuple[int, str]]:
        doc_id = doc["id"]
        cached = self._money_cache.get(doc_id)
        if cached is None:
            cached = parse_money_lines(doc.get("text"), doc_id=doc_id)
            self._money_cache[doc_id] = cached
        return cached

    def _agreement_clauses(self, contract: dict[str, Any]) -> tuple[str, str, str, datetime]:
        doc_id = contract["id"]
        cached = self._agreement_clause_cache.get(doc_id)
        if cached is None:
            text = contract.get("text")
            if not isinstance(text, str) or not text.strip():
                raise RenewalValidationError(f"Agreement {doc_id} has empty or missing text")
            cached = parse_agreement_clauses(text, doc_id=doc_id)
            self._agreement_clause_cache[doc_id] = cached
        return cached

    def is_authorised(self, org: str, room: str, viewer: Any, at: datetime) -> bool:
        if not isinstance(viewer, str) or not viewer:
            return False
        idx = self._access_idx.get((org, room, viewer))
        if not idx:
            return False
        row = idx.latest_le(at)
        return bool(row and row.get("state") == "grant")

    def _task_at(
        self, task_id: Any, at: datetime
    ) -> tuple[dict[str, Any], datetime, datetime] | None:
        if not isinstance(task_id, str) or not task_id:
            return None
        if not self._has_versioned_tasks:
            task = self.tasks.get(task_id)
            if task is None:
                return None
            t_at, t_due = self._task_times[task_id]
            return task, t_at, t_due
        versions = self._task_versions.get(task_id)
        if not versions:
            return None
        chosen = None
        for avail, row, t_at, t_due in versions:
            if avail is not None and avail > at:
                continue
            chosen = (row, t_at, t_due)
        return chosen

    def _staff_at(self, staff_id: Any, at: datetime) -> dict[str, Any] | None:
        """Return the latest record version for ``staff_id`` available by ``at``."""
        if not isinstance(staff_id, str) or not staff_id:
            return None
        if not self._has_versioned_staff:
            return self._seen_rows["staff"].get(staff_id)
        versions = self._staff_versions.get(staff_id)
        if not versions:
            return None
        chosen = None
        for avail, row in versions:
            if avail is not None and avail > at:
                continue
            chosen = row
        return chosen

    def agreement_data(self, task: dict[str, Any], qtime: datetime) -> dict[str, Any] | None:
        org, room = task["org"], task["room"]
        contract = self.documents.get(task["source"])
        if not contract or contract.get("org") != org or contract.get("room") != room:
            return None
        if contract.get("kind") != "agreement" or contract.get("status") != "signed":
            return None
        c_vis = self._record_available_at.get(("documents", contract["id"]))
        if c_vis is not None and c_vis > qtime:
            return None
        c_at, c_eff, _ = self._doc_times[contract["id"]]
        if c_at > qtime or c_eff > qtime:
            return None

        lot, supplier_sender, desk, cutoff = self._agreement_clauses(contract)
        base_lines = self._money_lines(contract)
        if "fleet" not in base_lines:
            raise RenewalValidationError(f"Missing Fleet line in agreement {contract['id']}")
        original = amount_for(base_lines, "fleet", recurring=True, doc_id=contract["id"])
        if original <= 0:
            raise RenewalValidationError(
                f"Agreement {contract['id']} original Fleet annual cost must be positive, got {original}"
            )
        current = original

        chosen_by_series: dict[str, dict[str, Any]] = {}
        amend_idx = self._amendments_by_parent.get((org, room, contract["id"]))
        if amend_idx:
            # Entries are sorted ascending by (at_dt, id), so later qualifying
            # items in a series overwrite earlier ones cleanly.
            for _, _, _, doc in amend_idx.slice_le(qtime):
                if doc.get("status") != "signed":
                    continue
                series = doc.get("series")
                if not isinstance(series, str) or not series:
                    continue
                _, eff_dt, _ = self._doc_times[doc["id"]]
                if eff_dt > qtime:
                    continue
                chosen_by_series[series] = doc

        riders: list[str] = []
        for chosen in chosen_by_series.values():
            riders.append(chosen["id"])
            lines = self._money_lines(chosen)
            current += amount_for(lines, "standby vehicles", recurring=True, doc_id=chosen["id"])
            current -= amount_for(lines, "service credit", recurring=True, doc_id=chosen["id"])

        if current <= 0:
            raise RenewalValidationError(
                f"Agreement {contract['id']} current annual cost after amendments must be positive, got {current}"
            )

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

    def price_data(
        self,
        task: dict[str, Any],
        agreement: dict[str, Any] | None,
        qtime: datetime,
    ) -> dict[str, Any] | None:
        if agreement is None:
            return None
        org, room = task["org"], task["room"]
        quote_idx = self._quotes_by_parent.get((org, room, agreement["source"]))
        if not quote_idx:
            return None

        best_key: tuple[int, datetime, str, datetime, str] | None = None
        best_doc: dict[str, Any] | None = None
        best_letter: dict[str, Any] | None = None
        expected_sender = agreement["supplier_sender"]

        for q_at, _, q_id, doc in quote_idx.slice_le(qtime):
            if doc.get("lot") != agreement["lot"] or doc.get("status") != "issued":
                continue
            _, eff_dt, ends_dt = self._doc_times[q_id]
            if eff_dt > qtime:
                continue
            if ends_dt is not None and qtime >= ends_dt:
                continue

            # Validate revision and money lines on matching active issued quotes.
            revision = _require_int(doc.get("revision"), context=f"quotation:{q_id}.revision")

            mail_idx = self._received_mail_by_doc.get((org, room, q_id))
            if not mail_idx:
                continue
            letter_entry = None
            eligible_mails = mail_idx.slice_le(qtime)
            for idx_pos in range(len(eligible_mails) - 1, -1, -1):
                m = eligible_mails[idx_pos][3]
                if (m.get("sender") or "").strip().lower() == expected_sender:
                    letter_entry = eligible_mails[idx_pos]
                    break
            if letter_entry is None:
                continue

            # Validate candidate quote money lines so corrupted attached offers fail loudly.
            self._money_lines(doc)
            l_at, _, l_id, letter = letter_entry
            cand_key = (revision, l_at, l_id, q_at, q_id)
            if best_key is None or cand_key > best_key:
                best_key = cand_key
                best_doc = doc
                best_letter = letter

        if best_doc is None or best_letter is None:
            return None

        lines = self._money_lines(best_doc)
        annual = amount_for(lines, "fleet", recurring=True, doc_id=best_doc["id"]) + amount_for(
            lines, "dispatch", recurring=True, doc_id=best_doc["id"]
        )
        mobilisation = amount_for(lines, "mobilisation", recurring=False, doc_id=best_doc["id"])
        increase = annual - agreement["current"]
        bps = round_ratio_half_away(increase * 10000, agreement["current"])
        year_one = annual + mobilisation
        return {
            "quote": best_doc["id"],
            "letter": best_letter["id"],
            "annual": annual,
            "increase": increase,
            "bps": bps,
            "year_one": year_one,
            "_current": agreement["current"],
        }

    def approval_data(
        self,
        task: dict[str, Any],
        quote: dict[str, Any] | None,
        price: dict[str, Any] | None,
        qtime: datetime,
    ) -> dict[str, Any] | None:
        org, room = task["org"], task["room"]
        policy_idx = self._policy_idx.get((org, room))
        policy = policy_idx.latest_le(qtime) if policy_idx else None
        if not policy:
            return None

        vp_id = policy["vp"]
        finance_id = policy["finance"]

        # Always evaluate the policy-designated VP's chat pause instruction
        # independently of whether an eligible quotation exists.
        chat_idx = self._chat_idx.get((org, room, task["id"], vp_id))
        instruction = chat_idx.latest_le(qtime) if chat_idx else None
        inst_text = (instruction.get("text") or "") if instruction else ""
        paused = bool(instruction and inst_text.lstrip().lower().startswith("pause supplier contact"))

        if not quote or not price:
            return {
                "instruction": instruction["id"] if instruction else None,
                "paused": paused,
                "policy": policy["id"],
                "vp": None,
                "finance": None,
                "over_limit": False,
                "cleared": False,
            }

        max_bps = _require_int(policy["max_bps"], context=f"policy:{policy['id']}.max_bps")
        year_one_limit = _require_int(
            policy["year_one_limit"], context=f"policy:{policy['id']}.year_one_limit"
        )
        over_limit = (price["increase"] * 10000 > max_bps * price["_current"]) or (
            price["year_one"] > year_one_limit
        )

        vp_idx = self._signoff_idx.get((org, room, quote["id"], vp_id))
        vp_vote = vp_idx.latest_le(qtime) if vp_idx else None
        fin_idx = self._signoff_idx.get((org, room, quote["id"], finance_id))
        finance_vote = fin_idx.latest_le(qtime) if fin_idx else None

        vp_ok = bool(vp_vote) and (
            vp_vote.get("decision") == "exception"
            if over_limit
            else vp_vote.get("decision") in ("approved", "exception")
        )
        finance_ok = bool(finance_vote) and finance_vote.get("decision") == "cleared"
        cleared = vp_ok and finance_ok

        return {
            "instruction": instruction["id"] if instruction else None,
            "paused": paused,
            "policy": policy["id"],
            "vp": vp_vote["id"] if vp_vote else None,
            "finance": finance_vote["id"] if finance_vote else None,
            "over_limit": over_limit,
            "cleared": cleared,
        }

    def owner_at(self, task: dict[str, Any], at: datetime) -> tuple[str, str | None]:
        org, room = task["org"], task["room"]
        handoff_idx = self._handoff_idx.get((org, room, task["id"]))
        h = handoff_idx.latest_le(at) if handoff_idx else None
        return (h["to"], h["id"]) if h else (task["owner"], None)

    def _resolve_active_staff_by_email(
        self, org: str, raw_email: str, *, at: datetime | None = None
    ) -> dict[str, Any] | None:
        """Resolve an active employee within ``org`` without selecting inactive/ambiguous identities."""
        email = raw_email.strip().lower()
        if not email:
            return None
        matches = self.staff_by_email[org].get(email)
        if not matches:
            return None

        if not self._has_versioned_staff or at is None:
            active_matches = [m for m in matches if m.get("org") == org and bool(m.get("active", False))]
        else:
            # Resolve each candidate staff_id's latest version available by ``at``.
            active_matches = []
            seen_ids: set[str] = set()
            for candidate in matches:
                sid = candidate["id"]
                if sid in seen_ids:
                    continue
                seen_ids.add(sid)
                versions = self._staff_versions.get(sid)
                chosen_ver = None
                if versions:
                    for avail, ver in versions:
                        if avail is not None and avail > at:
                            continue
                        chosen_ver = ver
                if (
                    chosen_ver is not None
                    and chosen_ver.get("org") == org
                    and (chosen_ver.get("email") or "").strip().lower() == email
                    and bool(chosen_ver.get("active", False))
                ):
                    active_matches.append(chosen_ver)

        if not active_matches:
            return None
        distinct_ids = {m["id"] for m in active_matches}
        if len(distinct_ids) > 1:
            raise RenewalValidationError(
                f"Ambiguous active staff identity for email {email!r} in org {org}: {sorted(distinct_ids)}"
            )
        return active_matches[0]

    def followup_data(
        self,
        task: dict[str, Any],
        agreement: dict[str, Any] | None,
        qtime: datetime,
    ) -> dict[str, Any] | None:
        if agreement is None:
            return None
        org, room = task["org"], task["room"]
        owner, handoff_id = self.owner_at(task, qtime)
        task_info = self._task_at(task["id"], qtime)
        task_at, due = (task_info[1], task_info[2]) if task_info else self._task_times[task["id"]]
        cutoff = agreement["cutoff_dt"]
        expected_desk = agreement["desk"].lower()
        hold_prefix = f"HOLD {agreement['lot']} / "

        receipt_message: dict[str, Any] | None = None
        receipt_dt: datetime | None = None
        mail_idx = self._delivered_mail_by_room.get((org, room))
        if mail_idx and qtime >= task_at and cutoff > task_at:
            if mail_idx.has_out_of_order_at:
                candidates = mail_idx.slice_le(qtime)
            else:
                lo, hi = mail_idx.range_bounds(task_at, qtime)
                candidates = [
                    (item[1], item[2], item[3], item[4]) for item in mail_idx.entries[lo:hi]
                ]
            for sent_at, _, _, message in candidates:
                if sent_at < task_at:
                    continue
                if sent_at >= cutoff:
                    break
                if (message.get("to") or "").strip().lower() != expected_desk:
                    continue
                if not (message.get("body") or "").startswith(hold_prefix):
                    continue
                sender = self._resolve_active_staff_by_email(
                    org, message.get("sender") or "", at=sent_at
                )
                if not sender:
                    continue
                owner_when_sent, _ = self.owner_at(task, sent_at)
                # Literal GUIDE.md rule: the reservation must be sent by the
                # then-owner or an active lead within the same organisation.
                if sender["id"] == owner_when_sent or sender.get("role") == "lead":
                    receipt_message = message
                    receipt_dt = sent_at
                    break

        if receipt_message is not None and receipt_dt is not None:
            state = "kept" if receipt_dt <= due else "late"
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
            "receipt_dt": receipt_dt,
        }

    def next_data(
        self,
        task: dict[str, Any],
        agreement: dict[str, Any],
        price: dict[str, Any] | None,
        approval: dict[str, Any] | None,
        followup: dict[str, Any],
        qtime: datetime,
    ) -> dict[str, Any]:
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

        rem_idx = self._reminder_idx.get((org, room, task["id"]))
        ledger_row = rem_idx.latest_le(qtime) if rem_idx else None
        ledger = ledger_row["id"] if ledger_row else None
        live = ledger_row if ledger_row and ledger_row.get("status") == "open" else None

        if has_receipt or expired:
            ring = None
            reminder_action = "cancel" if live else "none"
        else:
            task_info = self._task_at(task["id"], qtime)
            task_due = task_info[2] if task_info else self._task_times[task["id"]][1]
            desired_ring = task_due - timedelta(minutes=15)
            ring = output_time(desired_ring)
            if not live:
                reminder_action = "create"
            else:
                live_due = self._reminder_dues[live["id"]]
                live_owner = live.get("owner")
                current_owner = followup["owner"]
                reminder_action = (
                    "keep" if live_owner == current_owner and live_due == desired_ring else "replace"
                )

        return {
            "action": action,
            "reminder": reminder_action,
            "ring": ring,
            "ledger": ledger,
        }

    def answer(self, question: dict[str, Any]) -> dict[str, Any]:
        qid = _require_non_empty_str(question, "id", context="question")
        org = _require_non_empty_str(question, "org", context=f"question:{qid}")
        qtime = parse_time(question.get("at"), context=f"question:{qid}.at")
        task_info = self._task_at(question.get("task"), qtime)
        if not task_info or task_info[0].get("org") != org:
            return {
                "q": qid,
                "agreement": None,
                "price": None,
                "approval": None,
                "followup": None,
                "next": None,
            }

        task, task_at, _ = task_info
        if qtime < task_at:
            return {
                "q": qid,
                "agreement": None,
                "price": None,
                "approval": None,
                "followup": None,
                "next": None,
            }

        room = task["room"]
        if not self.is_authorised(org, room, question.get("viewer"), qtime):
            return {
                "q": qid,
                "agreement": None,
                "price": None,
                "approval": None,
                "followup": None,
                "next": None,
            }

        agreement_full = self.agreement_data(task, qtime)
        if agreement_full is None:
            return {
                "q": qid,
                "agreement": None,
                "price": None,
                "approval": None,
                "followup": None,
                "next": None,
            }

        price = self.price_data(task, agreement_full, qtime)
        quote_doc = self.documents.get(price["quote"]) if price else None
        approval = self.approval_data(task, quote_doc, price, qtime)
        followup = self.followup_data(task, agreement_full, qtime)
        assert followup is not None
        next_group = self.next_data(task, agreement_full, price, approval, followup, qtime)

        agreement = {
            k: agreement_full[k]
            for k in ("source", "riders", "lot", "desk", "cutoff", "original", "current")
        }
        return {
            "q": qid,
            "agreement": agreement,
            "price": {k: v for k, v in price.items() if not k.startswith("_")} if price else None,
            "approval": approval,
            "followup": {k: followup[k] for k in ("owner", "handoff", "due", "state", "receipt")},
            "next": next_group,
        }

    def _is_visible_at(self, table: str, row_id: str, row: dict[str, Any], qtime: datetime) -> bool:
        if "at" not in row:
            vis = self._record_available_at.get((table, row_id))
            return vis is None or vis <= qtime
        at_dt = parse_time(row["at"], context=f"{table}:{row_id}.at")
        avail = self._record_available_at.get((table, row_id))
        vis = avail if avail is not None and avail > at_dt else at_dt
        return vis <= qtime

    @staticmethod
    def _sanitize_trace_record(table: str, row: dict[str, Any]) -> dict[str, Any]:
        """Redact private content on withdrawn records while preserving minimal formal state."""
        if table == "signoffs" and row.get("decision") == "withdrawn":
            return {
                "id": row.get("id"),
                "quote": row.get("quote"),
                "by": row.get("by"),
                "decision": "withdrawn",
                "at": row.get("at"),
                "private_content_redacted": True,
            }
        if table == "documents" and row.get("status") == "withdrawn":
            return {
                "id": row.get("id"),
                "kind": row.get("kind"),
                "status": "withdrawn",
                "at": row.get("at"),
                "effective": row.get("effective"),
                "private_content_redacted": True,
            }
        return copy.deepcopy(row)

    def explain(self, question: dict[str, Any]) -> dict[str, Any]:
        """Produce a structured, temporally isolated explanation trace using shared solver rules."""
        qid = _require_non_empty_str(question, "id", context="question")
        org = _require_non_empty_str(question, "org", context=f"question:{qid}")
        qtime = parse_time(question.get("at"), context=f"question:{qid}.at")
        decision = self.answer(question)

        task_info = self._task_at(question.get("task"), qtime)
        if not task_info or task_info[0].get("org") != org:
            return {
                "q": qid,
                "at": question.get("at"),
                "authorized": False,
                "decision": decision,
                "claims": [],
                "summary_explanation": "Task is unavailable or outside caller organization.",
            }
        task, task_at, _ = task_info
        if qtime < task_at:
            return {
                "q": qid,
                "at": question.get("at"),
                "authorized": False,
                "decision": decision,
                "claims": [],
                "summary_explanation": "Task did not exist at question timestamp.",
            }
        room = task["room"]
        if not self.is_authorised(org, room, question.get("viewer"), qtime):
            return {
                "q": qid,
                "at": question.get("at"),
                "authorized": False,
                "decision": decision,
                "claims": [],
                "summary_explanation": "Viewer is not authorized for this room at question timestamp.",
            }

        claims: list[dict[str, Any]] = []
        ag = decision["agreement"]
        if ag is None:
            claims.append(
                {
                    "group": "agreement",
                    "claim": "Signed effective base agreement must exist for the task source.",
                    "rules_applied": ["agreement.kind == 'agreement'", "agreement.status == 'signed'", "at <= qtime", "effective <= qtime"],
                    "supporting_records": [],
                    "rejected_candidates": [],
                    "conclusion": "No signed effective agreement is available at question time.",
                }
            )
            return {
                "q": qid,
                "at": question.get("at"),
                "authorized": True,
                "decision": decision,
                "claims": claims,
                "summary_explanation": "Authorized viewer, but no signed effective agreement exists at question time.",
            }

        # 1. Agreement & Amendments Trace
        contract = self.documents[ag["source"]]
        c_at, c_eff, _ = self._doc_times[contract["id"]]
        ag_supporting = [
            {
                "record_id": contract["id"],
                "table": "documents",
                "record_type": "agreement",
                "recorded_at": output_time(c_at),
                "effective_at": output_time(c_eff),
                "is_effective_at_question": c_eff <= qtime,
                "why_qualified": f"Signed base agreement establishing lot {ag['lot']}, authorized sender, desk {ag['desk']}, cutoff {ag['cutoff']}, and Fleet INR {ag['original']:,}/yr.",
            }
        ]
        chosen_riders = set(ag["riders"])
        for rider_id in ag["riders"]:
            rdoc = self.documents[rider_id]
            r_at, r_eff, _ = self._doc_times[rider_id]
            ag_supporting.append(
                {
                    "record_id": rider_id,
                    "table": "documents",
                    "record_type": "amendment",
                    "recorded_at": output_time(r_at),
                    "effective_at": output_time(r_eff),
                    "is_effective_at_question": r_eff <= qtime,
                    "why_qualified": f"Latest signed effective amendment in series {rdoc.get('series')} at question time.",
                }
            )
        ag_rejected = []
        amend_idx = self._amendments_by_parent.get((org, room, ag["source"]))
        if amend_idx:
            for a_at, _, a_id, adoc in amend_idx.slice_le(qtime):
                if a_id in chosen_riders:
                    continue
                _, a_eff, _ = self._doc_times[a_id]
                if adoc.get("status") != "signed":
                    code = "STATUS_NOT_SIGNED"
                    reason = f"Amendment status is {adoc.get('status')!r}, not 'signed'."
                elif not adoc.get("series"):
                    code = "MISSING_SERIES"
                    reason = "Amendment lacks a series identifier."
                elif a_eff > qtime:
                    code = "NOT_YET_EFFECTIVE"
                    reason = f"Recorded at {output_time(a_at)}, but effective date {output_time(a_eff)} is after question time."
                else:
                    code = "SUPERSEDED_BY_NEWER_AMENDMENT"
                    reason = f"Superseded by a newer signed effective copy in series {adoc.get('series')}."
                ag_rejected.append(
                    {
                        "record_id": a_id,
                        "table": "documents",
                        "record_type": "amendment",
                        "recorded_at": output_time(a_at),
                        "effective_at": output_time(a_eff),
                        "is_effective_at_question": a_eff <= qtime,
                        "reason_code": code,
                        "reason": reason,
                    }
                )
        claims.append(
            {
                "group": "agreement",
                "claim": "Identify signed agreement, effective riders, schedule lot, desk, cut-off, and current annual baseline.",
                "rules_applied": [
                    "contract.status == 'signed' and recorded/effective <= qtime",
                    "latest signed effective amendment per series",
                    "current = original Fleet + Standby vehicles - Service credit",
                ],
                "supporting_records": ag_supporting,
                "rejected_candidates": ag_rejected,
                "conclusion": f"Lot {ag['lot']} via {ag['desk']} before {ag['cutoff']}; original INR {ag['original']:,}/yr, current INR {ag['current']:,}/yr with riders {ag['riders']}.",
            }
        )

        # 2. Price Trace
        pr = decision["price"]
        agreement_full = self.agreement_data(task, qtime)
        assert agreement_full is not None
        expected_sender = agreement_full["supplier_sender"]
        pr_supporting = []
        if pr:
            qdoc = self.documents[pr["quote"]]
            q_at, q_eff, _ = self._doc_times[qdoc["id"]]
            lmail = self._seen_rows["mail"][pr["letter"]]
            l_at = parse_time(lmail["at"])
            pr_supporting.extend(
                [
                    {
                        "record_id": qdoc["id"],
                        "table": "documents",
                        "record_type": "quotation",
                        "recorded_at": output_time(q_at),
                        "effective_at": output_time(q_eff),
                        "is_effective_at_question": q_eff <= qtime,
                        "why_qualified": f"Highest qualifying revision ({qdoc.get('revision')}) on lot {ag['lot']}; Fleet + Dispatch = INR {pr['annual']:,}/yr, year one = INR {pr['year_one']:,}.",
                    },
                    {
                        "record_id": lmail["id"],
                        "table": "mail",
                        "record_type": "supplier_email",
                        "recorded_at": output_time(l_at),
                        "effective_at": output_time(l_at),
                        "is_effective_at_question": True,
                        "why_qualified": f"Received from contract-authorized supplier {expected_sender} attaching {qdoc['id']}.",
                    },
                ]
            )
        pr_rejected = []
        quote_idx = self._quotes_by_parent.get((org, room, ag["source"]))
        if quote_idx:
            for q_at, _, q_id, qdoc in quote_idx.slice_le(qtime):
                if pr and q_id == pr["quote"]:
                    continue
                _, q_eff, q_ends = self._doc_times[q_id]
                mail_idx = self._received_mail_by_doc.get((org, room, q_id))
                has_auth_mail = False
                wrong_senders: list[str] = []
                if mail_idx:
                    for _, _, _, m in mail_idx.slice_le(qtime):
                        s = (m.get("sender") or "").strip().lower()
                        if s == expected_sender:
                            has_auth_mail = True
                        elif s:
                            wrong_senders.append(s)
                if qdoc.get("status") != "issued":
                    code = "QUOTATION_NOT_ISSUED"
                    reason = f"Quotation status is {qdoc.get('status')!r}, not 'issued'."
                elif qdoc.get("lot") != ag["lot"]:
                    code = "WRONG_QUOTATION_LOT"
                    reason = f"Quotation lot {qdoc.get('lot')!r} does not match agreement lot {ag['lot']!r}."
                elif q_eff > qtime:
                    code = "NOT_YET_EFFECTIVE"
                    reason = f"Effective timestamp {output_time(q_eff)} is after question time."
                elif q_ends is not None and qtime >= q_ends:
                    code = "ACCESS_ENDED"
                    reason = f"Quotation access ended at {output_time(q_ends)}."
                elif not has_auth_mail:
                    code = "NO_QUALIFYING_SUPPLIER_EMAIL"
                    if wrong_senders:
                        reason = f"Attached only to emails from non-authorized sender(s) {sorted(set(wrong_senders))} instead of {expected_sender}."
                    else:
                        reason = f"Not attached to any received email from {expected_sender} by question time."
                else:
                    code = "SUPERSEDED_BY_HIGHER_REVISION"
                    reason = f"Superseded by higher-revision/newer qualifying offer {pr['quote'] if pr else ''}."
                pr_rejected.append(
                    {
                        "record_id": q_id,
                        "table": "documents",
                        "record_type": "quotation",
                        "recorded_at": output_time(q_at),
                        "effective_at": output_time(q_eff),
                        "is_effective_at_question": q_eff <= qtime,
                        "reason_code": code,
                        "reason": reason,
                    }
                )
        # Also report received supplier-like emails visible at <= qtime that were rejected.
        for m_id, m in self._seen_rows["mail"].items():
            if m.get("org") != org or m.get("room") != room or m.get("delivery") != "received":
                continue
            if pr and m_id == pr["letter"]:
                continue
            if not self._is_visible_at("mail", m_id, m, qtime):
                continue
            files = [f for f in (m.get("files") or ()) if isinstance(f, str)]
            if not files:
                continue
            m_sender = (m.get("sender") or "").strip().lower()
            m_at = parse_time(m["at"])
            if m_sender != expected_sender:
                pr_rejected.append(
                    {
                        "record_id": m_id,
                        "table": "mail",
                        "record_type": "received_email",
                        "recorded_at": output_time(m_at),
                        "effective_at": output_time(m_at),
                        "is_effective_at_question": True,
                        "reason_code": "WRONG_SUPPLIER_SENDER",
                        "reason": f"Sender {m_sender!r} does not match contract-authorized supplier {expected_sender!r}.",
                    }
                )
        claims.append(
            {
                "group": "price",
                "claim": "Select highest-revision eligible quotation and compute annual spend, increase, bps, and year-one total.",
                "rules_applied": [
                    "issued + effective + unexpired quotation on parent & exact lot",
                    "attached to received mail from contract-authorized supplier sender",
                    "annual = Fleet + Dispatch; year_one = annual + Mobilisation; bps = round_half_away(10000 * increase / current)",
                ],
                "supporting_records": pr_supporting,
                "rejected_candidates": pr_rejected,
                "conclusion": (
                    f"Quote {pr['quote']} (letter {pr['letter']}): annual INR {pr['annual']:,}, increase INR {pr['increase']:,} ({pr['bps']} bps), year one INR {pr['year_one']:,}."
                    if pr
                    else "No eligible quotation available at question time."
                ),
            }
        )

        # 3. Approval Trace (respecting withdrawn privacy redaction)
        ap = decision["approval"]
        ap_supporting = []
        ap_rejected = []
        if ap:
            pol = self._seen_rows["policy"][ap["policy"]]
            p_at = parse_time(pol["at"])
            ap_supporting.append(
                {
                    "record_id": pol["id"],
                    "table": "policy",
                    "record_type": "policy",
                    "recorded_at": output_time(p_at),
                    "effective_at": output_time(p_at),
                    "is_effective_at_question": True,
                    "why_qualified": f"Latest room policy (max_bps={pol['max_bps']}, year_one_limit=INR {int(pol['year_one_limit']):,}, vp={pol['vp']}, finance={pol['finance']}).",
                }
            )
            for role_key, rtype in (("finance", "finance_signoff"), ("vp", "vp_signoff")):
                sid = ap.get(role_key)
                if sid:
                    srow = self._sanitize_trace_record("signoffs", self._seen_rows["signoffs"][sid])
                    s_at = parse_time(srow["at"])
                    ap_supporting.append(
                        {
                            "record_id": sid,
                            "table": "signoffs",
                            "record_type": rtype,
                            "recorded_at": output_time(s_at),
                            "effective_at": output_time(s_at),
                            "is_effective_at_question": True,
                            "decision": srow.get("decision"),
                            "private_content_redacted": bool(srow.get("private_content_redacted", False)),
                            "why_qualified": f"Latest {role_key} officer sign-off on winning quote with formal decision '{srow.get('decision')}'.",
                        }
                    )
            if ap.get("instruction"):
                crow = self._seen_rows["chat"][ap["instruction"]]
                c_at = parse_time(crow["at"])
                ap_supporting.append(
                    {
                        "record_id": crow["id"],
                        "table": "chat",
                        "record_type": "vp_instruction",
                        "recorded_at": output_time(c_at),
                        "effective_at": output_time(c_at),
                        "is_effective_at_question": True,
                        "why_qualified": f"Latest chat by policy VP on task; paused={ap['paused']}.",
                    }
                )
            for s_id, srow in self._seen_rows["signoffs"].items():
                if srow.get("org") != org or srow.get("room") != room:
                    continue
                if s_id in (ap.get("vp"), ap.get("finance")):
                    continue
                if not self._is_visible_at("signoffs", s_id, srow, qtime):
                    continue
                clean_s = self._sanitize_trace_record("signoffs", srow)
                s_at = parse_time(clean_s["at"])
                if not pr or clean_s.get("quote") != pr["quote"]:
                    code = "DIFFERENT_QUOTE"
                    reason = f"Sign-off targets quote {clean_s.get('quote')} rather than active quote {pr['quote'] if pr else 'none'}."
                elif clean_s.get("by") not in (pol["vp"], pol["finance"]):
                    code = "NOT_POLICY_DESIGNATED_OFFICER"
                    reason = f"Signer {clean_s.get('by')} is not the active policy's designated VP or Finance officer."
                else:
                    code = "SUPERSEDED_BY_NEWER_SIGNOFF"
                    reason = "Superseded by a newer sign-off from the same policy officer."
                ap_rejected.append(
                    {
                        "record_id": s_id,
                        "table": "signoffs",
                        "record_type": "signoff",
                        "recorded_at": output_time(s_at),
                        "effective_at": output_time(s_at),
                        "is_effective_at_question": True,
                        "decision": clean_s.get("decision"),
                        "private_content_redacted": bool(clean_s.get("private_content_redacted", False)),
                        "reason_code": code,
                        "reason": reason,
                    }
                )
        claims.append(
            {
                "group": "approval",
                "claim": "Determine policy limits, officer approvals, and whether VP paused supplier contact.",
                "rules_applied": [
                    "latest room policy <= qtime",
                    "Finance must say 'cleared'; VP must say 'exception' if over_limit else 'approved'|'exception'",
                    "latest VP task chat starting with 'Pause supplier contact' sets paused=true",
                ],
                "supporting_records": ap_supporting,
                "rejected_candidates": ap_rejected,
                "conclusion": (
                    f"over_limit={ap['over_limit']}, cleared={ap['cleared']}, paused={ap['paused']} (policy {ap['policy']})."
                    if ap
                    else "No room policy exists at question time."
                ),
            }
        )

        # 4. Followup & Outbound Mail Candidate Trace
        fu = decision["followup"]
        fu_supporting = []
        if fu.get("handoff"):
            hrow = self._seen_rows["handoffs"][fu["handoff"]]
            h_at = parse_time(hrow["at"])
            fu_supporting.append(
                {
                    "record_id": hrow["id"],
                    "table": "handoffs",
                    "record_type": "handoff",
                    "recorded_at": output_time(h_at),
                    "effective_at": output_time(h_at),
                    "is_effective_at_question": True,
                    "why_qualified": f"Latest accepted handoff assigning ownership to {fu['owner']}.",
                }
            )
        if fu.get("receipt"):
            rrow = self._seen_rows["mail"][fu["receipt"]]
            r_at = parse_time(rrow["at"])
            fu_supporting.append(
                {
                    "record_id": rrow["id"],
                    "table": "mail",
                    "record_type": "reservation_receipt",
                    "recorded_at": output_time(r_at),
                    "effective_at": output_time(r_at),
                    "is_effective_at_question": True,
                    "why_qualified": f"Earliest qualifying delivered 'HOLD {ag['lot']} / ' email to {ag['desk']} from authorized sender before cut-off.",
                }
            )

        fu_rejected = []
        expected_desk = ag["desk"].lower()
        hold_prefix = f"HOLD {ag['lot']} / "
        cutoff_dt = agreement_full["cutoff_dt"]
        for m_id, msg in sorted(
            self._seen_rows["mail"].items(),
            key=lambda kv: (parse_time(kv[1]["at"]), kv[0]),
        ):
            if msg.get("org") != org or msg.get("room") != room:
                continue
            if fu.get("receipt") == m_id:
                continue
            delivery = msg.get("delivery")
            if delivery == "received":
                continue
            if not self._is_visible_at("mail", m_id, msg, qtime):
                continue
            sent_at = parse_time(msg["at"])
            body = msg.get("body") or ""
            to_addr = (msg.get("to") or "").strip().lower()
            if delivery == "draft":
                code = "MAIL_NOT_DELIVERED_DRAFT"
                reason = "Email is an unsent draft; drafts do not reserve capacity."
            elif delivery == "bounced":
                code = "MAIL_NOT_DELIVERED_BOUNCED"
                reason = "Email bounced and was never delivered to the supplier."
            elif delivery != "delivered":
                code = "MAIL_NOT_DELIVERED"
                reason = f"Delivery state is {delivery!r}, not 'delivered'."
            elif sent_at < task_at:
                code = "SENT_BEFORE_TASK_CREATED"
                reason = "Sent before the follow-up task existed."
            elif sent_at >= cutoff_dt:
                code = "SENT_AFTER_CUTOFF"
                reason = f"Sent at/after supplier cut-off {ag['cutoff']}."
            elif to_addr != expected_desk:
                code = "WRONG_BOOKING_DESK"
                reason = f"Sent to {msg.get('to')!r} instead of booking desk {ag['desk']!r}."
            elif not body.startswith(hold_prefix):
                if body.startswith("HOLD "):
                    code = "WRONG_LOT_IN_HOLD"
                    reason = f"HOLD message specifies wrong lot prefix instead of '{hold_prefix}'."
                else:
                    code = "MISSING_HOLD_PREFIX"
                    reason = f"Body does not begin with required '{hold_prefix}' prefix."
            else:
                sender = self._resolve_active_staff_by_email(org, msg.get("sender") or "", at=sent_at)
                if not sender:
                    code = "INACTIVE_OR_UNKNOWN_SENDER"
                    reason = f"Sender {msg.get('sender')!r} is not an active employee in org {org}."
                else:
                    owner_when_sent, _ = self.owner_at(task, sent_at)
                    if sender["id"] != owner_when_sent and sender.get("role") != "lead":
                        code = "UNAUTHORIZED_RESERVATION_SENDER"
                        reason = f"Sender {sender['id']} ({sender.get('role')}) was neither task owner {owner_when_sent} nor procurement lead at send time."
                    else:
                        code = "SUPERSEDED_BY_EARLIER_RECEIPT"
                        reason = f"Valid HOLD delivered after earlier receipt {fu.get('receipt')}."
            fu_rejected.append(
                {
                    "record_id": m_id,
                    "table": "mail",
                    "record_type": f"mail_{delivery}",
                    "recorded_at": output_time(sent_at),
                    "effective_at": output_time(sent_at),
                    "is_effective_at_question": True,
                    "reason_code": code,
                    "reason": reason,
                }
            )
        # Also show proposed handoffs visible at <= qtime as rejected ownership transfers
        for h_id, hrow in self._seen_rows["handoffs"].items():
            if hrow.get("org") != org or hrow.get("room") != room or hrow.get("task") != task["id"]:
                continue
            if hrow.get("status") == "accepted":
                continue
            if not self._is_visible_at("handoffs", h_id, hrow, qtime):
                continue
            h_at = parse_time(hrow["at"])
            fu_rejected.append(
                {
                    "record_id": h_id,
                    "table": "handoffs",
                    "record_type": "handoff",
                    "recorded_at": output_time(h_at),
                    "effective_at": output_time(h_at),
                    "is_effective_at_question": True,
                    "reason_code": "HANDOFF_NOT_ACCEPTED",
                    "reason": f"Handoff status is {hrow.get('status')!r}; only 'accepted' transfers ownership.",
                }
            )
        claims.append(
            {
                "group": "followup",
                "claim": "Verify current owner and whether a valid HOLD reservation reached the booking desk before cut-off.",
                "rules_applied": [
                    "owner = latest accepted handoff <= qtime else task.owner",
                    "receipt = earliest delivered mail to exact desk starting with 'HOLD <lot> / ' from then-owner or org lead in [task.at, cutoff)",
                ],
                "supporting_records": fu_supporting,
                "rejected_candidates": fu_rejected,
                "conclusion": f"Owner {fu['owner']}, state={fu['state']}, receipt={fu['receipt']}.",
            }
        )

        # 5. Next Action & Reminder Trace
        nx = decision["next"]
        nx_supporting = []
        if nx.get("ledger"):
            lrow = self._seen_rows["reminders"][nx["ledger"]]
            l_at = parse_time(lrow["at"])
            nx_supporting.append(
                {
                    "record_id": lrow["id"],
                    "table": "reminders",
                    "record_type": "reminder",
                    "recorded_at": output_time(l_at),
                    "effective_at": output_time(l_at),
                    "is_effective_at_question": True,
                    "why_qualified": f"Latest reminder row (status={lrow.get('status')}, owner={lrow.get('owner')}, due={lrow.get('due')}).",
                }
            )
        claims.append(
            {
                "group": "next",
                "claim": "Select next recommended action by strict precedence and reconcile single-reminder state.",
                "rules_applied": [
                    "action precedence: closed -> escalate -> pause_contact -> review_price -> request_hold",
                    "one reminder per task: ring = due - 15m (or null if receipt/expired); cancel/none/create/keep/replace",
                ],
                "supporting_records": nx_supporting,
                "rejected_candidates": [],
                "conclusion": f"Recommended action '{nx['action']}' with reminder='{nx['reminder']}' (ring={nx['ring']}).",
            }
        )

        return {
            "q": qid,
            "at": question.get("at"),
            "authorized": True,
            "decision": decision,
            "claims": claims,
            "summary_explanation": (
                f"Action '{nx['action']}': reservation state '{fu['state']}' (owner {fu['owner']}), "
                f"approval cleared={ap['cleared'] if ap else None}, paused={ap['paused'] if ap else None}."
            ),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Folder containing the Renewal JSONL files")
    parser.add_argument("--inspect", action="store_true", help="Print record counts")
    args = parser.parse_args()
    try:
        if args.inspect:
            for name in TABLES + ("questions",):
                count = sum(1 for _ in load_jsonl(args.folder, name))
                print(f"{name}: {count}")
            return 0
        engine = HardenedRenewalEngine(args.folder)
        for question in load_jsonl(args.folder, "questions"):
            result = engine.answer(question)
            print(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
        return 0
    except RenewalValidationError as exc:
        print(f"Validation error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
