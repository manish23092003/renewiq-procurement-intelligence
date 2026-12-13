"""Deterministic, human-in-the-loop action draft service built on HardenedRenewalEngine."""
from __future__ import annotations

from typing import Any

import pipeline_runner

from backend.app.registry import EngineRegistry
from backend.app.services.evidence_service import _authorize_question, _staff_label


def get_action_draft(
    registry: EngineRegistry, dataset: str, question_id: str
) -> dict[str, Any]:
    """Generate a non-binding action preview strictly from HardenedRenewalEngine output."""
    managed = registry.get_dataset(dataset)
    with managed.lock:
        q, task, qtime = _authorize_question(managed, question_id)
        org = q["org"]
        ans = managed.engine.answer(q)
        pipeline_runner.validate_output_shape(ans)

        ag = ans["agreement"]
        pr = ans["price"]
        ap = ans["approval"]
        fu = ans["followup"]
        nx = ans["next"]

        if ag is None or fu is None or nx is None:
            return {
                "dataset": managed.name,
                "question_id": q["id"],
                "at": q["at"],
                "authorized": True,
                "action": "none",
                "requires_human_review": True,
                "side_effects_executed": False,
                "supplier_draft": None,
                "internal_note": "No signed effective agreement is available at question time.",
                "internal_reminder": {
                    "action": "none",
                    "ring": None,
                    "owner": task.get("owner", ""),
                    "ledger": None,
                },
                "supporting_ids": {},
            }

        action = nx["action"]
        owner_label = _staff_label(managed, org, fu["owner"], at=qtime)

        supplier_draft: dict[str, Any] | None = None
        if action == "request_hold":
            # Strictly capacity-only draft: never include prices, bps, limits, or internal notes.
            supplier_draft = {
                "to": ag["desk"],
                "subject": f"Capacity hold request - Schedule {ag['lot']}",
                "body": (
                    f"HOLD {ag['lot']} / Capacity reservation before {ag['cutoff']}\n\n"
                    f"Please treat this message as a written capacity hold request for Schedule {ag['lot']} "
                    f"prior to the {ag['cutoff']} cut-off. Pricing and commercial terms remain subject to separate internal sign-off.\n\n"
                    f"Prepared for human review by {owner_label}."
                ),
                "contains_pricing_or_internal_limits": False,
            }
            internal_note = (
                f"Capacity hold required before {ag['cutoff']}. Current reservation state is '{fu['state']}' "
                f"(owner: {owner_label}). Send the capacity-only draft only after human review; keep internal pricing limits private."
            )
        elif action == "pause_contact":
            internal_note = (
                f"Supplier contact paused per policy-designated VP instruction ({ap['instruction'] if ap else 'n/a'}). "
                f"No supplier draft generated. Coordinate internally with {owner_label} before resuming outreach."
            )
        elif action == "review_price":
            if pr and ap:
                internal_note = (
                    f"Finance ({ap['finance']}) and VP ({ap['vp']}) have cleared quote {pr['quote']}: "
                    f"annual INR {pr['annual']:,}, increase INR {pr['increase']:,} ({pr['bps']} bps), "
                    f"year-one INR {pr['year_one']:,} (over_limit={ap['over_limit']}). "
                    f"Human review required before accepting price; capacity reservation remains '{fu['state']}'."
                )
            else:
                internal_note = "Price approved for human review; capacity reservation remains open."
        elif action == "closed":
            internal_note = (
                f"Reservation confirmed via qualifying receipt {fu['receipt']} (state: '{fu['state']}'). "
                f"No supplier hold message needed. Reminder action: '{nx['reminder']}'."
            )
        elif action == "escalate":
            internal_note = (
                f"Cut-off {ag['cutoff']} passed with no qualifying HOLD receipt (state: '{fu['state']}'). "
                f"Escalate internally with {owner_label}; do NOT claim vehicles are secured."
            )
        else:
            internal_note = f"Recommended action: {action}."

        return {
            "dataset": managed.name,
            "question_id": q["id"],
            "at": q["at"],
            "authorized": True,
            "action": action,
            "requires_human_review": True,
            "side_effects_executed": False,
            "supplier_draft": supplier_draft,
            "internal_note": internal_note,
            "internal_reminder": {
                "action": nx["reminder"],
                "ring": nx["ring"],
                "owner": fu["owner"],
                "ledger": nx["ledger"],
            },
            "supporting_ids": {
                "agreement": ag["source"],
                "riders": ag["riders"],
                "quote": pr["quote"] if pr else None,
                "policy": ap["policy"] if ap else None,
                "vp_signoff": ap["vp"] if ap else None,
                "finance_signoff": ap["finance"] if ap else None,
                "instruction": ap["instruction"] if ap else None,
                "handoff": fu["handoff"],
                "receipt": fu["receipt"],
                "reminder": nx["ledger"],
            },
        }
