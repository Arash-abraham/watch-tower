"""Append-only technology history.

Exactly eight event types exist (see models). History is never
deleted. Absence of evidence is not evidence of absence: a
technology is only marked REMOVED_FROM_OBSERVATION after a
configurable number of consecutive misses, and even then the event
says "removed from observation", not "removed from the asset".
"""

from __future__ import annotations

import logging

from core.technology_intelligence.models import (
    EVENT_PRIORITIES, EVENT_TYPES, PRIORITY_INFO, utcnow,
)
from core.technology_intelligence.store import TECHNOLOGY_EVENTS

log = logging.getLogger(__name__)


def make_event(event_type: str, *, asset_id=None, technology: str | None = None,
               program_id=None, hostname: str | None = None, old=None, new=None,
               detail: dict | None = None, provider: str | None = None,
               priority: str | None = None, now=None, notified: bool = False) -> dict:
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown technology event type: {event_type!r}")
    now = now or utcnow()
    return {
        "event_type": event_type,
        "asset_id": asset_id,
        "technology": (technology or "").lower() or None,
        "program_id": program_id,
        "hostname": hostname,
        "old": old,
        "new": new,
        "detail": detail or {},
        "provider": provider,
        "priority": priority or EVENT_PRIORITIES.get(event_type, PRIORITY_INFO),
        "notified": notified,
        "created_at": now,
    }


def record(db, event: dict):
    """Append one event. Events are immutable once written."""
    result = db[TECHNOLOGY_EVENTS].insert_one(dict(event))
    return result.inserted_id


def record_many(db, events: list[dict]) -> int:
    if not events:
        return 0
    db[TECHNOLOGY_EVENTS].insert_many([dict(e) for e in events])
    return len(events)


def classify_change(*, previous: dict | None, current: dict | None,
                    provider_failed: bool = False, evidence_missing: bool = False) -> str:
    """Separate real change from observation noise.

    Returns one of ``REAL_CHANGE``, ``VERSION_CHANGE``,
    ``CONFIDENCE_CHANGE``, ``PROVIDER_FAILURE``, ``MISSING_EVIDENCE``
    or ``NO_CHANGE`` so downstream consumers never treat a provider
    hiccup as a technology migration.
    """
    if provider_failed:
        return "PROVIDER_FAILURE"
    if evidence_missing:
        return "MISSING_EVIDENCE"
    if previous is None and current is not None:
        return "REAL_CHANGE"
    if previous is not None and current is None:
        return "REAL_CHANGE"
    if previous is None and current is None:
        return "NO_CHANGE"
    if (previous.get("version") or None) != (current.get("version") or None):
        return "VERSION_CHANGE"
    if abs(float(previous.get("confidence") or 0) - float(current.get("confidence") or 0)) > 1e-9:
        return "CONFIDENCE_CHANGE"
    return "NO_CHANGE"
