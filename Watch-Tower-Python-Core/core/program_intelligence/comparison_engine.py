"""Program comparison — strictly stored facts, zero invented estimates.

Compares up to 5 programs across reward (advertised maximum only),
scope size/composition, assets, APIs, technology diversity, activity,
coverage and the computed research-priority score. It NEVER estimates
expected payout, finding probability, competition or time-to-report.
"""

from __future__ import annotations

import logging

from core.diff import utcnow
from core.program_intelligence.activity_analyzer import analyze_activity
from core.program_intelligence.asset_analyzer import analyze_assets
from core.program_intelligence.coverage_analyzer import analyze_coverage
from core.program_intelligence.models import COMPARISONS
from core.program_intelligence.priority_scorer import latest_program_score
from core.program_intelligence.scope_analyzer import analyze_scope
from core.program_intelligence.technology_analyzer import analyze_technologies
from core.program_intelligence import store

log = logging.getLogger(__name__)
MAX_PROGRAMS = 5
MIN_PROGRAMS = 2


def _safe(factory, default):
    try:
        return factory()
    except Exception as exc:  # noqa: BLE001
        log.warning("comparison input failed: %s", exc)
        return default


def compare_programs(db, program_ids: list, *, now=None, persist: bool = False,
                     actor: str = "user") -> dict:
    now = now or utcnow()
    ids = list(dict.fromkeys(program_ids or []))
    if len(ids) < MIN_PROGRAMS:
        raise ValueError("at least two distinct programs are required")
    if len(ids) > MAX_PROGRAMS:
        raise ValueError(f"at most {MAX_PROGRAMS} programs can be compared")

    programs = {p["_id"]: p for p in db["programs"].find({"_id": {"$in": ids}})}
    missing = [pid for pid in ids if pid not in programs]
    if missing:
        raise ValueError(f"program(s) not found: {', '.join(map(str, missing))}")

    rows = []
    for pid in ids:
        program = programs[pid]
        meta = program.get("meta") or {}
        scope = _safe(lambda: analyze_scope(db, pid, now=now), {})
        assets = _safe(lambda: analyze_assets(db, pid, now=now), {"available": False})
        tech = _safe(lambda: analyze_technologies(db, pid, now=now), {"available": False})
        activity = _safe(lambda: analyze_activity(db, pid, now=now), {})
        coverage = _safe(lambda: analyze_coverage(db, pid, now=now), {})
        score = _safe(lambda: latest_program_score(db, pid), None)
        rows.append({
            "program_id": pid,
            "program_name": program.get("program_name"),
            "source": program.get("source"),
            "program_url": program.get("program_url"),
            "status": meta.get("status") or ("active" if program.get("active") else "inactive"),
            "max_advertised_bounty": meta.get("max_payout") or meta.get("max_bounty"),
            "max_is_advertised_not_expected": True,   # advertised maximum only — never an estimate
            "offers_bounties": meta.get("offers_bounties"),
            "scope_entries": scope.get("total_scope_entries"),
            "wildcards": scope.get("wildcards"),
            "ip_ranges": scope.get("ip_ranges"),
            "urls_apis": scope.get("urls_apis"),
            "scope_composition": scope.get("rule_type_breakdown"),
            "linked_assets": scope.get("linked_assets"),
            "coverage_pct": scope.get("coverage_pct"),
            "underexplored_entries": coverage.get("gap_count"),
            "assets_total": assets.get("total_assets"),
            "assets_by_type": assets.get("by_type"),
            "api_assets": assets.get("api_assets_count"),
            "distinct_technologies": tech.get("distinct_technologies"),
            "activity_events_30d": activity.get("total_events_in_window"),
            "research_priority": (score or {}).get("total"),
            "research_priority_category": (score or {}).get("category"),
            "research_priority_confidence": (score or {}).get("confidence"),
        })

    comparison = {
        "created_at": now,
        "created_by": actor or "user",
        "program_ids": ids,
        "rows": rows,
        "disclaimer": ("Comparison uses stored observations only. 'max_advertised_bounty' is the "
                       "platform's advertised maximum, not an expected payout. No finding probability, "
                       "competition density or time-to-report is estimated or implied."),
    }
    if persist:
        store.ensure_program_intelligence_indexes(db)
        comparison["_id"] = db[COMPARISONS].insert_one(comparison).inserted_id
    return comparison


def list_comparisons(db, *, limit: int = 20, offset: int = 0) -> dict:
    limit = max(1, min(int(limit or 20), 100))
    offset = max(0, int(offset or 0))
    total = db[COMPARISONS].count_documents({})
    items = list(db[COMPARISONS].find({}).sort("created_at", -1).skip(offset).limit(limit))
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def get_comparison(db, comparison_id) -> dict | None:
    return db[COMPARISONS].find_one({"_id": comparison_id})
