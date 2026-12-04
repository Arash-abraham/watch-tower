"""Recommendation lifecycle: accept / dismiss / reassess / convert."""

from __future__ import annotations

from core.diff import utcnow
from core.program_intelligence.models import (
    REC_STATUS_ACCEPTED, REC_STATUS_DISMISSED, REC_STATUS_EXPIRED,
    REC_STATUS_CONVERTED, REC_STATUS_OPEN, REC_TRANSITIONS,
)


class TransitionError(ValueError):
    pass


def can_transition(current: str, target: str) -> bool:
    return target in REC_TRANSITIONS.get(current, set())


def transition(db, recommendation_id, target_status: str, *, actor: str, note: str | None = None, now=None) -> dict:
    from core.program_intelligence.models import RECOMMENDATIONS, PROGRAM_EVENTS

    now = now or utcnow()
    doc = db[RECOMMENDATIONS].find_one({"_id": recommendation_id})
    if doc is None:
        raise KeyError(f"recommendation {recommendation_id!r} not found")
    current = doc.get("status", REC_STATUS_OPEN)
    if not can_transition(current, target_status):
        raise TransitionError(f"cannot transition recommendation from {current} to {target_status}")
    history_entry = {"from": current, "to": target_status, "actor": actor or "unknown",
                     "note": (note or "")[:300], "at": now}
    db[RECOMMENDATIONS].update_one(
        {"_id": recommendation_id},
        {"$set": {"status": target_status, "updated_at": now,
                  "reviewed_by": actor or "unknown", "reviewed_at": now},
         "$push": {"lifecycle": history_entry}})
    db[PROGRAM_EVENTS].insert_one({
        "program_id": doc.get("program_id"),
        "source": "recommendation",
        "event_type": f"RECOMMENDATION_{target_status}",
        "occurred_at": now,
        "summary": f"Recommendation {str(recommendation_id)[-6:]} -> {target_status}",
        "evidence": {"recommendation_id": str(recommendation_id), "note": history_entry["note"]},
        "provenance": "recommendation-lifecycle",
    })
    updated = db[RECOMMENDATIONS].find_one({"_id": recommendation_id})
    return updated
