"""MongoDB collections and indexes for Scope Intelligence.

All collections are additive; nothing existing is modified.

``scope_snapshots``       immutable versions (never updated in place)
``scope_rules``           current rules per program (explorer view)
``scope_change_events``   detected change events
``scope_collection_jobs`` collection job status/history
``scope_conflicts``       ambiguous or conflicting rules needing review
``scope_impact_reports``  asset impact analysis per change batch
``scope_audit_logs``      manual/administrative actions
"""

from __future__ import annotations

import logging

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

log = logging.getLogger(__name__)

SCOPE_SNAPSHOTS = "scope_snapshots"
SCOPE_RULES = "scope_rules"
SCOPE_CHANGE_EVENTS = "scope_change_events"
SCOPE_COLLECTION_JOBS = "scope_collection_jobs"
SCOPE_CONFLICTS = "scope_conflicts"
SCOPE_IMPACT_REPORTS = "scope_impact_reports"
SCOPE_AUDIT_LOGS = "scope_audit_logs"


def ensure_scope_indexes(db) -> None:
    """Create additive indexes. Safe to run repeatedly."""
    try:
        db[SCOPE_SNAPSHOTS].create_index(
            [("program_id", ASCENDING), ("version_number", DESCENDING)], unique=True)
        db[SCOPE_SNAPSHOTS].create_index([("program_id", ASCENDING), ("normalized_scope_hash", ASCENDING)])
        db[SCOPE_SNAPSHOTS].create_index([("collected_at", DESCENDING)])

        db[SCOPE_RULES].create_index([("program_id", ASCENDING), ("rule_id", ASCENDING)], unique=True)
        db[SCOPE_RULES].create_index([("rule_type", ASCENDING), ("inclusion", ASCENDING)])
        db[SCOPE_RULES].create_index([("normalized_value", ASCENDING)])
        db[SCOPE_RULES].create_index([("last_seen", DESCENDING)])

        db[SCOPE_CHANGE_EVENTS].create_index([("program_id", ASCENDING), ("detected_at", DESCENDING)])
        db[SCOPE_CHANGE_EVENTS].create_index([("event_type", ASCENDING), ("detected_at", DESCENDING)])
        db[SCOPE_CHANGE_EVENTS].create_index([("priority", ASCENDING), ("detected_at", DESCENDING)])
        db[SCOPE_CHANGE_EVENTS].create_index([("notified", ASCENDING), ("detected_at", ASCENDING)])

        db[SCOPE_COLLECTION_JOBS].create_index([("program_id", ASCENDING), ("finished_at", DESCENDING)])
        db[SCOPE_COLLECTION_JOBS].create_index([("status", ASCENDING), ("finished_at", DESCENDING)])
        db[SCOPE_COLLECTION_JOBS].create_index([("scope", ASCENDING), ("source", ASCENDING), ("finished_at", DESCENDING)])

        # Not unique: a resolved conflict may legitimately recur later
        # as a new unresolved document; code-level dedupe only guards
        # unresolved duplicates.
        db[SCOPE_CONFLICTS].create_index([("program_id", ASCENDING), ("rule_id", ASCENDING), ("resolved", ASCENDING)])
        db[SCOPE_CONFLICTS].create_index([("resolved", ASCENDING), ("last_seen", DESCENDING)])

        db[SCOPE_IMPACT_REPORTS].create_index(
            [("program_id", ASCENDING), ("new_version", DESCENDING), ("old_version", DESCENDING)], unique=True)
        db[SCOPE_IMPACT_REPORTS].create_index([("status", ASCENDING)])

        db[SCOPE_AUDIT_LOGS].create_index([("timestamp", DESCENDING)])
        db[SCOPE_AUDIT_LOGS].create_index([("program_id", ASCENDING), ("timestamp", DESCENDING)])
    except PyMongoError as exc:  # best effort, like Module 01
        log.warning("could not create scope intelligence indexes: %s", exc)


def audit(db, action: str, *, program_id=None, actor: str = "system", details: dict | None = None, now=None) -> None:
    """Append one audit log entry (manual overrides, admin actions)."""
    from core.diff import utcnow

    db[SCOPE_AUDIT_LOGS].insert_one({
        "action": action,
        "program_id": program_id,
        "actor": actor,
        "details": details or {},
        "timestamp": now or utcnow(),
    })
