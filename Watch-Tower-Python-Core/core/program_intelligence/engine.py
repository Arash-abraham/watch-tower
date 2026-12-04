"""Program Intelligence engine — orchestration entry point.

Pure database work plus stored-observation analysis: no target traffic,
no exploitation, no workflow launches. Reuses Modules 01-05 by composition.
"""

from __future__ import annotations

import logging

from core.diff import utcnow
from core.program_intelligence import store
from core.program_intelligence.activity_analyzer import analyze_activity
from core.program_intelligence.asset_analyzer import analyze_assets
from core.program_intelligence.coverage_analyzer import analyze_coverage
from core.program_intelligence.opportunity_engine import (
    generate_recommendations, score_bundle,
)
from core.program_intelligence.priority_scorer import compute_program_score
from core.program_intelligence.profile_manager import sync_program_profile, sync_all as sync_all_profiles
from core.program_intelligence.scope_analyzer import analyze_scope
from core.program_intelligence.technology_analyzer import analyze_technologies

log = logging.getLogger(__name__)


def sync_program(db, program_id, *, now=None, include_recommendations: bool = True) -> dict:
    now = now or utcnow()
    store.ensure_program_intelligence_indexes(db)
    program = db["programs"].find_one({"_id": program_id})
    if program is None:
        raise ValueError(f"program {program_id!r} not found")

    profile_result = sync_program_profile(db, program, now=now)
    scope = analyze_scope(db, program_id, now=now)
    assets = analyze_assets(db, program_id, now=now)
    technologies = analyze_technologies(db, program_id, now=now)
    coverage = analyze_coverage(db, program_id, now=now)
    activity = analyze_activity(db, program_id, now=now)
    opportunities = generate_recommendations(db, program, now=now) if include_recommendations \
        else {"created": 0, "refreshed": 0, "ineligible": 0, "expired": 0, "skipped": True}

    # Persist the analysis as a bounded snapshot on the profile document so
    # the API layer can serve scope/coverage/asset facts computed from real
    # stored observations without re-running the engine.
    analysis = {
        "scope_analysis": scope,
        "asset_analysis": assets,
        "technology_analysis": technologies,
        "coverage": {k: coverage.get(k) for k in (
            "total_in_scope_entries", "covered_entries", "coverage_pct",
            "gap_count", "stale_count", "recon_runs_in_window", "scan_state")},
        "activity": activity,
        "computed_at": now,
    }
    try:
        db["program_intelligence_profiles"].update_one(
            {"program_id": program_id},
            {"$set": {"analysis": analysis, "analysis_computed_at": now}})
    except Exception as exc:  # noqa: BLE001 - profile persist is best-effort
        log.warning("analysis snapshot persist failed for %s: %s", program_id, exc)

    return {
        "program_id": program_id,
        "profile": {k: profile_result[k] for k in ("created", "updated")},
        "profile_changes": profile_result.get("changes", []),
        "scope_analysis": scope,
        "asset_analysis": assets,
        "technology_analysis": technologies,
        "coverage": coverage,
        "activity": activity,
        "opportunities": opportunities,
        "generated_at": now,
    }


def sync_all(db, *, now=None, limit: int | None = None,
             include_recommendations: bool = True) -> dict:
    now = now or utcnow()
    store.ensure_program_intelligence_indexes(db)
    cursor = db["programs"].find({})
    if limit:
        cursor = cursor.limit(limit)
    results = {"synced": 0, "failed": 0, "errors": []}
    for program in list(cursor):
        try:
            sync_program(db, program["_id"], now=now,
                         include_recommendations=include_recommendations)
            results["synced"] += 1
        except Exception as exc:  # noqa: BLE001 - one bad program must not abort the pass
            results["failed"] += 1
            results["errors"].append(f"{program.get('_id')}: {exc}")
            log.warning("program intelligence sync failed for %s: %s", program.get("_id"), exc)
    return results


def dashboard_summary(db, *, now=None) -> dict:
    from core.program_intelligence.models import (
        ADVISORIES, PROGRAM_EVENTS, PROGRAM_SCORES, PROFILES, RECOMMENDATIONS,
        RESEARCH_PLANS,
    )

    now = now or utcnow()
    store.ensure_program_intelligence_indexes(db)

    def count(collection, query=None):
        try:
            return db[collection].count_documents(query or {})
        except Exception as exc:  # noqa: BLE001
            log.warning("count failed on %s: %s", collection, exc)
            return 0

    open_recs = count(RECOMMENDATIONS, {"status": "OPEN"})
    accepted_recs = count(RECOMMENDATIONS, {"status": "ACCEPTED"})
    by_category: dict[str, int] = {}
    try:
        for doc in db[RECOMMENDATIONS].aggregate([
            {"$match": {"status": "OPEN"}},
            {"$group": {"_id": "$category", "n": {"$sum": 1}}},
        ]):
            by_category[str(doc.get("_id"))] = int(doc.get("n", 0))
    except Exception as exc:  # noqa: BLE001 - mongomock may not support aggregate
        log.warning("recommendation aggregation failed: %s", exc)
        try:
            for doc in db[RECOMMENDATIONS].find({"status": "OPEN"}, {"category": 1}):
                by_category[doc.get("category") or "UNKNOWN"] = \
                    by_category.get(doc.get("category") or "UNKNOWN", 0) + 1
        except Exception:
            pass

    top_programs = []
    try:
        for doc in db[PROGRAM_SCORES].find({}).sort("computed_at", -1).limit(100):
            pid = doc.get("program_id")
            if pid is None or any(p["program_id"] == pid for p in top_programs):
                continue
            program = db["programs"].find_one({"_id": pid}, {"program_name": 1, "source": 1, "slug": 1})
            top_programs.append({
                "program_id": pid,
                "program_name": (program or {}).get("program_name") or doc.get("program_id"),
                "source": (program or {}).get("source"),
                "total": doc.get("total"),
                "category": doc.get("category"),
                "confidence": doc.get("confidence"),
            })
            if len(top_programs) >= 5:
                break
    except Exception as exc:  # noqa: BLE001
        log.warning("top programs aggregation failed: %s", exc)
    top_programs.sort(key=lambda p: p.get("total") or 0, reverse=True)

    return {
        "programs_tracked": count("programs"),
        "profiles": count(PROFILES),
        "recommendation_summary": {
            "open": open_recs,
            "accepted": accepted_recs,
            "by_category": by_category,
        },
        "active_plans": count(RESEARCH_PLANS, {"status": {"$in": ["DRAFT", "READY", "IN_PROGRESS", "PAUSED"]}}),
        "completed_plans": count(RESEARCH_PLANS, {"status": "COMPLETED"}),
        "advisories_tracked": count(ADVISORIES),
        "kev_advisories": count(ADVISORIES, {"kev_listed": True}),
        "recent_intelligence_events": count(PROGRAM_EVENTS),
        "top_priority_programs": top_programs,
        "generated_at": now,
    }


def process_sync_requests(db, *, limit: int = 100) -> dict:
    """Claim queued API requests and record their actual outcome, without target traffic."""
    from bson import ObjectId
    from pymongo import ReturnDocument

    jobs = db["scope_collection_jobs"]
    result = {"completed": 0, "failed": 0}
    for _ in range(limit):
        now = utcnow()
        job = jobs.find_one_and_update(
            {"scope": "program_intelligence_sync_request", "status": "QUEUED"},
            {"$set": {"status": "RUNNING", "started_at": now}},
            return_document=ReturnDocument.AFTER,
        )
        if job is None:
            break
        try:
            pid = job.get("program_id")
            program = db["programs"].find_one({"_id": pid})
            if program is None and isinstance(pid, str) and ObjectId.is_valid(pid):
                program = db["programs"].find_one({"_id": ObjectId(pid)})
            if program is None:
                raise ValueError("program not found")
            sync_program(db, program["_id"])
            status, message = "SUCCESS", None
            result["completed"] += 1
        except Exception as exc:  # noqa: BLE001 - isolate each requested sync
            status, message = "FAILED", str(exc)[:500]
            result["failed"] += 1
            log.warning("requested program intelligence sync failed: %s", exc)
        jobs.update_one({"_id": job["_id"]}, {"$set": {
            "status": status, "finished_at": utcnow(), "error": message,
        }})
    return result
