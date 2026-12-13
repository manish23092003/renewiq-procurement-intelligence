"""Summary service deriving procurement KPIs directly from HardenedRenewalEngine answers."""
from __future__ import annotations

from collections import Counter
from typing import Any

import pipeline_runner

from backend.app.registry import AuthorizationDeniedError, EngineRegistry, ManagedDataset
from backend.app.services.engine_service import _is_question_authorized


def _aggregate_questions(
    managed: ManagedDataset,
    questions_subset: list[dict[str, Any]],
    *,
    scope: str,
    org: str | None,
    viewer: str | None,
) -> dict[str, Any]:
    """Aggregate procurement KPIs solely over authorized questions in ``questions_subset``."""
    total_questions = len(questions_subset)
    authorized_questions = 0
    unauthorized_or_unavailable = 0

    # Only aggregate task IDs for authorized questions so hidden rooms never leak.
    unique_authorized_tasks: set[str] = set()

    reservation_states: Counter[str] = Counter()
    approval_statuses: Counter[str] = Counter()
    next_actions: Counter[str] = Counter()
    reminder_actions: Counter[str] = Counter()
    financial_risk: Counter[str] = Counter()
    pending_by_type: Counter[str] = Counter()
    pending_actions_count = 0

    for q in questions_subset:
        ans = managed.engine.answer(q)
        pipeline_runner.validate_output_shape(ans)

        if not _is_question_authorized(managed, q) or ans["agreement"] is None:
            unauthorized_or_unavailable += 1
            continue

        authorized_questions += 1
        unique_authorized_tasks.add(q["task"])

        followup = ans["followup"]
        if followup:
            reservation_states[followup["state"]] += 1

        approval = ans["approval"]
        if approval is None:
            approval_statuses["missing_policy"] += 1
            financial_risk["missing_price_or_policy"] += 1
        else:
            if approval["cleared"]:
                approval_statuses["cleared"] += 1
            elif approval["paused"]:
                approval_statuses["vp_paused"] += 1
            else:
                approval_statuses["pending_or_unapproved"] += 1

            if ans["price"] is None:
                financial_risk["missing_price_or_policy"] += 1
            elif approval["over_limit"]:
                financial_risk["over_limit"] += 1
            else:
                financial_risk["within_limit"] += 1

        nxt = ans["next"]
        if nxt:
            action = nxt["action"]
            next_actions[action] += 1
            reminder_actions[nxt["reminder"]] += 1
            if action != "closed":
                pending_actions_count += 1
                pending_by_type[action] += 1

    return {
        "dataset": managed.name,
        "scope": scope,
        "org": org,
        "viewer": viewer,
        "total_questions": total_questions,
        "authorized_questions": authorized_questions,
        "unauthorized_or_unavailable": unauthorized_or_unavailable,
        "unique_authorized_tasks": len(unique_authorized_tasks),
        "reservation_states": dict(sorted(reservation_states.items())),
        "approval_statuses": dict(sorted(approval_statuses.items())),
        "next_actions": dict(sorted(next_actions.items())),
        "reminder_actions": dict(sorted(reminder_actions.items())),
        "financial_risk_distribution": dict(sorted(financial_risk.items())),
        "pending_actions_count": pending_actions_count,
        "pending_actions_by_type": dict(sorted(pending_by_type.items())),
    }


def _get_cached_or_compute(
    managed: ManagedDataset,
    cache_key: tuple[str, str | None, str | None],
    compute_fn: Any,
) -> dict[str, Any]:
    if managed.summary_cache_version != managed.version:
        managed.summary_cache.clear()
        managed.summary_cache_version = managed.version
    cached = managed.summary_cache.get(cache_key)
    if cached is not None:
        return cached
    result = compute_fn()
    managed.summary_cache[cache_key] = result
    return result


def get_viewer_summary(
    registry: EngineRegistry,
    dataset: str,
    *,
    org: str,
    viewer: str,
) -> dict[str, Any]:
    """Return a strictly viewer- and org-scoped summary revealing zero hidden rooms/orgs."""
    managed = registry.get_dataset(dataset)
    with managed.lock:
        staff_row = managed.engine._seen_rows["staff"].get(viewer)
        if staff_row is None or staff_row.get("org") != org:
            raise AuthorizationDeniedError(
                "Viewer does not exist in the specified organization for summary access"
            )

        def compute() -> dict[str, Any]:
            scoped_questions = [
                q
                for q in managed.questions
                if q.get("org") == org and q.get("viewer") == viewer
            ]
            return _aggregate_questions(
                managed,
                scoped_questions,
                scope="viewer",
                org=org,
                viewer=viewer,
            )

        return _get_cached_or_compute(managed, ("viewer", org, viewer), compute)


def get_admin_summary(registry: EngineRegistry, dataset: str) -> dict[str, Any]:
    """Return an explicit hackathon operator aggregate across authorized snapshots."""
    managed = registry.get_dataset(dataset)
    with managed.lock:
        return _get_cached_or_compute(
            managed,
            ("admin_demo_overview", None, None),
            lambda: _aggregate_questions(
                managed,
                managed.questions,
                scope="admin_demo_overview",
                org=None,
                viewer=None,
            ),
        )
