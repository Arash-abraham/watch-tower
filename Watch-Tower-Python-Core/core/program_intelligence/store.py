"""Mongo indexes for the Program Intelligence collections."""

from __future__ import annotations

from pymongo import ASCENDING, DESCENDING

from core.program_intelligence.models import (
    ADVISORIES, ASSET_SCORES, COMPARISONS, PROGRAM_EVENTS, PROGRAM_SCORES,
    POLICY_HISTORY, PRIORITY_SETTINGS, PROFILES, RECOMMENDATIONS,
    RESEARCH_PLANS, REWARD_HISTORY,
)


def ensure_program_intelligence_indexes(db) -> None:
    try:
        db[PROFILES].create_index([("program_id", ASCENDING)], unique=True)
        db[PROFILES].create_index([("source", ASCENDING), ("slug", ASCENDING)])
        db[PROFILES].create_index([("status", ASCENDING)])
        db[PROFILES].create_index([("max_bounty", DESCENDING)])
        db[PROFILES].create_index([("updated_at", DESCENDING)])

        db[POLICY_HISTORY].create_index([("program_id", ASCENDING), ("recorded_at", DESCENDING)])
        db[REWARD_HISTORY].create_index([("program_id", ASCENDING), ("recorded_at", DESCENDING)])

        db[PROGRAM_EVENTS].create_index([("program_id", ASCENDING), ("occurred_at", DESCENDING)])
        db[PROGRAM_EVENTS].create_index([("event_type", ASCENDING), ("occurred_at", DESCENDING)])

        db[RECOMMENDATIONS].create_index([("program_id", ASCENDING), ("category", ASCENDING), ("status", ASCENDING)])
        db[RECOMMENDATIONS].create_index([("dedup_key", ASCENDING)], unique=True,
                                         partialFilterExpression={"dedup_key": {"$type": "string"}})
        db[RECOMMENDATIONS].create_index([("priority_score", DESCENDING), ("created_at", DESCENDING)])
        db[RECOMMENDATIONS].create_index([("status", ASCENDING), ("expires_at", ASCENDING)])

        db[PROGRAM_SCORES].create_index([("program_id", ASCENDING), ("computed_at", DESCENDING)])
        db[ASSET_SCORES].create_index([("asset_id", ASCENDING), ("computed_at", DESCENDING)])
        db[PRIORITY_SETTINGS].create_index([("settings_id", ASCENDING)], unique=True)

        db[RESEARCH_PLANS].create_index([("program_id", ASCENDING), ("status", ASCENDING)])
        db[RESEARCH_PLANS].create_index([("status", ASCENDING), ("updated_at", DESCENDING)])

        db[ADVISORIES].create_index([("cve_id", ASCENDING)], unique=True,
                                    partialFilterExpression={"cve_id": {"$type": "string"}})
        db[ADVISORIES].create_index([("product", ASCENDING), ("published_at", DESCENDING)])
        db[ADVISORIES].create_index([("source", ASCENDING), ("retrieved_at", DESCENDING)])

        db[COMPARISONS].create_index([("created_at", DESCENDING)])
    except Exception:  # noqa: BLE001 - indexes are best-effort; mirrors Module 05 convention
        import logging

        logging.getLogger(__name__).warning("program intelligence index creation failed", exc_info=True)
