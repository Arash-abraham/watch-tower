"""Canonical event model, categories, incident lifecycle and constants.

Design decisions
----------------
* Source collections (``asset_events``, ``scope_change_events``,
  ``technology_events``, ``changes``) remain the immutable raw event
  store. Canonical events reference them through ``source_collection``
  + ``source_id`` instead of copying payloads twice; normalization
  never rewrites the originals.
* ``occurred_at`` is the moment the source says the change happened
  (its own timestamp); ``observed_at`` is when the source recorded it;
  ``ingested_at`` is when this engine normalized it.
* Deduplication merges repeated observations of the same logical event
  inside a configurable window by incrementing ``occurrences`` — the
  individual source documents stay available for audit via provenance.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

SCHEMA_VERSION = 1
SCORING_MODEL_VERSION = "intel-scoring-1.0"

# --- source modules ----------------------------------------------------------
SOURCE_ASSET = "asset_intelligence"
SOURCE_SCOPE = "scope_intelligence"
SOURCE_TECHNOLOGY = "technology_intelligence"
SOURCE_PLATFORM = "platform"
SOURCE_MODULES = (SOURCE_ASSET, SOURCE_SCOPE, SOURCE_TECHNOLOGY, SOURCE_PLATFORM)

# --- intelligence categories (section 13) -------------------------------------
CATEGORY_ASSET_DISCOVERY = "ASSET_DISCOVERY"
CATEGORY_SCOPE_CHANGE = "SCOPE_CHANGE"
CATEGORY_INFRASTRUCTURE_CHANGE = "INFRASTRUCTURE_CHANGE"
CATEGORY_DNS_CHANGE = "DNS_CHANGE"
CATEGORY_CERTIFICATE_CHANGE = "CERTIFICATE_CHANGE"
CATEGORY_TECHNOLOGY_CHANGE = "TECHNOLOGY_CHANGE"
CATEGORY_TECHNOLOGY_EXPOSURE = "TECHNOLOGY_EXPOSURE"
CATEGORY_PROGRAM_CHANGE = "PROGRAM_CHANGE"
CATEGORY_PROVIDER_HEALTH = "PROVIDER_HEALTH"
CATEGORY_RELATIONSHIP_CHANGE = "ASSET_RELATIONSHIP_CHANGE"
CATEGORY_MULTI_SIGNAL = "MULTI_SIGNAL_CHANGE"

CATEGORIES = (
    CATEGORY_ASSET_DISCOVERY, CATEGORY_SCOPE_CHANGE,
    CATEGORY_INFRASTRUCTURE_CHANGE, CATEGORY_DNS_CHANGE,
    CATEGORY_CERTIFICATE_CHANGE, CATEGORY_TECHNOLOGY_CHANGE,
    CATEGORY_TECHNOLOGY_EXPOSURE, CATEGORY_PROGRAM_CHANGE,
    CATEGORY_PROVIDER_HEALTH, CATEGORY_RELATIONSHIP_CHANGE,
    CATEGORY_MULTI_SIGNAL,
)

# --- processing status ---------------------------------------------------------
STATUS_NORMALIZED = "NORMALIZED"
STATUS_CORRELATED = "CORRELATED"
STATUS_DEAD_LETTER = "DEAD_LETTER"
PROCESSING_STATUSES = (STATUS_NORMALIZED, STATUS_CORRELATED, STATUS_DEAD_LETTER)

# --- priority levels (same bands as Modules 02/03) ----------------------------
PRIORITY_CRITICAL = "CRITICAL"
PRIORITY_HIGH = "HIGH"
PRIORITY_MEDIUM = "MEDIUM"
PRIORITY_LOW = "LOW"
PRIORITY_INFO = "INFO"
PRIORITIES = (PRIORITY_CRITICAL, PRIORITY_HIGH, PRIORITY_MEDIUM, PRIORITY_LOW, PRIORITY_INFO)

PRIORITY_RANK = {p: i for i, p in enumerate(PRIORITIES)}


def score_to_priority(score: float) -> str:
    if score >= 80:
        return PRIORITY_CRITICAL
    if score >= 60:
        return PRIORITY_HIGH
    if score >= 40:
        return PRIORITY_MEDIUM
    if score >= 20:
        return PRIORITY_LOW
    return PRIORITY_INFO


# --- incident lifecycle (section 10) -------------------------------------------
INCIDENT_OPEN = "OPEN"
INCIDENT_ACKNOWLEDGED = "ACKNOWLEDGED"
INCIDENT_INVESTIGATING = "INVESTIGATING"
INCIDENT_RESOLVED = "RESOLVED"
INCIDENT_DISMISSED = "DISMISSED"
INCIDENT_REOPENED = "REOPENED"
INCIDENT_STATUSES = (
    INCIDENT_OPEN, INCIDENT_ACKNOWLEDGED, INCIDENT_INVESTIGATING,
    INCIDENT_RESOLVED, INCIDENT_DISMISSED, INCIDENT_REOPENED,
)
# Statuses that still accept newly correlated events.
INCIDENT_ACTIVE_STATUSES = (INCIDENT_OPEN, INCIDENT_ACKNOWLEDGED,
                            INCIDENT_INVESTIGATING, INCIDENT_REOPENED)
# Allowed manual transitions: current -> set of next statuses.
INCIDENT_TRANSITIONS = {
    INCIDENT_OPEN: {INCIDENT_ACKNOWLEDGED, INCIDENT_INVESTIGATING,
                    INCIDENT_RESOLVED, INCIDENT_DISMISSED},
    INCIDENT_ACKNOWLEDGED: {INCIDENT_INVESTIGATING, INCIDENT_RESOLVED, INCIDENT_DISMISSED},
    INCIDENT_INVESTIGATING: {INCIDENT_RESOLVED, INCIDENT_DISMISSED, INCIDENT_ACKNOWLEDGED},
    INCIDENT_RESOLVED: {INCIDENT_REOPENED},
    INCIDENT_DISMISSED: {INCIDENT_REOPENED},
    INCIDENT_REOPENED: {INCIDENT_ACKNOWLEDGED, INCIDENT_INVESTIGATING,
                        INCIDENT_RESOLVED, INCIDENT_DISMISSED},
}

# --- feedback (section 18) ------------------------------------------------------
FEEDBACK_USEFUL = "USEFUL"
FEEDBACK_NOT_USEFUL = "NOT_USEFUL"
FEEDBACK_DUPLICATE = "DUPLICATE"
FEEDBACK_BAD_CORRELATION = "INCORRECT_CORRELATION"
FEEDBACK_BAD_PRIORITY = "INCORRECT_PRIORITY"
FEEDBACK_FALSE_POSITIVE = "FALSE_POSITIVE"
FEEDBACK_NEEDS_INVESTIGATION = "NEEDS_INVESTIGATION"
FEEDBACK_TYPES = (
    FEEDBACK_USEFUL, FEEDBACK_NOT_USEFUL, FEEDBACK_DUPLICATE,
    FEEDBACK_BAD_CORRELATION, FEEDBACK_BAD_PRIORITY,
    FEEDBACK_FALSE_POSITIVE, FEEDBACK_NEEDS_INVESTIGATION,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _stable(value) -> str:
    """JSON-serialize a value deterministically for hashing."""
    try:
        return json.dumps(value, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return str(value)


def deduplication_key(*, source_module: str, event_type: str, program_id=None,
                      asset_id=None, previous_value=None, new_value=None,
                      source_provider: str | None = None) -> str:
    """Stable identity for one logical change.

    Deliberately excludes timestamps: the dedup *window* decides whether
    two identical-looking events are one logical change or a legitimate
    recurrence (handled in the ingestion engine).
    """
    payload = "|".join([
        source_module, event_type, str(program_id), str(asset_id),
        source_provider or "", _stable(previous_value), _stable(new_value),
    ])
    return hashlib.sha256(payload.encode("utf-8", "replace")).hexdigest()[:40]


def validate_event(event: dict) -> list[str]:
    """Return a list of validation problems (empty = valid)."""
    problems: list[str] = []
    if not isinstance(event, dict):
        return ["event is not a mapping"]
    if not event.get("event_type") or not isinstance(event.get("event_type"), str):
        problems.append("missing event_type")
    if event.get("source_module") not in SOURCE_MODULES:
        problems.append("unknown source_module")
    if event.get("event_category") not in CATEGORIES:
        problems.append("unknown event_category")
    occurred = event.get("occurred_at")
    if not isinstance(occurred, datetime):
        problems.append("occurred_at must be a datetime")
    confidence = event.get("confidence")
    if not isinstance(confidence, (int, float)) or not 0.0 <= float(confidence) <= 1.0:
        problems.append("confidence must be within [0, 1]")
    if event.get("schema_version") != SCHEMA_VERSION:
        problems.append("unsupported schema_version")
    return problems


def make_event(*, event_type: str, event_category: str, source_module: str,
               source_collection: str, source_id, occurred_at: datetime,
               observed_at: datetime | None = None, program_id=None, asset_id=None,
               related_asset_ids: list | None = None, previous_value=None,
               new_value=None, evidence: dict | None = None, confidence: float = 0.5,
               scope_status_at_event: str | None = None, source_provider: str | None = None,
               metadata: dict | None = None) -> dict:
    """Build a canonical event dict (not yet persisted)."""
    return {
        "schema_version": SCHEMA_VERSION,
        "event_type": event_type,
        "event_category": event_category,
        "source_module": source_module,
        "source_collection": source_collection,
        "source_id": source_id,
        "source_provider": source_provider,
        "program_id": program_id,
        "asset_id": asset_id,
        "related_asset_ids": related_asset_ids or [],
        "occurred_at": occurred_at,
        "observed_at": observed_at or occurred_at,
        "previous_value": previous_value,
        "new_value": new_value,
        "evidence": evidence or {},
        "confidence": max(0.0, min(1.0, float(confidence))),
        "scope_status_at_event": scope_status_at_event,
        "metadata": metadata or {},
        "deduplication_key": deduplication_key(
            source_module=source_module, event_type=event_type,
            program_id=program_id, asset_id=asset_id,
            previous_value=previous_value, new_value=new_value,
            source_provider=source_provider,
        ),
    }
