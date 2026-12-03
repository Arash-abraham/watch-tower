"""Smart Intelligence Engine orchestrator (Module 04).

``run_cycle`` performs one incremental pass:

1. ingest new raw events from all source adapters (idempotent),
2. correlate pending canonical events into groups,
3. create/update/reopen incidents and re-score only the affected ones.

Only pending (new) events trigger work — existing incidents are never
recalculated wholesale on every cycle.
"""

from __future__ import annotations

import logging
from datetime import datetime

from core.intelligence.correlator import Correlator
from core.intelligence.incidents import IncidentManager
from core.intelligence.ingestion import IngestionEngine
from core.intelligence.models import utcnow
from core.intelligence.store import (
    INTEL_EVENTS, INTEL_INCIDENTS, ensure_collections,
)

log = logging.getLogger(__name__)


class SmartIntelligenceEngine:
    def __init__(self, db, *, dedup_window_hours: int = 24,
                 correlation_window_hours: int = 48,
                 weights: dict | None = None, auto_reopen: bool = True,
                 use_relationships: bool = True):
        self.db = db
        ensure_collections(db)
        self.ingestion = IngestionEngine(db, dedup_window_hours=dedup_window_hours)
        self.correlator = Correlator(db, window_hours=correlation_window_hours,
                                     use_relationships=use_relationships)
        self.incidents = IncidentManager(db, weights=weights,
                                         auto_reopen=auto_reopen)

    def run_cycle(self, now: datetime | None = None) -> dict:
        now = now or utcnow()
        ingested = self.ingestion.run(now)
        groups = self.correlator.build_groups(now=now)
        synced = self.incidents.sync_groups(groups, now=now)
        summary = {"ingestion": ingested, "groups": len(groups),
                   "incidents": synced, "at": now}
        log.info("intelligence cycle: %s", summary)
        return summary

    def statistics(self) -> dict:
        events = self.db[INTEL_EVENTS]
        incidents = self.db[INTEL_INCIDENTS]
        by_status: dict[str, int] = {}
        for doc in incidents.find({}, {"status": 1}):
            by_status[doc.get("status", "?")] = by_status.get(doc.get("status", "?"), 0) + 1
        return {
            "events_total": events.count_documents({}),
            "events_noise": events.count_documents({"noise": True}),
            "events_dead_letter": events.count_documents(
                {"processing_status": "DEAD_LETTER"}),
            "incidents_total": incidents.count_documents({}),
            "incidents_by_status": by_status,
        }
