"""Service layer wrapping EngineRegistry, HardenedRenewalEngine, and pipeline_runner."""
from __future__ import annotations

import json
from typing import Any

import pipeline_runner
from renewal_solver_hardened import RenewalValidationError, parse_time

from backend.app.config import APP_NAME, APP_VERSION
from backend.app.registry import (
    AuthorizationDeniedError,
    EngineRegistry,
    ManagedDataset,
    QuestionNotFoundError,
)


class EventRejectionError(ValueError):
    """Raised when an incremental event envelope or record fails validation."""


def get_health(registry: EngineRegistry) -> dict[str, Any]:
    return {
        "status": "ok",
        "application": APP_NAME,
        "version": APP_VERSION,
        "ready": True,
        "loaded_datasets": registry.loaded_datasets(),
        "available_datasets": registry.available_datasets(),
    }


def list_datasets(registry: EngineRegistry) -> dict[str, Any]:
    return {"datasets": registry.get_catalog()}


def _is_question_authorized(managed: ManagedDataset, q: dict[str, Any]) -> bool:
    qtime = parse_time(q["at"], context=f"questions:{q['id']}.at")
    task_info = managed.engine._task_at(q.get("task"), qtime)
    if not task_info:
        return False
    task, task_at, _ = task_info
    if task.get("org") != q.get("org") or qtime < task_at:
        return False
    return managed.engine.is_authorised(q["org"], task["room"], q.get("viewer"), qtime)


def _question_risk_key(ans: dict[str, Any]) -> str | None:
    if ans.get("agreement") is None:
        return None
    approval = ans.get("approval")
    if approval is None or ans.get("price") is None:
        return "missing_price_or_policy"
    return "over_limit" if approval.get("over_limit") else "within_limit"


def _get_evaluated_questions(
    managed: ManagedDataset,
) -> list[tuple[int, dict[str, Any], bool, dict[str, Any]]]:
    """Return engine-evaluated (index, question, authorized, answer) tuples cached by version."""
    if (
        managed.question_eval_cache is not None
        and managed.question_eval_cache_version == managed.version
    ):
        return managed.question_eval_cache

    evaluated: list[tuple[int, dict[str, Any], bool, dict[str, Any]]] = []
    for idx, q in enumerate(managed.questions):
        ans = managed.engine.answer(q)
        pipeline_runner.validate_output_shape(ans)
        authorized = _is_question_authorized(managed, q)
        evaluated.append((idx, q, authorized, ans))

    managed.question_eval_cache = evaluated
    managed.question_eval_cache_version = managed.version
    return evaluated


def get_viewer_context(
    registry: EngineRegistry,
    dataset: str,
    *,
    org: str | None = None,
    viewer: str | None = None,
) -> dict[str, Any]:
    """Return only the single active ordinary viewer context (never a directory of other users)."""
    managed = registry.get_dataset(dataset)
    with managed.lock:
        evaluated = _get_evaluated_questions(managed)
        if org is not None or viewer is not None:
            if not org or not viewer:
                raise AuthorizationDeniedError(
                    "Both 'org' and 'viewer' are required when specifying viewer context."
                )
            staff_row = managed.engine._seen_rows["staff"].get(viewer)
            if staff_row is None or staff_row.get("org") != org:
                raise AuthorizationDeniedError(
                    "Viewer does not exist in caller organization."
                )
            target_org, target_viewer = org, viewer
        else:
            # Select single default opening viewer without exposing sibling users.
            chosen = next(
                (q for _, q, auth, _ in evaluated if auth and q["viewer"] == "xaa10b75e30fd"),
                None,
            ) or next((q for _, q, auth, _ in evaluated if auth), None)
            if chosen is None:
                if not evaluated:
                    raise QuestionNotFoundError(
                        f"No questions exist in dataset {managed.name!r}"
                    )
                chosen = evaluated[0][1]
            target_org, target_viewer = chosen["org"], chosen["viewer"]

        staff_row = managed.engine._seen_rows["staff"].get(target_viewer)
        if staff_row is not None and staff_row.get("org") != target_org:
            staff_row = None

        auth_count = 0
        total_count = 0
        for _, q, auth, ans in evaluated:
            if q.get("org") == target_org and q.get("viewer") == target_viewer:
                total_count += 1
                if auth and ans["agreement"] is not None:
                    auth_count += 1

        return {
            "dataset": managed.name,
            "org": target_org,
            "viewer": target_viewer,
            "name": staff_row.get("name") if staff_row else None,
            "role": staff_row.get("role") if staff_row else None,
            "authorized_questions": auth_count,
            "total_questions": total_count,
        }


def list_admin_viewers(
    registry: EngineRegistry,
    dataset: str,
    *,
    limit: int = 50,
    offset: int = 0,
    org: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    """Return a full, paginated viewer directory strictly for local demo operators."""
    managed = registry.get_dataset(dataset)
    with managed.lock:
        evaluated = _get_evaluated_questions(managed)
        grouped: dict[tuple[str, str], dict[str, Any]] = {}

        for _, q, auth, ans in evaluated:
            q_org = q["org"]
            if org is not None and q_org != org:
                continue
            q_viewer = q["viewer"]
            key = (q_org, q_viewer)
            entry = grouped.get(key)
            if entry is None:
                staff_row = managed.engine._seen_rows["staff"].get(q_viewer)
                if staff_row is not None and staff_row.get("org") != q_org:
                    staff_row = None
                entry = {
                    "org": q_org,
                    "viewer": q_viewer,
                    "name": staff_row.get("name") if staff_row else None,
                    "role": staff_row.get("role") if staff_row else None,
                    "authorized_questions": 0,
                    "total_questions": 0,
                    "_tasks": set(),
                }
                grouped[key] = entry
            entry["total_questions"] += 1
            if auth and ans["agreement"] is not None:
                entry["authorized_questions"] += 1
                if q.get("task"):
                    entry["_tasks"].add(q["task"])

        search_lower = search.strip().lower() if search and search.strip() else None
        records: list[dict[str, Any]] = []
        for entry in grouped.values():
            if search_lower:
                hay = f"{entry['org']} {entry['viewer']} {entry['name'] or ''} {entry['role'] or ''}".lower()
                if search_lower not in hay:
                    continue
            records.append(
                {
                    "org": entry["org"],
                    "viewer": entry["viewer"],
                    "name": entry["name"],
                    "role": entry["role"],
                    "authorized_questions": entry["authorized_questions"],
                    "total_questions": entry["total_questions"],
                    "unique_authorized_tasks": len(entry["_tasks"]),
                }
            )

        records.sort(
            key=lambda r: (
                0 if r["viewer"] == "xaa10b75e30fd" else 1,
                -r["authorized_questions"],
                r["org"],
                r["viewer"],
            )
        )
        total = len(records)
        page = records[offset : offset + limit]
        return {
            "dataset": managed.name,
            "total": total,
            "limit": limit,
            "offset": offset,
            "org_filter": org,
            "items": page,
        }


def list_questions(
    registry: EngineRegistry,
    dataset: str,
    *,
    limit: int = 50,
    offset: int = 0,
    task_id: str | None = None,
    org: str | None = None,
    viewer: str | None = None,
    action: str | None = None,
    state: str | None = None,
    risk: str | None = None,
    authorized_only: bool | None = None,
    search: str | None = None,
    sort_by: str = "default",
    sort_dir: str = "asc",
) -> dict[str, Any]:
    managed = registry.get_dataset(dataset)
    with managed.lock:
        if viewer is not None:
            if not org:
                raise AuthorizationDeniedError(
                    "Viewer-scoped question filtering requires explicit 'org' parameter."
                )
            staff_row = managed.engine._seen_rows["staff"].get(viewer)
            if staff_row is None or staff_row.get("org") != org:
                raise AuthorizationDeniedError(
                    "Viewer does not exist in caller organization."
                )

        evaluated = _get_evaluated_questions(managed)
        search_lower = search.strip().lower() if search and search.strip() else None

        matches: list[tuple[int, dict[str, Any], bool, dict[str, Any]]] = []
        for idx, q, authorized, ans in evaluated:
            if org is not None and q.get("org") != org:
                continue
            if viewer is not None and q.get("viewer") != viewer:
                continue
            if task_id is not None and not (q.get("task") == task_id and authorized):
                continue
            if authorized_only is not None and authorized is not authorized_only:
                continue

            has_contract = authorized and ans["agreement"] is not None
            risk_key = _question_risk_key(ans) if authorized else None
            q_action = ans["next"]["action"] if (has_contract and ans["next"]) else None
            q_state = ans["followup"]["state"] if (has_contract and ans["followup"]) else None

            if action is not None and q_action != action:
                continue
            if state is not None and q_state != state:
                continue
            if risk is not None and risk_key != risk:
                continue

            if search_lower is not None:
                # Security boundary: never search private task IDs or prompt text of unauthorized rows.
                visible_parts = [q["id"], q["org"], q["viewer"]]
                if authorized:
                    if q.get("task"):
                        visible_parts.append(str(q["task"]))
                    if q.get("text"):
                        visible_parts.append(str(q["text"]))
                    if ans.get("followup") and ans["followup"].get("owner"):
                        visible_parts.append(str(ans["followup"]["owner"]))
                if search_lower not in " ".join(visible_parts).lower():
                    continue

            matches.append((idx, q, authorized, ans))

        if sort_by != "default":
            reverse = sort_dir == "desc"

            def sort_key_fn(item: tuple[int, dict[str, Any], bool, dict[str, Any]]) -> Any:
                _, q, authorized, ans = item
                has_contract = authorized and ans["agreement"] is not None
                if sort_by == "at":
                    return (parse_time(q["at"], context=f"sort:{q['id']}"), q["id"])
                if sort_by == "id":
                    return q["id"]
                if sort_by == "task":
                    return q.get("task") or "" if authorized else ""
                if sort_by == "action":
                    return ans["next"]["action"] if (has_contract and ans["next"]) else ""
                if sort_by == "state":
                    return ans["followup"]["state"] if (has_contract and ans["followup"]) else ""
                if sort_by == "risk":
                    rk = _question_risk_key(ans) if authorized else None
                    rank = {"within_limit": 1, "over_limit": 2, "missing_price_or_policy": 0}
                    return rank.get(rk or "", -1)
                if sort_by == "authorized":
                    return 1 if authorized else 0
                return 0

            matches.sort(key=sort_key_fn, reverse=reverse)
        elif sort_dir == "desc":
            matches.reverse()

        total = len(matches)
        page = matches[offset : offset + limit]
        items: list[dict[str, Any]] = []
        for _, q, authorized, ans in page:
            decision_summary = None
            if authorized and ans["agreement"] is not None:
                approval = ans["approval"]
                decision_summary = {
                    "action": ans["next"]["action"],
                    "state": ans["followup"]["state"],
                    "over_limit": approval["over_limit"] if approval else None,
                    "cleared": approval["cleared"] if approval else None,
                    "paused": approval["paused"] if approval else None,
                    "reminder": ans["next"]["reminder"],
                    "owner": ans["followup"]["owner"],
                }
            # Privacy rule: unauthorized viewers receive no task details or task IDs.
            items.append(
                {
                    "id": q["id"],
                    "at": q["at"],
                    "task": q["task"] if authorized else None,
                    "org": q["org"],
                    "viewer": q["viewer"],
                    "text": q.get("text") if authorized else None,
                    "authorized": authorized,
                    "decision_summary": decision_summary,
                }
            )
    return {
        "dataset": managed.name,
        "total": total,
        "limit": limit,
        "offset": offset,
        "task_filter": task_id,
        "sort_by": sort_by,
        "sort_dir": sort_dir,
        "items": items,
    }


def get_question_decision(
    registry: EngineRegistry, dataset: str, question_id: str
) -> dict[str, Any]:
    managed = registry.get_dataset(dataset)
    with managed.lock:
        q = managed.questions_by_id.get(question_id)
        if q is None:
            raise QuestionNotFoundError(
                f"Question {question_id!r} not found in dataset {managed.name!r}"
            )
        ans = managed.engine.answer(q)
        pipeline_runner.validate_output_shape(ans)
        authorized = _is_question_authorized(managed, q)
        return {
            "dataset": managed.name,
            "authorized": authorized,
            "question": {
                "id": q["id"],
                "org": q["org"],
                "viewer": q["viewer"],
                "task": q["task"] if authorized else None,
                "at": q["at"],
                "text": q.get("text") if authorized else None,
            },
            "at": q["at"],
            "decision": ans,
        }


def ingest_event(
    registry: EngineRegistry,
    dataset: str,
    envelope_payload: dict[str, Any],
) -> dict[str, Any]:
    """Validate and atomically apply a v1.0 event envelope via pipeline_runner + HardenedRenewalEngine."""
    managed = registry.get_dataset(dataset)
    with managed.lock:
        raw_line = json.dumps(envelope_payload, ensure_ascii=False, allow_nan=False)
        try:
            env, next_seq, next_emitted = pipeline_runner.parse_event_envelope(
                raw_line,
                line_no=managed.event_count + 1,
                prev_seq=managed.prev_seq,
                prev_emitted=managed.prev_emitted,
            )
        except (pipeline_runner.PipelineError, RenewalValidationError) as exc:
            raise EventRejectionError(str(exc)) from exc

        rec_id = env.record.get("id")
        existing = (
            managed.engine._seen_rows[env.table].get(rec_id)
            if isinstance(rec_id, str)
            else None
        )
        if env.operation == "replace":
            if not isinstance(rec_id, str) or existing is None:
                raise EventRejectionError(
                    f"Cannot replace non-existent record id {rec_id!r} in {env.table}"
                )

        is_exact_dup = existing is not None and existing == env.record

        pre_relevant = pipeline_runner.find_relevant_questions(
            managed.engine, managed.questions, env.table, env.record
        )
        before_answers = {q["id"]: managed.engine.answer(q) for q in pre_relevant}

        try:
            managed.engine.apply_record(
                env.table,
                env.record,
                replace=(env.operation == "replace"),
                available_at=env.emitted_at,
            )
        except RenewalValidationError as exc:
            raise EventRejectionError(str(exc)) from exc

        managed.prev_seq = next_seq
        managed.prev_emitted = next_emitted
        managed.event_count += 1
        managed.version += 1
        managed.record_counts[env.table] = len(managed.engine._seen_rows[env.table])

        post_relevant = pipeline_runner.find_relevant_questions(
            managed.engine, managed.questions, env.table, env.record
        )
        seen_qids: set[str] = set()
        merged_relevant: list[dict[str, Any]] = []
        for q in pre_relevant + post_relevant:
            if q["id"] not in seen_qids:
                seen_qids.add(q["id"])
                merged_relevant.append(q)

        changed_ids: list[str] = []
        reevaluated_sample: list[dict[str, Any]] = []
        for q in merged_relevant:
            prev_ans = before_answers.get(q["id"])
            new_ans = managed.engine.answer(q)
            pipeline_runner.validate_output_shape(new_ans)
            changed = True if prev_ans is None else (new_ans != prev_ans)
            if changed:
                changed_ids.append(q["id"])
            if len(reevaluated_sample) < 25:
                reevaluated_sample.append(
                    {
                        "question_id": q["id"],
                        "question_at": q["at"],
                        "changed": changed,
                        "decision": new_ans,
                    }
                )

        if is_exact_dup:
            message = f"Idempotent duplicate replay for {env.table}:{rec_id}; no duplicate state created."
        elif env.operation == "replace":
            message = f"Recorded temporal replacement for {env.table}:{rec_id}; prior snapshots preserved."
        else:
            message = f"Inserted {env.table}:{rec_id} atomically into engine indexes."

        return {
            "dataset": managed.name,
            "status": "accepted",
            "event_id": env.event_id,
            "table": env.table,
            "operation": env.operation,
            "record_id": str(rec_id),
            "duplicate_replay": is_exact_dup,
            "message": message,
            "relevant_questions_count": len(merged_relevant),
            "changed_question_ids": changed_ids,
            "reevaluated_sample": reevaluated_sample,
        }
