"""Publish recon discoveries as Module 04 canonical intelligence events.

Events are written straight into ``intelligence_events`` with full
provenance (``source_collection="workflow_runs"``, ``source_id=<run_id>``)
and the same deduplication semantics as Module 04's ingestion engine:
an identical logical event inside 24h increments ``occurrences``;
outside the window it is a legitimate recurrence.

Additionally, asset discoveries flow through Module 01's asset engine
(``upsert_asset``), which emits ``asset_events`` documents that Module 04
picks up through its standard adapter — so no change-detection logic is
reimplemented here.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from core.diff import utcnow
from core.intelligence.models import (
    CATEGORY_INFRASTRUCTURE_CHANGE, CATEGORY_TECHNOLOGY_CHANGE,
    CATEGORY_TECHNOLOGY_EXPOSURE, SOURCE_PLATFORM, STATUS_NORMALIZED,
    make_event, utcnow as intel_utcnow, validate_event,
)
from core.intelligence.store import INTEL_EVENTS
from core.recon.models import (
    EVENT_ENDPOINT_DISCOVERED, EVENT_HTTP_SERVICE_DISCOVERED,
    EVENT_SAFE_CHECK_FINDING, EVENT_URL_OBSERVED,
)

log = logging.getLogger(__name__)

DEDUP_WINDOW = timedelta(hours=24)

_EVENT_CATEGORY = {
    EVENT_ENDPOINT_DISCOVERED: CATEGORY_INFRASTRUCTURE_CHANGE,
    EVENT_HTTP_SERVICE_DISCOVERED: CATEGORY_INFRASTRUCTURE_CHANGE,
    EVENT_URL_OBSERVED: CATEGORY_INFRASTRUCTURE_CHANGE,
    EVENT_SAFE_CHECK_FINDING: CATEGORY_TECHNOLOGY_EXPOSURE,
    "TECHNOLOGY_CHANGED": CATEGORY_TECHNOLOGY_CHANGE,
}


def publish_event(db, *, event_type: str, program_id, asset_id, target: str,
                  run_id, workflow_key: str, occurred_at: datetime | None = None,
                  confidence: float = 0.6, evidence: dict | None = None,
                  scope_status: str | None = None, previous_value=None,
                  new_value=None, metadata: dict | None = None) -> str:
    """Insert or dedup-merge one canonical event. Returns 'created'|'merged'|'invalid'."""
    now = occurred_at or utcnow()
    category = _EVENT_CATEGORY.get(event_type, CATEGORY_INFRASTRUCTURE_CHANGE)
    event = make_event(
        event_type=event_type, event_category=category,
        source_module=SOURCE_PLATFORM,
        source_collection="workflow_runs", source_id=str(run_id),
        occurred_at=now, program_id=program_id, asset_id=asset_id,
        previous_value=previous_value, new_value=new_value,
        evidence={**(evidence or {}), "target": target,
                  "source_workflow": workflow_key, "source_run_id": str(run_id)},
        confidence=confidence, scope_status_at_event=scope_status,
        source_provider="recon-workflow",
        metadata=metadata or {},
    )
    problems = validate_event(event)
    if problems:
        log.warning("recon event failed validation: %s", problems)
        return "invalid"

    events = db[INTEL_EVENTS]
    cutoff = now - DEDUP_WINDOW
    existing = events.find_one({
        "deduplication_key": event["deduplication_key"],
        "last_occurred_at": {"$gte": cutoff},
    }, sort=[("last_occurred_at", -1)])
    if existing is not None:
        events.update_one(
            {"_id": existing["_id"]},
            {"$set": {"last_occurred_at": now, "updated_at": utcnow()},
             "$inc": {"occurrences": 1},
             "$addToSet": {"merged_source_ids": str(run_id)}},
        )
        return "merged"
    event["processing_status"] = STATUS_NORMALIZED
    event["occurrences"] = 1
    event["first_occurred_at"] = now
    event["last_occurred_at"] = now
    event["ingested_at"] = utcnow()
    event["merged_source_ids"] = []
    event["noise"] = False
    event["notified"] = False
    events.insert_one(event)
    return "created"
