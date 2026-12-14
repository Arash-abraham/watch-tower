"""MongoDB persistence for the Asset Intelligence Engine.

Collections (all additive; existing collections are untouched):

``assets``               unified inventory, unique (asset_type, canonical_value)
``asset_programs``       asset <-> program associations
``asset_observations``   append-only observation history
``asset_relationships``  relationship graph edges
``dns_records``          DNS snapshots (one doc per observed record)
``certificates``         certificate inventory, unique fingerprint
``technologies``         technology observations per asset
``discovery_jobs``       discovery job management (idempotent)
``discovery_sources``    provider health/status
``asset_events``         historical event stream
``asset_statistics``     latest aggregated snapshot (single doc)

Index creation is idempotent and safe on existing production data:
only additive indexes are created, never dropped.
"""

from __future__ import annotations

import logging

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

log = logging.getLogger(__name__)

ASSETS = "assets"
ASSET_PROGRAMS = "asset_programs"
ASSET_OBSERVATIONS = "asset_observations"
ASSET_RELATIONSHIPS = "asset_relationships"
DNS_RECORDS = "dns_records"
CERTIFICATES = "certificates"
TECHNOLOGIES = "technologies"
DISCOVERY_JOBS = "discovery_jobs"
DISCOVERY_SOURCES = "discovery_sources"
ASSET_EVENTS = "asset_events"
ASSET_STATISTICS = "asset_statistics"

ALL_COLLECTIONS = (
    ASSETS,
    ASSET_PROGRAMS,
    ASSET_OBSERVATIONS,
    ASSET_RELATIONSHIPS,
    DNS_RECORDS,
    CERTIFICATES,
    TECHNOLOGIES,
    DISCOVERY_JOBS,
    DISCOVERY_SOURCES,
    ASSET_EVENTS,
    ASSET_STATISTICS,
)


def ensure_asset_indexes(db) -> None:
    """Create additive indexes. Safe to run repeatedly."""
    try:
        db[ASSETS].create_index([("asset_type", ASCENDING), ("canonical_value", ASCENDING)], unique=True)
        db[ASSETS].create_index([("scope_status", ASCENDING), ("last_seen", DESCENDING)])
        db[ASSETS].create_index([("status", ASCENDING), ("last_seen", DESCENDING)])
        db[ASSETS].create_index([("first_seen", DESCENDING)])
        db[ASSETS].create_index([("program_ids", ASCENDING)])
        db[ASSETS].create_index([("normalized_value", ASCENDING)])

        db[ASSET_PROGRAMS].create_index([("asset_id", ASCENDING), ("program_id", ASCENDING)], unique=True)
        db[ASSET_PROGRAMS].create_index([("program_id", ASCENDING), ("scope_status", ASCENDING)])

        db[ASSET_OBSERVATIONS].create_index([("asset_id", ASCENDING), ("observed_at", DESCENDING)])
        db[ASSET_OBSERVATIONS].create_index([("provider", ASCENDING), ("observed_at", DESCENDING)])

        db[ASSET_RELATIONSHIPS].create_index(
            [("source_asset_id", ASCENDING), ("target_asset_id", ASCENDING), ("relationship_type", ASCENDING)],
            unique=True,
        )
        db[ASSET_RELATIONSHIPS].create_index([("target_asset_id", ASCENDING), ("relationship_type", ASCENDING)])
        db[ASSET_RELATIONSHIPS].create_index([("relationship_type", ASCENDING), ("status", ASCENDING)])

        db[DNS_RECORDS].create_index([("hostname", ASCENDING), ("record_type", ASCENDING), ("value", ASCENDING), ("observed_at", DESCENDING)])
        db[DNS_RECORDS].create_index([("asset_id", ASCENDING), ("observed_at", DESCENDING)])

        db[CERTIFICATES].create_index([("fingerprint", ASCENDING)], unique=True)
        db[CERTIFICATES].create_index([("valid_to", ASCENDING)])
        db[CERTIFICATES].create_index([("common_name", ASCENDING)])

        db[TECHNOLOGIES].create_index([("asset_id", ASCENDING), ("name", ASCENDING), ("version", ASCENDING)], unique=True)
        db[TECHNOLOGIES].create_index([("name", ASCENDING), ("category", ASCENDING)])

        db[DISCOVERY_JOBS].create_index([("idempotency_key", ASCENDING)], unique=True)
        db[DISCOVERY_JOBS].create_index([("status", ASCENDING), ("created_at", DESCENDING)])
        db[DISCOVERY_JOBS].create_index([("program_id", ASCENDING), ("created_at", DESCENDING)])

        db[DISCOVERY_SOURCES].create_index([("provider", ASCENDING)], unique=True)

        db[ASSET_EVENTS].create_index([("asset_id", ASCENDING), ("timestamp", DESCENDING)])
        db[ASSET_EVENTS].create_index([("event_type", ASCENDING), ("timestamp", DESCENDING)])
        db[ASSET_EVENTS].create_index([("program_id", ASCENDING), ("timestamp", DESCENDING)])
        db[ASSET_EVENTS].create_index([("notification_pending", ASCENDING), ("timestamp", ASCENDING)])
    except PyMongoError as exc:  # index creation is best effort
        log.warning("could not create asset intelligence indexes: %s", exc)
