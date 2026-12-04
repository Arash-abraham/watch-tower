"""Program activity analysis from real stored events (Modules 01/03/04/05/06)."""

from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta

from core.asset_intelligence.store import ASSET_EVENTS, ASSETS
from core.diff import utcnow
from core.program_intelligence.timeutils import aware
from core.intelligence.store import INTEL_EVENTS
from core.program_intelligence.models import PROGRAM_EVENTS
from core.recon.store import WORKFLOW_RUNS

log = logging.getLogger(__name__)


def _safe_count(db, collection: str, query: dict) -> int:
    try:
        return db[collection].count_documents(query)
    except Exception as exc:  # noqa: BLE001
        log.warning("count failed on %s: %s", collection, exc)
        return 0


def analyze_activity(db, program_id, *, now=None, window_days: int = 30) -> dict:
    now = now or utcnow()
    cutoff = now - timedelta(days=window_days)

    program_events = _safe_count(db, PROGRAM_EVENTS,
                                 {"program_id": program_id, "occurred_at": {"$gte": cutoff}})
    asset_ids: list = []
    try:
        asset_ids = [a["_id"] for a in db[ASSETS].find({"program_ids": program_id}, {"_id": 1})]
    except Exception as exc:  # noqa: BLE001
        log.warning("asset lookup failed for activity analysis: %s", exc)

    asset_event_breakdown: dict[str, int] = {}
    if asset_ids:
        try:
            counts = Counter()
            for ev in db[ASSET_EVENTS].find({"asset_id": {"$in": asset_ids},
                                             "timestamp": {"$gte": cutoff}},
                                            {"event_type": 1}):
                counts[ev.get("event_type") or "UNKNOWN"] += 1
            asset_event_breakdown = dict(counts)
        except Exception as exc:  # noqa: BLE001
            log.warning("asset events unavailable: %s", exc)

    intel_events = _safe_count(db, INTEL_EVENTS,
                               {"$or": [{"program_id": program_id}, {"evidence.program_id": program_id}],
                                "created_at": {"$gte": cutoff}}) if _collection_exists(db, INTEL_EVENTS) else 0
    recon_runs = _safe_count(db, WORKFLOW_RUNS,
                             {"$or": [{"program_id": program_id}, {"target_program_id": program_id}],
                              "created_at": {"$gte": cutoff}}) if _collection_exists(db, WORKFLOW_RUNS) else 0

    event_types = Counter()
    try:
        for ev in db[PROGRAM_EVENTS].find({"program_id": program_id, "occurred_at": {"$gte": cutoff}},
                                           {"event_type": 1}).limit(500):
            event_types[ev.get("event_type") or "UNKNOWN"] += 1
    except Exception as exc:  # noqa: BLE001
        log.warning("program events unavailable: %s", exc)

    totals = program_events + sum(asset_event_breakdown.values()) + intel_events + recon_runs
    return {
        "program_id": program_id,
        "window_days": window_days,
        "program_intelligence_events": program_events,
        "intel_events": intel_events,
        "recon_runs": recon_runs,
        "asset_event_breakdown": asset_event_breakdown,
        "event_type_breakdown": dict(event_types),
        "total_events_in_window": totals,
        "active": totals > 0,
        "provenance": "modules01-04-05-06",
    }


def _collection_exists(db, name: str) -> bool:
    try:
        return name in db.list_collection_names()
    except Exception:  # noqa: BLE001
        return False
