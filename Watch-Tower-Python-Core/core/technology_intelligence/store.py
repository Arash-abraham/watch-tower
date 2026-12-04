"""MongoDB persistence for technology intelligence.

Collections (all idempotent to create):

``technology_catalog``        canonical technology catalog
``technology_signatures``     signature database snapshot (data, not code)
``technology_observations``   per-asset technology observations
``technology_versions``       version history per asset+technology
``technology_events``         append-only change history (never deleted)
``technology_advisories``     advisory/EOL reference data with freshness
``fingerprint_jobs``          scope-gated fingerprinting job queue
``technology_provider_status``provider health

The legacy Module 01 ``technologies`` collection is kept in sync by
the engine so existing consumers keep working.
"""

from __future__ import annotations

import logging

from pymongo import ASCENDING, DESCENDING

log = logging.getLogger(__name__)

TECHNOLOGY_CATALOG = "technology_catalog"
TECHNOLOGY_SIGNATURES = "technology_signatures"
TECHNOLOGY_OBSERVATIONS = "technology_observations"
TECHNOLOGY_VERSIONS = "technology_versions"
TECHNOLOGY_EVENTS = "technology_events"
TECHNOLOGY_ADVISORIES = "technology_advisories"
FINGERPRINT_JOBS = "fingerprint_jobs"
TECHNOLOGY_PROVIDER_STATUS = "technology_provider_status"

COLLECTIONS = (
    TECHNOLOGY_CATALOG,
    TECHNOLOGY_SIGNATURES,
    TECHNOLOGY_OBSERVATIONS,
    TECHNOLOGY_VERSIONS,
    TECHNOLOGY_EVENTS,
    TECHNOLOGY_ADVISORIES,
    FINGERPRINT_JOBS,
    TECHNOLOGY_PROVIDER_STATUS,
)


def ensure_collections(db) -> None:
    """Create collections and indexes (safe to call repeatedly)."""
    try:
        db[TECHNOLOGY_CATALOG].create_index([("name", ASCENDING)], unique=True)
        db[TECHNOLOGY_CATALOG].create_index([("category", ASCENDING)])

        db[TECHNOLOGY_SIGNATURES].create_index([("signature_id", ASCENDING)], unique=True)
        db[TECHNOLOGY_SIGNATURES].create_index([("technology", ASCENDING), ("enabled", ASCENDING)])

        db[TECHNOLOGY_OBSERVATIONS].create_index(
            [("asset_id", ASCENDING), ("technology", ASCENDING)], unique=True)
        db[TECHNOLOGY_OBSERVATIONS].create_index([("technology", ASCENDING), ("category", ASCENDING)])
        db[TECHNOLOGY_OBSERVATIONS].create_index([("program_id", ASCENDING), ("last_seen", DESCENDING)])
        db[TECHNOLOGY_OBSERVATIONS].create_index([("status", ASCENDING), ("last_seen", DESCENDING)])
        db[TECHNOLOGY_OBSERVATIONS].create_index([("exposure.labels", ASCENDING)])

        db[TECHNOLOGY_VERSIONS].create_index(
            [("asset_id", ASCENDING), ("technology", ASCENDING), ("version", ASCENDING)], unique=True)
        db[TECHNOLOGY_VERSIONS].create_index([("technology", ASCENDING), ("version", ASCENDING)])

        db[TECHNOLOGY_EVENTS].create_index([("asset_id", ASCENDING), ("created_at", DESCENDING)])
        db[TECHNOLOGY_EVENTS].create_index([("event_type", ASCENDING), ("created_at", DESCENDING)])
        db[TECHNOLOGY_EVENTS].create_index([("notified", ASCENDING), ("priority", ASCENDING)])
        db[TECHNOLOGY_EVENTS].create_index([("program_id", ASCENDING), ("created_at", DESCENDING)])

        db[TECHNOLOGY_ADVISORIES].create_index(
            [("source", ASCENDING), ("advisory_id", ASCENDING), ("technology", ASCENDING)], unique=True)
        db[TECHNOLOGY_ADVISORIES].create_index([("technology", ASCENDING)])

        db[FINGERPRINT_JOBS].create_index(
            [("status", ASCENDING), ("priority", DESCENDING), ("created_at", ASCENDING)])
        db[FINGERPRINT_JOBS].create_index([("asset_id", ASCENDING), ("created_at", DESCENDING)])
        db[FINGERPRINT_JOBS].create_index([("program_id", ASCENDING), ("created_at", DESCENDING)])

        db[TECHNOLOGY_PROVIDER_STATUS].create_index([("provider", ASCENDING)], unique=True)
    except Exception as exc:  # pragma: no cover - index races are benign
        log.warning("technology intelligence index creation issue: %s", exc)


def sync_signatures(db, signatures: list[dict], *, now=None) -> int:
    """Mirror the validated signature set into Mongo for the API/UI.

    The JSON files stay authoritative; this snapshot is what the
    dashboard reads. Compiled patterns are stripped. Signatures are
    upserted by ``signature_id`` so operators can flip ``enabled``
    flags through data changes.
    """
    from core.technology_intelligence.models import utcnow
    now = now or utcnow()
    count = 0
    for sig in signatures:
        doc = {k: v for k, v in sig.items() if not k.startswith("_")}
        doc["signature_id"] = doc.pop("id")
        db[TECHNOLOGY_SIGNATURES].update_one(
            {"signature_id": doc["signature_id"]},
            {"$set": {**doc, "updated_at": now}, "$setOnInsert": {"created_at": now}},
            upsert=True,
        )
        count += 1
    return count
