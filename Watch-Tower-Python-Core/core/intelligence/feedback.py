"""User feedback storage and explainable, reversible personal tuning.

Feedback never changes the global scoring model: adaptive behavior is
limited to per-user feed preferences (mutes), which are explicit
documents a user can inspect and delete. Every preference records the
feedback that created it.
"""

from __future__ import annotations

from datetime import datetime

from core.intelligence.models import (
    FEEDBACK_BAD_CORRELATION, FEEDBACK_BAD_PRIORITY, FEEDBACK_DUPLICATE,
    FEEDBACK_FALSE_POSITIVE, FEEDBACK_NOT_USEFUL, FEEDBACK_TYPES, utcnow,
)
from core.intelligence.store import INTEL_FEEDBACK, INTEL_INCIDENTS, INTEL_PREFERENCES

# Feedback types that suggest the user wants less of this.
_MUTE_HINTS = {FEEDBACK_NOT_USEFUL, FEEDBACK_FALSE_POSITIVE, FEEDBACK_DUPLICATE,
               FEEDBACK_BAD_CORRELATION, FEEDBACK_BAD_PRIORITY}
# How many negative votes on one (category, program) pair create a mute hint.
MUTE_THRESHOLD = 3


class FeedbackError(ValueError):
    pass


def record_feedback(db, *, incident_id, user_id: str, feedback_type: str,
                    comment: str | None = None,
                    now: datetime | None = None) -> dict:
    if feedback_type not in FEEDBACK_TYPES:
        raise FeedbackError(f"unknown feedback type: {feedback_type}")
    incident = db[INTEL_INCIDENTS].find_one({"_id": incident_id})
    if incident is None:
        raise FeedbackError("incident not found")
    now = now or utcnow()
    doc = {
        "incident_id": incident_id,
        "event_ids": incident.get("related_event_ids") or [],
        "user_id": user_id,
        "feedback_type": feedback_type,
        "comment": (comment or "")[:1000] or None,
        "incident_category": incident.get("category"),
        "program_id": incident.get("program_id"),
        "created_at": now,
    }
    db[INTEL_FEEDBACK].insert_one(doc)
    if feedback_type in _MUTE_HINTS:
        _update_mute_hint(db, user_id, incident, now)
    return doc


def _update_mute_hint(db, user_id: str, incident: dict, now: datetime) -> None:
    """Count negative feedback per (user, category, program) and record a
    reversible mute *hint* once the threshold is reached."""
    category = incident.get("category")
    program_id = incident.get("program_id")
    negatives = db[INTEL_FEEDBACK].count_documents({
        "user_id": user_id,
        "incident_category": category,
        "program_id": program_id,
        "feedback_type": {"$in": list(_MUTE_HINTS)},
    })
    if negatives < MUTE_THRESHOLD:
        return
    db[INTEL_PREFERENCES].update_one(
        {"user_id": user_id},
        {"$set": {f"mutes.{category}:{program_id}": {
            "category": category,
            "program_id": program_id,
            "reason": f"{negatives} negative feedback votes",
            "auto": True,
            "updated_at": now,
        }, "updated_at": now}},
        upsert=True,
    )


def get_preferences(db, user_id: str) -> dict:
    doc = db[INTEL_PREFERENCES].find_one({"user_id": user_id}) or {}
    return {
        "user_id": user_id,
        "mutes": doc.get("mutes") or {},
        "min_priority": doc.get("min_priority"),
        "digest_frequency": doc.get("digest_frequency"),
        "updated_at": doc.get("updated_at"),
    }


def set_preferences(db, user_id: str, *, min_priority: str | None = None,
                    digest_frequency: str | None = None,
                    clear_mutes: list[str] | None = None,
                    now: datetime | None = None) -> dict:
    now = now or utcnow()
    updates: dict = {"updated_at": now}
    unsets: dict = {}
    if min_priority is not None:
        updates["min_priority"] = min_priority
    if digest_frequency is not None:
        updates["digest_frequency"] = digest_frequency
    for key in clear_mutes or []:
        unsets[f"mutes.{key}"] = ""
    operations: dict = {"$set": updates}
    if unsets:
        operations["$unset"] = unsets
    db[INTEL_PREFERENCES].update_one({"user_id": user_id}, operations, upsert=True)
    return get_preferences(db, user_id)
