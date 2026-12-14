"""Research strategy planner — plans, never execution.

A plan links a program, authorized assets, an objective, the evidence
behind it and *suggested* Module 05 workflows. Nothing here launches
anything, and a plan can only become READY when every linked asset is
authorized IN_SCOPE by Module 02's scope authority.
"""

from __future__ import annotations

import logging

from core.asset_intelligence.store import ASSETS
from core.diff import utcnow
from core.program_intelligence.evidence_manager import sanitize_text
from core.program_intelligence.models import (
    PROGRAM_EVENTS, PLAN_DRAFT, PLAN_READY, PLAN_STATUSES, PLAN_TRANSITIONS,
    RECOMMENDATIONS, RESEARCH_PLANS, REC_STATUS_OPEN, REC_STATUS_ACCEPTED,
)
from core.program_intelligence.recommendations.lifecycle import transition as rec_transition

log = logging.getLogger(__name__)

MAX_TITLE = 200
MAX_OBJECTIVE = 1000


class PlanValidationError(ValueError):
    pass


def _asset_scope_statuses(db, asset_ids) -> dict:
    if not asset_ids:
        return {}
    try:
        return {str(a["_id"]): a.get("scope_status") for a in
                db[ASSETS].find({"_id": {"$in": asset_ids}},
                                {"scope_status": 1, "canonical_value": 1, "program_ids": 1})}
    except Exception as exc:  # noqa: BLE001
        log.warning("asset lookup failed in planner: %s", exc)
        return {}


def _validate_assets(db, program_id, asset_ids) -> None:
    statuses = _asset_scope_statuses(db, asset_ids)
    for asset_id in asset_ids:
        key = str(asset_id)
        if key not in statuses:
            raise PlanValidationError(f"asset {asset_id!r} not found")
    # Plan assets must belong to the program's linkage (Module 01 association)
    try:
        for a in db[ASSETS].find({"_id": {"$in": asset_ids}}, {"program_ids": 1, "canonical_value": 1}):
            if program_id not in (a.get("program_ids") or []):
                raise PlanValidationError(
                    f"asset {a.get('canonical_value') or a.get('_id')} is not linked to program {program_id}")
    except PlanValidationError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PlanValidationError(f"asset validation failed: {exc}") from exc


def permissions_summary(db, program_id, asset_ids) -> dict:
    statuses = _asset_scope_statuses(db, asset_ids)
    counts = {"IN_SCOPE": 0, "OUT_OF_SCOPE": 0, "UNKNOWN": 0, "OTHER": 0}
    for status in statuses.values():
        if status in counts:
            counts[status] += 1
        else:
            counts["OTHER"] += 1
    all_authorized = all(s == "IN_SCOPE" for s in statuses.values()) if statuses else True
    return {
        "program_level": len(asset_ids) == 0,
        "asset_count": len(asset_ids),
        "by_scope_status": counts,
        "all_assets_authorized": all_authorized,
        "authorization_source": "module02-scope-intelligence",
        "note": "Authorization is enforced at plan activation and by Module 05 execution gates; "
                "a plan never grants authorization.",
    }


def create_plan(db, data: dict, *, actor: str = "user", now=None) -> dict:
    now = now or utcnow()
    program_id = data.get("program_id")
    if not program_id:
        raise PlanValidationError("program_id is required")
    if db["programs"].find_one({"_id": program_id}, {"_id": 1}) is None:
        raise PlanValidationError(f"program {program_id!r} not found")

    asset_ids = list(dict.fromkeys(data.get("asset_ids") or []))
    _validate_assets(db, program_id, asset_ids)

    title = sanitize_text(data.get("title") or f"Research plan — {program_id}", max_len=MAX_TITLE)
    objective = sanitize_text(data.get("objective") or "", max_len=MAX_OBJECTIVE)
    if not objective:
        raise PlanValidationError("objective is required")

    plan = {
        "program_id": program_id,
        "title": title,
        "objective": objective,
        "asset_ids": asset_ids,
        "recommendation_ids": list(dict.fromkeys(data.get("recommendation_ids") or [])),
        "evidence": list(data.get("evidence") or []),
        "technologies": list(data.get("technologies") or []),
        "suggested_workflows": list(dict.fromkeys(data.get("suggested_workflows") or [])),
        "manual_review_areas": list(data.get("manual_review_areas") or []),
        "priority_score": float(data.get("priority_score") or 0.0),
        "confidence": float(data.get("confidence") or 0.0),
        "permissions": permissions_summary(db, program_id, asset_ids),
        "status": PLAN_DRAFT,
        "owner": actor or "user",
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
        "history": [{"from": None, "to": PLAN_DRAFT, "actor": actor or "user", "at": now,
                     "note": "plan created"}],
    }
    db[RESEARCH_PLANS].insert_one(plan)
    _emit_plan_event(db, plan, "PLAN_CREATED", now=now, actor=actor)
    return plan


def get_plan(db, plan_id) -> dict | None:
    return db[RESEARCH_PLANS].find_one({"_id": plan_id})


def list_plans(db, *, program_id=None, status: str | None = None,
               limit: int = 50, offset: int = 0) -> dict:
    query: dict = {}
    if program_id:
        query["program_id"] = program_id
    if status:
        query["status"] = status
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    total = db[RESEARCH_PLANS].count_documents(query)
    items = list(db[RESEARCH_PLANS].find(query).sort("updated_at", -1).skip(offset).limit(limit))
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def update_plan(db, plan_id, data: dict, *, actor: str = "user", now=None) -> dict:
    now = now or utcnow()
    plan = db[RESEARCH_PLANS].find_one({"_id": plan_id})
    if plan is None:
        raise KeyError(f"plan {plan_id!r} not found")
    allowed = {
        "title": lambda v: sanitize_text(v, max_len=MAX_TITLE),
        "objective": lambda v: sanitize_text(v, max_len=MAX_OBJECTIVE),
        "suggested_workflows": list,
        "manual_review_areas": list,
        "technologies": list,
        "evidence": list,
        "priority_score": float,
        "confidence": lambda v: float(max(0.0, min(1.0, v))),
    }
    updates: dict = {}
    for key, coerce in allowed.items():
        if key in data and data[key] is not None:
            updates[key] = coerce(data[key])
    if "asset_ids" in data and data["asset_ids"] is not None:
        asset_ids = list(dict.fromkeys(data["asset_ids"]))
        _validate_assets(db, plan["program_id"], asset_ids)
        updates["asset_ids"] = asset_ids
        updates["permissions"] = permissions_summary(db, plan["program_id"], asset_ids)
    if not updates:
        raise PlanValidationError("no updatable fields supplied")
    updates["updated_at"] = now
    db[RESEARCH_PLANS].update_one({"_id": plan_id}, {
        "$set": updates,
        "$push": {"history": {"from": plan.get("status"), "to": plan.get("status"),
                              "actor": actor or "user", "at": now,
                              "note": f"updated: {', '.join(sorted(updates))}"}},
    })
    _emit_plan_event(db, {**plan, **updates}, "PLAN_UPDATED", now=now, actor=actor)
    return db[RESEARCH_PLANS].find_one({"_id": plan_id})


def set_plan_status(db, plan_id, target: str, *, actor: str = "user", note: str | None = None,
                    now=None) -> dict:
    now = now or utcnow()
    target = (target or "").upper()
    if target not in PLAN_STATUSES:
        raise PlanValidationError(f"unknown plan status {target!r}")
    plan = db[RESEARCH_PLANS].find_one({"_id": plan_id})
    if plan is None:
        raise KeyError(f"plan {plan_id!r} not found")
    current = plan.get("status", PLAN_DRAFT)
    if target == current:
        return plan
    if target not in PLAN_TRANSITIONS.get(current, set()):
        raise PlanValidationError(f"cannot transition plan from {current} to {target}")

    updates: dict = {"status": target, "updated_at": now}
    if target == PLAN_READY:
        permissions = plan.get("permissions") or permissions_summary(db, plan["program_id"],
                                                                     plan.get("asset_ids") or [])
        if not permissions.get("all_assets_authorized"):
            raise PlanValidationError(
                "cannot mark plan READY: one or more linked assets are not IN_SCOPE "
                "(authorization is enforced by Module 02, never by score)")
        updates["permissions"] = permissions
    if target == "COMPLETED":
        updates["completed_at"] = now
    elif target != "COMPLETED":
        updates["completed_at"] = plan.get("completed_at")

    history_entry = {"from": current, "to": target, "actor": actor or "user", "at": now,
                     "note": sanitize_text(note or "", max_len=300)}
    db[RESEARCH_PLANS].update_one(
        {"_id": plan_id},
        {"$set": updates, "$push": {"history": history_entry}})
    _emit_plan_event(db, {**plan, **updates}, f"PLAN_{target}", now=now, actor=actor)
    return db[RESEARCH_PLANS].find_one({"_id": plan_id})


def convert_recommendation_to_plan(db, recommendation_id, *, actor: str = "user",
                                   title: str | None = None, objective: str | None = None,
                                   now=None) -> dict:
    now = now or utcnow()
    rec = db[RECOMMENDATIONS].find_one({"_id": recommendation_id})
    if rec is None:
        raise KeyError(f"recommendation {recommendation_id!r} not found")
    status = rec.get("status")
    if status not in (REC_STATUS_OPEN, REC_STATUS_ACCEPTED):
        raise PlanValidationError(f"recommendation in status {status} cannot be converted")

    evidence = list(rec.get("evidence") or [])
    plan = create_plan(db, {
        "program_id": rec.get("program_id"),
        "title": title or f"Plan: {rec.get('title')}",
        "objective": objective or rec.get("explanation") or rec.get("title"),
        "asset_ids": [rec["asset_id"]] if rec.get("asset_id") else [],
        "recommendation_ids": [rec.get("_id")],
        "evidence": evidence,
        "suggested_workflows": [],
        "manual_review_areas": [rec.get("recommended_next_action")] if rec.get("recommended_next_action") else [],
        "priority_score": rec.get("priority_score") or 0.0,
        "confidence": rec.get("confidence") or 0.0,
    }, actor=actor, now=now)
    rec_transition(db, recommendation_id, "CONVERTED_TO_PLAN", actor=actor,
                   note=f"converted to plan {plan.get('_id')}", now=now)
    return plan


def _emit_plan_event(db, plan, event_type, *, now, actor) -> None:
    try:
        db[PROGRAM_EVENTS].insert_one({
            "program_id": plan.get("program_id"),
            "source": "research-plan",
            "event_type": event_type,
            "occurred_at": now,
            "summary": f"Plan '{plan.get('title')}' -> {plan.get('status')}",
            "evidence": {"plan_id": str(plan.get("_id")), "actor": actor or "user"},
            "provenance": "research-planner",
        })
    except Exception as exc:  # noqa: BLE001 - event emission must not break plan ops
        log.warning("plan event emission failed: %s", exc)
