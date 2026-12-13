"""Authorized Evidence, Explainability Trace, and Temporal Timeline service."""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pipeline_runner
from renewal_solver_hardened import output_time, parse_time

from backend.app.registry import (
    AuthorizationDeniedError,
    EngineRegistry,
    ManagedDataset,
    QuestionNotFoundError,
)


def _authorize_question(
    managed: ManagedDataset, question_id: str
) -> tuple[dict[str, Any], dict[str, Any], datetime]:
    """Fail-closed authorization guard matching HardenedRenewalEngine trust rules."""
    q = managed.questions_by_id.get(question_id)
    if q is None:
        raise QuestionNotFoundError(
            f"Question {question_id!r} not found in dataset {managed.name!r}"
        )

    qtime = parse_time(q["at"], context=f"questions:{q['id']}.at")
    task_info = managed.engine._task_at(q.get("task"), qtime)
    if not task_info or task_info[0].get("org") != q.get("org"):
        raise AuthorizationDeniedError("Question task does not exist in caller organization")

    task, task_at, _ = task_info
    if qtime < task_at:
        raise AuthorizationDeniedError("Task was not yet created at question timestamp")

    if not managed.engine.is_authorised(q["org"], task["room"], q.get("viewer"), qtime):
        raise AuthorizationDeniedError("Viewer lacks active room access grant at question timestamp")

    return q, task, qtime


def _staff_label(
    managed: ManagedDataset, org: str, staff_id: str | None, *, at: datetime
) -> str | None:
    if not staff_id:
        return None
    row = managed.engine._staff_at(staff_id, at)
    if not row or row.get("org") != org:
        return staff_id
    name = row.get("name") or staff_id
    role = row.get("role")
    return f"{name} ({role})" if role else str(name)


def _extract_safe_fields(
    managed: ManagedDataset, table: str, row: dict[str, Any]
) -> dict[str, Any]:
    """Return real source attributes, redacting private content on withdrawn records."""
    sanitized = managed.engine._sanitize_trace_record(table, row)
    if table == "documents":
        if sanitized.get("private_content_redacted"):
            return sanitized
        return {
            "kind": row.get("kind"),
            "status": row.get("status"),
            "title": row.get("title"),
            "parent": row.get("parent"),
            "series": row.get("series"),
            "lot": row.get("lot"),
            "revision": row.get("revision"),
            "at": row.get("at"),
            "effective": row.get("effective"),
            "access_ends": row.get("access_ends"),
            "text": row.get("text"),
        }
    if table == "mail":
        return {
            "delivery": row.get("delivery"),
            "thread": row.get("thread"),
            "sender": row.get("sender"),
            "to": row.get("to"),
            "subject": row.get("subject"),
            "files": list(row.get("files") or []),
            "at": row.get("at"),
            "body": row.get("body"),
        }
    if table == "policy":
        return {
            "vp": row.get("vp"),
            "finance": row.get("finance"),
            "max_bps": row.get("max_bps"),
            "year_one_limit": row.get("year_one_limit"),
            "note": row.get("note"),
            "at": row.get("at"),
        }
    if table == "signoffs":
        if sanitized.get("private_content_redacted"):
            return sanitized
        return {
            "quote": row.get("quote"),
            "by": row.get("by"),
            "decision": row.get("decision"),
            "at": row.get("at"),
        }
    if table == "chat":
        return {
            "writer": row.get("writer"),
            "link": row.get("link"),
            "text": row.get("text"),
            "at": row.get("at"),
        }
    if table == "handoffs":
        return {
            "task": row.get("task"),
            "to": row.get("to"),
            "status": row.get("status"),
            "at": row.get("at"),
        }
    if table == "reminders":
        return {
            "task": row.get("task"),
            "owner": row.get("owner"),
            "due": row.get("due"),
            "status": row.get("status"),
            "at": row.get("at"),
        }
    return sanitized


def get_question_explain(
    registry: EngineRegistry, dataset: str, question_id: str
) -> dict[str, Any]:
    """Return shared HardenedRenewalEngine explainability trace for an authorized question."""
    managed = registry.get_dataset(dataset)
    with managed.lock:
        q, _, _ = _authorize_question(managed, question_id)
        trace = managed.engine.explain(q)
        pipeline_runner.validate_output_shape(trace["decision"])
        return {
            "dataset": managed.name,
            "q": trace["q"],
            "at": trace["at"],
            "authorized": trace["authorized"],
            "decision": trace["decision"],
            "claims": trace["claims"],
            "summary_explanation": trace["summary_explanation"],
        }


def get_question_evidence(
    registry: EngineRegistry, dataset: str, question_id: str
) -> dict[str, Any]:
    """Resolve authorized source records and shared solver explanation claims."""
    managed = registry.get_dataset(dataset)
    with managed.lock:
        q, task, qtime = _authorize_question(managed, question_id)
        org, room = q["org"], task["room"]
        trace = managed.engine.explain(q)
        ans = trace["decision"]
        pipeline_runner.validate_output_shape(ans)

        ordered_refs: list[tuple[str, str, str, str]] = []
        ag = ans["agreement"]
        if ag:
            ordered_refs.append(("documents", ag["source"], "agreement", "agreement.source"))
            for rider_id in ag["riders"]:
                ordered_refs.append(("documents", rider_id, "amendment", "agreement.riders"))

        pr = ans["price"]
        if pr:
            ordered_refs.append(("documents", pr["quote"], "quotation", "price.quote"))
            ordered_refs.append(("mail", pr["letter"], "supplier_email", "price.letter"))

        ap = ans["approval"]
        if ap:
            ordered_refs.append(("policy", ap["policy"], "policy", "approval.policy"))
            if ap["finance"]:
                ordered_refs.append(("signoffs", ap["finance"], "finance_signoff", "approval.finance"))
            if ap["vp"]:
                ordered_refs.append(("signoffs", ap["vp"], "vp_signoff", "approval.vp"))
            if ap["instruction"]:
                ordered_refs.append(("chat", ap["instruction"], "vp_instruction", "approval.instruction"))

        fu = ans["followup"]
        if fu:
            if fu["handoff"]:
                ordered_refs.append(("handoffs", fu["handoff"], "handoff", "followup.handoff"))
            if fu["receipt"]:
                ordered_refs.append(("mail", fu["receipt"], "reservation_receipt", "followup.receipt"))

        nx = ans["next"]
        if nx and nx["ledger"]:
            ordered_refs.append(("reminders", nx["ledger"], "reminder", "next.ledger"))

        by_key: dict[tuple[str, str], dict[str, Any]] = {}
        order_keys: list[tuple[str, str]] = []

        for table, rec_id, rec_type, ref_path in ordered_refs:
            row = (
                managed.engine.documents.get(rec_id)
                if table == "documents"
                else managed.engine._seen_rows[table].get(rec_id)
            )
            if row is None:
                continue
            if row.get("org") != org or row.get("room") != room:
                continue
            if not managed.engine._is_visible_at(table, rec_id, row, qtime):
                continue
            rec_at_dt = parse_time(row["at"], context=f"{table}:{rec_id}.at")
            if table == "documents":
                _, eff_dt, _ = managed.engine._doc_times[rec_id]
                eff_str = output_time(eff_dt)
                is_eff = eff_dt <= qtime
            else:
                eff_str = output_time(rec_at_dt)
                is_eff = True

            key = (table, rec_id)
            if key not in by_key:
                by_key[key] = {
                    "record_id": rec_id,
                    "record_type": rec_type,
                    "table": table,
                    "timestamp": output_time(rec_at_dt),
                    "recorded_at": output_time(rec_at_dt),
                    "effective_at": eff_str,
                    "is_effective_at_question": is_eff,
                    "referenced_by": [ref_path],
                    "fields": _extract_safe_fields(managed, table, row),
                }
                order_keys.append(key)
            else:
                if ref_path not in by_key[key]["referenced_by"]:
                    by_key[key]["referenced_by"].append(ref_path)

        items = [by_key[k] for k in order_keys]
        return {
            "dataset": managed.name,
            "question_id": q["id"],
            "at": q["at"],
            "org": org,
            "room": room,
            "viewer": q["viewer"],
            "authorized": True,
            "evidence_count": len(items),
            "items": items,
            "claims": trace["claims"],
            "summary_explanation": trace["summary_explanation"],
        }


def get_question_timeline(
    registry: EngineRegistry, dataset: str, question_id: str
) -> dict[str, Any]:
    """Build a strictly historical room/task timeline with no future event leakage."""
    managed = registry.get_dataset(dataset)
    with managed.lock:
        q, task, qtime = _authorize_question(managed, question_id)
        org, room = q["org"], task["room"]
        task_id = task["id"]
        contract_id = task["source"]
        seen = managed.engine._seen_rows

        contract_quote_ids: set[str] = {
            doc_id
            for doc_id, doc in managed.engine.documents.items()
            if doc.get("org") == org
            and doc.get("room") == room
            and doc.get("kind") == "quotation"
            and doc.get("parent") == contract_id
            and managed.engine._is_visible_at("documents", doc_id, doc, qtime)
        }

        raw_events: list[tuple[datetime, str, str, str, str, str | None, bool | None]] = []

        def add_event(
            table: str,
            rec_id: str,
            row: dict[str, Any],
            category: str,
            desc: str,
            *,
            eff_str: str | None = None,
            is_eff: bool | None = None,
        ) -> None:
            # Strict temporal privacy: never allow any record with visible_at > qtime.
            if not managed.engine._is_visible_at(table, rec_id, row, qtime):
                return
            dt = parse_time(row["at"], context=f"timeline:{table}:{rec_id}.at")
            raw_events.append((dt, category, table, rec_id, desc, eff_str, is_eff))

        # Task creation
        task_dt = parse_time(task["at"], context=f"timeline:tasks:{task_id}.at")
        add_event(
            "tasks",
            task_id,
            task,
            "task",
            f"Task '{task.get('title') or task_id}' assigned to {_staff_label(managed, org, task.get('owner'), at=task_dt)}",
        )

        # Viewer access grants/revocations in this room up to qtime
        for rec_id, row in seen["access"].items():
            if row.get("org") == org and row.get("room") == room and row.get("viewer") == q["viewer"]:
                if not managed.engine._is_visible_at("access", rec_id, row, qtime):
                    continue
                acc_dt = parse_time(row["at"], context=f"timeline:access:{rec_id}.at")
                add_event(
                    "access",
                    rec_id,
                    row,
                    "access",
                    f"Room access {row.get('state')} for {_staff_label(managed, org, row.get('viewer'), at=acc_dt)}",
                )

        # Contract, amendments, and quotations in this room tied to task source up to qtime
        for doc_id, doc in managed.engine.documents.items():
            if doc.get("org") != org or doc.get("room") != room:
                continue
            if doc_id != contract_id and doc.get("parent") != contract_id:
                continue
            _, eff_dt, _ = managed.engine._doc_times[doc_id]
            eff_str = output_time(eff_dt)
            is_eff = eff_dt <= qtime
            kind = doc.get("kind")
            status = doc.get("status")
            detail_bits = [f"{status} {kind}"]
            if doc.get("series"):
                detail_bits.append(f"series {doc['series']}")
            if doc.get("lot"):
                detail_bits.append(f"lot {doc['lot']}")
            if doc.get("revision") is not None:
                detail_bits.append(f"rev {doc['revision']}")
            if not is_eff:
                detail_bits.append(f"[not effective until {eff_str}]")
            if doc.get("title") and status != "withdrawn":
                detail_bits.append(f"({doc['title']})")
            add_event(
                "documents",
                doc_id,
                doc,
                f"document.{kind}",
                " ".join(detail_bits),
                eff_str=eff_str,
                is_eff=is_eff,
            )

        # Room emails up to qtime
        for mail_id, msg in seen["mail"].items():
            if msg.get("org") != org or msg.get("room") != room:
                continue
            delivery = msg.get("delivery")
            sender = msg.get("sender") or "unknown"
            to_addr = msg.get("to") or "unknown"
            subj = msg.get("subject") or ""
            files = msg.get("files") or []
            file_note = f" [files: {', '.join(files)}]" if files else ""
            add_event(
                "mail",
                mail_id,
                msg,
                f"mail.{delivery}",
                f"Mail {delivery} from {sender} to {to_addr}: {subj}{file_note}".strip(),
            )

        # Room policies up to qtime
        for pol_id, pol in seen["policy"].items():
            if pol.get("org") == org and pol.get("room") == room:
                if not managed.engine._is_visible_at("policy", pol_id, pol, qtime):
                    continue
                pol_dt = parse_time(pol["at"], context=f"timeline:policy:{pol_id}.at")
                add_event(
                    "policy",
                    pol_id,
                    pol,
                    "policy",
                    f"Policy set (max_bps={pol.get('max_bps')}, year_one_limit={pol.get('year_one_limit')}, vp={_staff_label(managed, org, pol.get('vp'), at=pol_dt)})",
                )

        # Signoffs on visible quotations of this agreement up to qtime (redact withdrawn private notes)
        for so_id, so in seen["signoffs"].items():
            if so.get("org") == org and so.get("room") == room and so.get("quote") in contract_quote_ids:
                if not managed.engine._is_visible_at("signoffs", so_id, so, qtime):
                    continue
                so_dt = parse_time(so["at"], context=f"timeline:signoffs:{so_id}.at")
                clean_so = managed.engine._sanitize_trace_record("signoffs", so)
                dec = clean_so.get("decision")
                note_suffix = " [private content redacted]" if clean_so.get("private_content_redacted") else ""
                add_event(
                    "signoffs",
                    so_id,
                    so,
                    "signoff",
                    f"Sign-off '{dec}' by {_staff_label(managed, org, clean_so.get('by'), at=so_dt)} on quote {clean_so.get('quote')}{note_suffix}",
                )

        # Chat messages linked to this task up to qtime
        for ch_id, ch in seen["chat"].items():
            if ch.get("org") == org and ch.get("room") == room and ch.get("link") == task_id:
                if not managed.engine._is_visible_at("chat", ch_id, ch, qtime):
                    continue
                ch_dt = parse_time(ch["at"], context=f"timeline:chat:{ch_id}.at")
                txt = (ch.get("text") or "").strip()
                snippet = txt[:100] + ("..." if len(txt) > 100 else "")
                writer_label = _staff_label(managed, org, ch.get("writer"), at=ch_dt)
                add_event(
                    "chat",
                    ch_id,
                    ch,
                    "chat",
                    f"{writer_label}: {snippet}" if snippet else f"Message by {writer_label}",
                )

        # Handoffs for this task up to qtime
        for ho_id, ho in seen["handoffs"].items():
            if ho.get("org") == org and ho.get("room") == room and ho.get("task") == task_id:
                if not managed.engine._is_visible_at("handoffs", ho_id, ho, qtime):
                    continue
                ho_dt = parse_time(ho["at"], context=f"timeline:handoffs:{ho_id}.at")
                add_event(
                    "handoffs",
                    ho_id,
                    ho,
                    "handoff",
                    f"Handoff {ho.get('status')} to {_staff_label(managed, org, ho.get('to'), at=ho_dt)}",
                )

        # Reminders for this task up to qtime
        for rem_id, rem in seen["reminders"].items():
            if rem.get("org") == org and rem.get("room") == room and rem.get("task") == task_id:
                if not managed.engine._is_visible_at("reminders", rem_id, rem, qtime):
                    continue
                rem_dt = parse_time(rem["at"], context=f"timeline:reminders:{rem_id}.at")
                add_event(
                    "reminders",
                    rem_id,
                    rem,
                    "reminder",
                    f"Reminder {rem.get('status')} for {_staff_label(managed, org, rem.get('owner'), at=rem_dt)} (due {rem.get('due')})",
                )

        raw_events.sort(key=lambda item: (item[0], item[1], item[3]))
        items = [
            {
                "timestamp": output_time(dt),
                "recorded_at": output_time(dt),
                "effective_at": eff_str,
                "is_effective_at_question": is_eff,
                "category": category,
                "table": table,
                "record_id": rec_id,
                "description": desc,
            }
            for dt, category, table, rec_id, desc, eff_str, is_eff in raw_events
        ]

        return {
            "dataset": managed.name,
            "question_id": q["id"],
            "at": q["at"],
            "org": org,
            "room": room,
            "viewer": q["viewer"],
            "authorized": True,
            "event_count": len(items),
            "items": items,
        }
