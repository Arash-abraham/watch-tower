"""Scope change impact analysis.

Answers "which known assets changed authorization state because of
this scope change?" with explicit counts. Reports are persisted in
``scope_impact_reports`` and can be computed asynchronously for
large programs (status QUEUED -> RUNNING -> DONE/FAILED).
"""

from __future__ import annotations

import logging

from core.asset_intelligence.store import ASSET_PROGRAMS, ASSETS
from core.diff import utcnow
from core.scope_intelligence.correlation import _TYPE_MAP, asset_affected, changed_rules_of
from core.scope_intelligence.evaluator import ScopeEvaluator
from core.scope_intelligence.models import SCOPE_CONFLICT, SCOPE_IN, SCOPE_OUT, SCOPE_UNKNOWN
from core.scope_intelligence.store import SCOPE_IMPACT_REPORTS

log = logging.getLogger(__name__)


def compute_impact(db, program: dict, diff: dict, old_snapshot: dict | None,
                   new_snapshot: dict, *, now=None, sample_limit: int = 50) -> dict:
    """Compare old-vs-new evaluation for every associated asset.

    Only assets matched by a changed rule are evaluated in detail;
    other assets cannot have changed state and are counted as
    unaffected.
    """
    now = now or utcnow()
    old_eval = ScopeEvaluator.from_snapshot(old_snapshot) if old_snapshot else None
    new_eval = ScopeEvaluator.from_snapshot(new_snapshot)
    changed = [r for r in changed_rules_of(diff) if r.get("valid", True)]

    counts = {
        "total_assets": 0,
        "affected_assets": 0,
        "newly_in_scope": 0,
        "newly_out_of_scope": 0,
        "newly_unknown": 0,
        "newly_conflict": 0,
        "unchanged": 0,
    }
    samples: dict[str, list] = {"newly_in_scope": [], "newly_out_of_scope": [],
                                "newly_unknown": [], "newly_conflict": []}

    for assoc in db[ASSET_PROGRAMS].find({"program_id": program.get("_id")}):
        asset = db[ASSETS].find_one({"_id": assoc["asset_id"]},
                                    {"asset_type": 1, "canonical_value": 1})
        if asset is None:
            continue
        counts["total_assets"] += 1
        asset_type = asset.get("asset_type")
        canonical = asset.get("canonical_value")
        if not asset_affected(changed, asset_type, canonical):
            counts["unchanged"] += 1
            continue
        counts["affected_assets"] += 1
        mapped = _TYPE_MAP.get(asset_type)
        new_status = new_eval.evaluate(canonical, mapped)["scope_status"]
        old_status = (old_eval.evaluate(canonical, mapped)["scope_status"]
                      if old_eval else assoc.get("scope_status") or SCOPE_UNKNOWN)
        if new_status == old_status:
            counts["unchanged"] += 1
            continue
        key = {
            SCOPE_IN: "newly_in_scope",
            SCOPE_OUT: "newly_out_of_scope",
            SCOPE_UNKNOWN: "newly_unknown",
            SCOPE_CONFLICT: "newly_conflict",
        }.get(new_status)
        if key:
            counts[key] += 1
            if len(samples[key]) < sample_limit:
                samples[key].append({"asset": canonical, "asset_type": asset_type,
                                     "old_status": old_status, "new_status": new_status})

    return {
        "program_id": program.get("_id"),
        "source": program.get("source"),
        "slug": program.get("slug"),
        "program_name": program.get("program_name"),
        "old_version": diff.get("old_version"),
        "new_version": diff.get("new_version"),
        "counts": counts,
        "samples": samples,
        "status": "DONE",
        "computed_at": now,
    }


def persist_impact(db, report: dict) -> dict:
    db[SCOPE_IMPACT_REPORTS].update_one(
        {"program_id": report["program_id"], "new_version": report["new_version"],
         "old_version": report["old_version"]},
        {"$set": report},
        upsert=True,
    )
    return report


def queue_impact(db, program: dict, old_version, new_version, *, now=None) -> dict:
    """Queue an impact computation (for large programs / API trigger)."""
    now = now or utcnow()
    doc = {
        "program_id": program.get("_id"),
        "source": program.get("source"),
        "slug": program.get("slug"),
        "program_name": program.get("program_name"),
        "old_version": old_version,
        "new_version": new_version,
        "counts": None,
        "samples": None,
        "status": "QUEUED",
        "queued_at": now,
    }
    db[SCOPE_IMPACT_REPORTS].update_one(
        {"program_id": doc["program_id"], "new_version": new_version, "old_version": old_version},
        {"$setOnInsert": doc},
        upsert=True,
    )
    return db[SCOPE_IMPACT_REPORTS].find_one(
        {"program_id": doc["program_id"], "new_version": new_version, "old_version": old_version})


def run_queued_impacts(db, snapshot_manager, *, differ, now=None, limit: int = 20) -> int:
    """Process queued impact reports (called from the collector loop)."""
    from core.diff import utcnow as _utcnow

    now = now or _utcnow()
    processed = 0
    for job in db[SCOPE_IMPACT_REPORTS].find({"status": "QUEUED"}).limit(limit):
        db[SCOPE_IMPACT_REPORTS].update_one({"_id": job["_id"]},
                                            {"$set": {"status": "RUNNING", "started_at": now}})
        try:
            program = {"_id": job["program_id"], "source": job.get("source"),
                       "slug": job.get("slug"), "program_name": job.get("program_name")}
            old_snap = (snapshot_manager.get_version(job["program_id"], job["old_version"])
                        if job.get("old_version") else None)
            new_snap = snapshot_manager.get_version(job["program_id"], job["new_version"])
            if new_snap is None:
                raise ValueError(f"snapshot v{job['new_version']} not found")
            diff = differ(old_snap, new_snap)
            report = compute_impact(db, program, diff, old_snap, new_snap, now=now)
            db[SCOPE_IMPACT_REPORTS].update_one({"_id": job["_id"]}, {"$set": report})
        except Exception as exc:  # noqa: BLE001 — job must record its failure
            log.warning("impact job failed for %s: %s", job.get("program_id"), exc)
            db[SCOPE_IMPACT_REPORTS].update_one(
                {"_id": job["_id"]},
                {"$set": {"status": "FAILED", "error": str(exc), "failed_at": now}})
        processed += 1
    return processed
