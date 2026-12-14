"""MongoDB collections and indexes for the Smart Intelligence Engine.

All collections are additive; nothing existing is modified.

``intelligence_events``       canonical normalized events (dedup-merged)
``intelligence_incidents``    grouped intelligence incidents
``intelligence_scores``       append-only score calculations (reproducibility)
``intelligence_feedback``     explicit user feedback
``intelligence_preferences``  per-user/per-program tuning (reversible)
``intelligence_audit_logs``   manual incident changes and admin actions
``intelligence_state``        adapter cursors + digest/notification state

Raw source events are NOT copied: ``asset_events``,
``scope_change_events``, ``technology_events`` and ``changes`` remain
the immutable raw store; canonical events keep provenance through
``source_collection``/``source_id``.
"""

from __future__ import annotations

import logging

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

log = logging.getLogger(__name__)

INTEL_EVENTS = "intelligence_events"
INTEL_INCIDENTS = "intelligence_incidents"
INTEL_SCORES = "intelligence_scores"
INTEL_FEEDBACK = "intelligence_feedback"
INTEL_PREFERENCES = "intelligence_preferences"
INTEL_AUDIT_LOGS = "intelligence_audit_logs"
INTEL_STATE = "intelligence_state"

COLLECTIONS = (
    INTEL_EVENTS, INTEL_INCIDENTS, INTEL_SCORES, INTEL_FEEDBACK,
    INTEL_PREFERENCES, INTEL_AUDIT_LOGS, INTEL_STATE,
)

STATE_CURSORS_ID = "intelligence_cursors"
STATE_NOTIFY_ID = "intelligence_notification_state"


def ensure_collections(db) -> None:
    """Create indexes; safe to run repeatedly (mongomock compatible)."""
    try:
        ev = db[INTEL_EVENTS]
        ev.create_index([("deduplication_key", ASCENDING), ("last_occurred_at", DESCENDING)])
        ev.create_index([("source_collection", ASCENDING), ("source_id", ASCENDING)])
        ev.create_index([("event_type", ASCENDING), ("occurred_at", DESCENDING)])
        ev.create_index([("event_category", ASCENDING), ("occurred_at", DESCENDING)])
        ev.create_index([("source_module", ASCENDING), ("occurred_at", DESCENDING)])
        ev.create_index([("program_id", ASCENDING), ("occurred_at", DESCENDING)])
        ev.create_index([("asset_id", ASCENDING), ("occurred_at", DESCENDING)])
        ev.create_index([("processing_status", ASCENDING)])
        ev.create_index([("incident_id", ASCENDING)])
        ev.create_index([("noise", ASCENDING), ("occurred_at", DESCENDING)])

        inc = db[INTEL_INCIDENTS]
        inc.create_index([("status", ASCENDING), ("last_seen", DESCENDING)])
        inc.create_index([("priority", ASCENDING), ("priority_score", DESCENDING)])
        inc.create_index([("program_id", ASCENDING), ("last_seen", DESCENDING)])
        inc.create_index([("primary_asset_id", ASCENDING)])
        inc.create_index([("category", ASCENDING), ("last_seen", DESCENDING)])
        inc.create_index([("correlation_key", ASCENDING), ("status", ASCENDING)])

        db[INTEL_SCORES].create_index([("incident_id", ASCENDING), ("calculated_at", DESCENDING)])
        db[INTEL_SCORES].create_index([("model_version", ASCENDING)])

        db[INTEL_FEEDBACK].create_index([("incident_id", ASCENDING), ("created_at", DESCENDING)])
        db[INTEL_FEEDBACK].create_index([("user_id", ASCENDING), ("feedback_type", ASCENDING)])

        db[INTEL_PREFERENCES].create_index([("user_id", ASCENDING)])

        db[INTEL_AUDIT_LOGS].create_index([("incident_id", ASCENDING), ("created_at", DESCENDING)])
    except PyMongoError:  # pragma: no cover - index creation is best effort
        log.exception("failed to ensure intelligence indexes")
