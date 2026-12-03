"""Scope intelligence engine — orchestrates the full pipeline.

For one program document (as stored by the collector):

1. record a snapshot (only when the normalized scope changed);
2. diff against the previous version;
3. emit structured change events with priority scores;
4. detect rule conflicts;
5. re-evaluate only the affected Module 01 assets;
6. compute (or queue) an impact report.

Collection failures are tracked in ``scope_collection_jobs`` and
NEVER treated as scope changes: a failed fetch does not create a
snapshot, does not remove rules and does not reclassify assets.
"""

from __future__ import annotations

import logging

from core.diff import utcnow
from core.scope_intelligence import correlation, events as events_mod, impact as impact_mod
from core.scope_intelligence.differ import diff_snapshots
from core.scope_intelligence.evaluator import ScopeEvaluator
from core.scope_intelligence.models import (
    COLLECTION_FAILED,
    COLLECTION_SUCCESS,
    COLLECTION_UNCHANGED,
    EVENT_COLLECTION_FAILED,
    EVENT_COLLECTION_RECOVERED,
    IMPACT_NEUTRAL,
)
from core.scope_intelligence.snapshots import SnapshotManager
from core.scope_intelligence.store import (
    SCOPE_CHANGE_EVENTS,
    SCOPE_COLLECTION_JOBS,
    SCOPE_SNAPSHOTS,
    audit,
    ensure_scope_indexes,
)

log = logging.getLogger(__name__)

# Above this many associated assets the impact report is queued for
# asynchronous processing instead of being computed inline.
ASYNC_IMPACT_THRESHOLD = 2000


class ScopeIntelligenceEngine:
    def __init__(self, db, *, async_impact_threshold: int = ASYNC_IMPACT_THRESHOLD):
        self.db = db
        self.snapshots = SnapshotManager(db)
        self.async_impact_threshold = async_impact_threshold
        ensure_scope_indexes(db)

    # ------------------------------------------------------------------
    # Per-program pipeline
    # ------------------------------------------------------------------

    def process_program(self, program: dict, *, now=None, correlate: bool = True) -> dict:
        """Run the full pipeline for one stored program document."""
        now = now or utcnow()
        result = self.snapshots.record(program, now=now)
        summary = {
            "program_id": program.get("_id"),
            "slug": program.get("slug"),
            "created_version": None,
            "events": 0,
            "conflicts": 0,
            "reclassified": 0,
            "impact": None,
        }
        if not result["created"]:
            self._record_job(program, COLLECTION_UNCHANGED, now=now)
            return summary

        snapshot, previous = result["snapshot"], result["previous"]
        summary["created_version"] = snapshot["version_number"]
        diff = diff_snapshots(previous, snapshot)

        built = events_mod.build_events(program, diff, old_snapshot=previous,
                                        new_snapshot=snapshot, now=now)
        summary["events"] = events_mod.persist_events(self.db, built)

        evaluator = ScopeEvaluator.from_snapshot(snapshot)
        conflicts = events_mod.record_conflicts(self.db, program, evaluator, snapshot, now=now)
        summary["conflicts"] = len(conflicts)

        if previous is not None:
            if correlate:
                counters = correlation.reclassify_affected_assets(
                    self.db, program, diff, evaluator, now=now)
                summary["reclassified"] = counters["reclassified"]
            asset_count = self._associated_asset_count(program)
            if asset_count > self.async_impact_threshold:
                impact_mod.queue_impact(self.db, program,
                                        previous["version_number"], snapshot["version_number"],
                                        now=now)
                summary["impact"] = "QUEUED"
            else:
                report = impact_mod.compute_impact(self.db, program, diff, previous, snapshot, now=now)
                impact_mod.persist_impact(self.db, report)
                summary["impact"] = report["counts"]

        self._record_job(program, COLLECTION_SUCCESS, now=now,
                         detail={"version": snapshot["version_number"], "events": summary["events"]})
        return summary

    # ------------------------------------------------------------------
    # Collection health
    # ------------------------------------------------------------------

    def record_source_failure(self, source: str, error: str, *, now=None) -> None:
        """A whole-source fetch failed. Track it; never touch scope."""
        now = now or utcnow()
        self.db[SCOPE_COLLECTION_JOBS].insert_one({
            "scope": "source",
            "source": source,
            "program_id": None,
            "status": COLLECTION_FAILED,
            "error": error,
            "finished_at": now,
        })
        self._emit_health_event(source, EVENT_COLLECTION_FAILED, error, now=now)

    def record_source_success(self, source: str, *, programs: int = 0, now=None) -> None:
        now = now or utcnow()
        last = self.db[SCOPE_COLLECTION_JOBS].find_one(
            {"scope": "source", "source": source}, sort=[("finished_at", -1)])
        self.db[SCOPE_COLLECTION_JOBS].insert_one({
            "scope": "source",
            "source": source,
            "program_id": None,
            "status": COLLECTION_SUCCESS,
            "programs": programs,
            "finished_at": now,
        })
        if last is not None and last.get("status") == COLLECTION_FAILED:
            self._emit_health_event(source, EVENT_COLLECTION_RECOVERED,
                                    f"collection recovered after failure: {last.get('error')}",
                                    now=now)

    def _record_job(self, program: dict, status: str, *, now=None, detail=None, error=None) -> None:
        self.db[SCOPE_COLLECTION_JOBS].insert_one({
            "scope": "program",
            "source": program.get("source"),
            "slug": program.get("slug"),
            "program_id": program.get("_id"),
            "status": status,
            "detail": detail,
            "error": error,
            "finished_at": now or utcnow(),
        })

    def _emit_health_event(self, source: str, event_type: str, message: str, *, now=None) -> None:
        self.db[SCOPE_CHANGE_EVENTS].insert_one({
            "program_id": None,
            "source": source,
            "slug": None,
            "program_name": None,
            "event_type": event_type,
            "impact": IMPACT_NEUTRAL,
            "confidence": "HIGH",
            "priority": "HIGH" if event_type == EVENT_COLLECTION_FAILED else "INFO",
            "priority_score": 60.0 if event_type == EVENT_COLLECTION_FAILED else 10.0,
            "priority_factors": [{"factor": "collection_health", "points": 0, "detail": message}],
            "detail": {"message": message},
            "old_version": None,
            "new_version": None,
            "snapshot_id": None,
            "detected_at": now or utcnow(),
            "notified": False,
        })

    def _associated_asset_count(self, program: dict) -> int:
        try:
            from core.asset_intelligence.store import ASSET_PROGRAMS

            return self.db[ASSET_PROGRAMS].count_documents({"program_id": program.get("_id")})
        except Exception:  # pragma: no cover - defensive
            return 0

    def drain_refresh_requests(self, *, source: str | None = None, now=None, limit: int = 50) -> int:
        """Process QUEUED refresh requests created via the Laravel API.

        The job carries (source, slug); the program document is looked
        up fresh so the request operates on current collector data.
        """
        now = now or utcnow()
        query = {"scope": "refresh_request", "status": "QUEUED"}
        if source:
            query["source"] = source
        processed = 0
        for job in self.db[SCOPE_COLLECTION_JOBS].find(query).limit(limit):
            program = self.db["programs"].find_one(
                {"source": job.get("source"), "slug": job.get("slug")})
            if program is None:
                self.db[SCOPE_COLLECTION_JOBS].update_one(
                    {"_id": job["_id"]},
                    {"$set": {"status": COLLECTION_FAILED,
                              "error": "program not found", "finished_at": now}})
                processed += 1
                continue
            try:
                summary = self.process_program(program, now=now)
                status = COLLECTION_SUCCESS if summary.get("created_version") else COLLECTION_UNCHANGED
                self.db[SCOPE_COLLECTION_JOBS].update_one(
                    {"_id": job["_id"]},
                    {"$set": {"status": status, "finished_at": now,
                              "detail": {"version": summary.get("created_version"),
                                         "events": summary.get("events", 0)}}})
            except Exception as exc:  # noqa: BLE001 - one bad job must not stop the rest
                log.warning("refresh request failed for %s/%s: %s",
                            job.get("source"), job.get("slug"), exc)
                self.db[SCOPE_COLLECTION_JOBS].update_one(
                    {"_id": job["_id"]},
                    {"$set": {"status": COLLECTION_FAILED, "error": str(exc), "finished_at": now}})
            processed += 1
        return processed

    # ------------------------------------------------------------------
    # Manual overrides (always explicit and audited)
    # ------------------------------------------------------------------

    def apply_manual_override(self, program: dict, asset_value: str, asset_type: str,
                              new_status: str, *, actor: str, reason: str, now=None) -> dict:
        """Manually override one asset's scope status for one program.

        Overrides never happen silently: the change is written to
        ``scope_audit_logs`` with actor and reason, and the
        association is flagged ``manual_override: True``.
        """
        from core.asset_intelligence.store import ASSET_PROGRAMS, ASSETS

        now = now or utcnow()
        if not reason or not actor:
            raise ValueError("manual overrides require an actor and a reason")
        asset = self.db[ASSETS].find_one({"canonical_value": asset_value, "asset_type": asset_type})
        if asset is None:
            raise ValueError(f"unknown asset: {asset_type} {asset_value}")
        assoc = self.db[ASSET_PROGRAMS].find_one(
            {"asset_id": asset["_id"], "program_id": program.get("_id")})
        old_status = (assoc or {}).get("scope_status")
        self.db[ASSET_PROGRAMS].update_one(
            {"asset_id": asset["_id"], "program_id": program.get("_id")},
            {"$set": {"scope_status": new_status, "manual_override": True,
                      "override_reason": reason, "override_actor": actor,
                      "override_at": now, "last_seen": now},
             "$setOnInsert": {"asset_id": asset["_id"], "program_id": program.get("_id"),
                              "first_seen": now, "source": program.get("source"),
                              "slug": program.get("slug")}},
            upsert=True,
        )
        audit(self.db, "manual_scope_override", actor=actor,
              program_id=program.get("_id"),
              details={"asset": asset_value, "asset_type": asset_type,
                       "old_status": old_status, "new_status": new_status, "reason": reason},
              now=now)
        return {"asset": asset_value, "old_status": old_status, "new_status": new_status}

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    def statistics(self) -> dict:
        events = self.db[SCOPE_CHANGE_EVENTS]
        by_type = {row["_id"]: row["count"] for row in events.aggregate(
            [{"$group": {"_id": "$event_type", "count": {"$sum": 1}}}])}
        by_priority = {row["_id"]: row["count"] for row in events.aggregate(
            [{"$group": {"_id": "$priority", "count": {"$sum": 1}}}])}
        by_impact = {row["_id"]: row["count"] for row in events.aggregate(
            [{"$group": {"_id": "$impact", "count": {"$sum": 1}}}])}
        return {
            "snapshots": self.db[SCOPE_SNAPSHOTS].count_documents({}),
            "programs_tracked": len(self.db[SCOPE_SNAPSHOTS].distinct("program_id")),
            "events_total": events.count_documents({}),
            "events_by_type": by_type,
            "events_by_priority": by_priority,
            "events_by_impact": by_impact,
        }
