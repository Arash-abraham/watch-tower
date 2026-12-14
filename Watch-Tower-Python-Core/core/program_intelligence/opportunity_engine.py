"""Research Opportunity engine — generates, scores and dedups recommendations.

Recommendations are only generated from stored observations; each carries
evidence, confidence and an authorization verdict enforced by Module 02's
scope authority at scoring time.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from core.asset_intelligence.store import ASSETS
from core.diff import utcnow
from core.program_intelligence.timeutils import age_days
from core.program_intelligence.asset_analyzer import analyze_assets
from core.program_intelligence.coverage_analyzer import analyze_coverage
from core.program_intelligence.models import (
    PROGRAM_EVENTS, RECOMMENDATIONS, REC_STATUS_EXPIRED, REC_STATUS_OPEN,
)
from core.program_intelligence.priority_scorer import compute_program_score
from core.program_intelligence.recommendations import generators
from core.program_intelligence.recommendations.deduplication import upsert_recommendation
from core.program_intelligence.scope_analyzer import analyze_scope
from core.program_intelligence.technology_analyzer import analyze_technologies
from core.scope_intelligence.store import SCOPE_CHANGE_EVENTS
from core.technology_intelligence.store import TECHNOLOGY_OBSERVATIONS

log = logging.getLogger(__name__)

REC_LIMIT_DEFAULT = 200
EVENT_LIMIT = 200


def _safe_list(cursor_factory, default=None):
    try:
        return list(cursor_factory())
    except Exception as exc:  # noqa: BLE001
        log.warning("collection read failed: %s", exc)
        return default if default is not None else []


def build_context(db, program: dict, *, now=None, window_days: int = 30) -> dict:
    now = now or utcnow()
    cutoff = now - timedelta(days=window_days)
    program_id = program["_id"]

    scope_events = _safe_list(lambda: db[SCOPE_CHANGE_EVENTS].find(
        {"program_id": program_id, "detected_at": {"$gte": cutoff},
         "notification_suppressed": {"$ne": "initial_snapshot"}}).sort(
        "detected_at", -1).limit(EVENT_LIMIT))

    assets_new = _safe_list(lambda: db[ASSETS].find(
        {"program_ids": program_id, "first_seen": {"$gte": cutoff}}).limit(EVENT_LIMIT))

    all_assets = _safe_list(lambda: db[ASSETS].find(
        {"program_ids": program_id}, {"_id": 1, "scope_status": 1, "canonical_value": 1,
                                      "asset_type": 1, "status": 1}).limit(5000))
    asset_scope = {str(a["_id"]): a.get("scope_status") for a in all_assets}

    api_assets = [a for a in all_assets
                  if generators._API_RE.search(str(a.get("canonical_value") or ""))][:50]
    api_technologies, technology_changes, auth_signals = [], [], []
    if all_assets:
        asset_ids = [a["_id"] for a in all_assets]
        api_technologies = _safe_list(lambda: db[TECHNOLOGY_OBSERVATIONS].find(
            {"asset_id": {"$in": asset_ids}, "technology": {"$in": list(generators._API_TECH)}}).limit(50))
        technology_changes = _safe_list(lambda: db[TECHNOLOGY_OBSERVATIONS].find(
            {"asset_id": {"$in": asset_ids}, "$or": [
                {"created_at": {"$gte": cutoff}},
                {"updated_at": {"$gte": cutoff}},
            ]}).limit(50))
        for asset in all_assets:
            value = str(asset.get("canonical_value") or "")
            if generators._AUTH_RE.search(value):
                auth_signals.append({"kind": "asset", "id": asset.get("_id"),
                                     "value": value, "asset_id": asset.get("_id"),
                                     "scope_status": asset.get("scope_status"),
                                     "observed_at": asset.get("last_seen") or now})
        auth_tech = _safe_list(lambda: db[TECHNOLOGY_OBSERVATIONS].find(
            {"asset_id": {"$in": asset_ids}, "technology": {"$in": list(generators._AUTH_TECH)}}).limit(50))
        for obs in auth_tech:
            auth_signals.append({"kind": "technology", "id": obs.get("_id"),
                                 "technology": obs.get("technology"),
                                 "asset_id": obs.get("asset_id"),
                                 "obs_id": obs.get("_id"),
                                 "observed_at": obs.get("created_at") or now})

    policy_events = _safe_list(lambda: db[PROGRAM_EVENTS].find(
        {"program_id": program_id, "occurred_at": {"$gte": cutoff},
         "event_type": {"$in": ["PROGRAM_POLICY_CHANGED", "PROGRAM_REWARD_CHANGED",
                                "PROGRAM_STATUS_CHANGED"]}}).sort("occurred_at", -1).limit(EVENT_LIMIT))

    scope_analysis = _safe_call(lambda: analyze_scope(db, program_id, now=now), {})
    asset_analysis = _safe_call(lambda: analyze_assets(db, program_id, now=now, window_days=window_days),
                                {"available": False})
    technology_analysis = _safe_call(lambda: analyze_technologies(db, program_id, now=now,
                                                                  window_days=window_days),
                                     {"available": False})
    coverage = _safe_call(lambda: analyze_coverage(db, program_id, now=now), {})

    historical_changes = []
    for ev in scope_events:
        historical_changes.append({"id": ev.get("_id"), "type": ev.get("event_type"),
                                   "at": ev.get("detected_at"), "source": "module02-scope-intelligence",
                                   "authorization": "IN_SCOPE"})
    for ev in policy_events:
        historical_changes.append({"id": ev.get("_id"), "type": ev.get("event_type"),
                                   "at": ev.get("occurred_at"), "source": "module06-program-intelligence",
                                   "authorization": "PROGRAM_LEVEL"})
    recent_changes = [
        {"id": str(c["id"]), "type": c.get("type") or "UNKNOWN", "at": c.get("at")}
        for c in historical_changes
    ]

    return {
        "program": program,
        "now": now,
        "cutoff": cutoff,
        "window_days": window_days,
        "scope_events": scope_events,
        "assets_new": assets_new,
        "api_assets": api_assets,
        "api_technologies": api_technologies,
        "technology_changes": technology_changes,
        "auth_signals": auth_signals,
        "policy_events": policy_events,
        "scope_analysis": scope_analysis,
        "asset_analysis": asset_analysis,
        "technology_analysis": technology_analysis,
        "coverage": coverage,
        "historical_changes": historical_changes,
        "recent_changes": recent_changes,
        "asset_scope": asset_scope,
        "provenance": {"window_days": window_days, "generated_at": now},
    }


def _safe_call(factory, default):
    try:
        return factory()
    except Exception as exc:  # noqa: BLE001 - one bad analyzer must not abort the pass
        log.warning("analysis failed: %s", exc)
        return default


def score_bundle(ctx: dict) -> dict:
    program = ctx["program"]
    asset_analysis = ctx.get("asset_analysis") or {}
    technology_analysis = ctx.get("technology_analysis") or {}
    coverage = ctx.get("coverage") or {}
    fresh = program.get("last_synced_at")
    computed_age = age_days(ctx["now"], fresh)
    activity_age_days = computed_age if computed_age is not None else 90.0

    signals = {
        "new_assets": [str(a.get("_id")) for a in ctx.get("assets_new", [])],
        "new_scope_entries": [str((e.get("detail") or {}).get("rule", {}).get("value"))
                              for e in ctx.get("scope_events", [])
                              if e.get("impact") == "EXPANSION"
                              and (e.get("detail") or {}).get("rule", {}).get("value")],
        "authorized_asset_count": asset_analysis.get("total_assets") if asset_analysis.get("available") else None,
        "api_asset_count": len(ctx.get("api_assets", [])),
        "wildcard_count": (ctx.get("scope_analysis") or {}).get("wildcards"),
        "technology_intelligence": (
            {"potentially_relevant": technology_analysis.get("potentially_relevant_count", 0),
             "confirmed": technology_analysis.get("applicability_confirmed_count", 0)}
            if technology_analysis.get("available") else None),
        "recent_changes": ctx.get("recent_changes"),
        "consumed_signal_ids": [str(a.get("_id")) for a in ctx.get("assets_new", [])],
        "coverage_pct": coverage.get("coverage_pct"),
        "coverage_gap_entries": coverage.get("gap_count"),
        "reward": {
            "offers_bounties": (program.get("meta") or {}).get("offers_bounties"),
            "max_advertised_bounty": (program.get("meta") or {}).get("max_payout")
            or (program.get("meta") or {}).get("max_bounty"),
        } if program.get("meta") else None,
        "policy": {
            "offers_bounties": (program.get("meta") or {}).get("offers_bounties"),
            "safe_harbor": (program.get("meta") or {}).get("safe_harbor"),
            "managed": (program.get("meta") or {}).get("managed"),
            "allows_disclosure": (program.get("meta") or {}).get("allows_disclosure"),
        } if program.get("meta") else None,
        "freshness": {"age_days": activity_age_days,
                      "confidence": 0.8 if fresh else 0.3},
    }
    return {
        "program_id": program.get("_id"),
        "asset_id": None,
        "scope": {
            "authorization": "PROGRAM_LEVEL",
            "authorized": True,
            "reason": "program-level assessment — no asset testing authorization implied",
        },
        "signals": signals,
        "provenance": ctx.get("provenance"),
    }


def generate_recommendations(db, program: dict, *, now=None, window_days: int = 30) -> dict:
    now = now or utcnow()
    ctx = build_context(db, program, now=now, window_days=window_days)

    # Program-level score (also used as rec priority for program-scoped recs).
    program_bundle = score_bundle(ctx)
    program_score_doc = compute_program_score(db, program_bundle, now=now)

    # Asset-level scores for the most recently observed in-program assets.
    # Authorization is gated per asset — never inherited from the program.
    from core.asset_intelligence.store import ASSETS
    from core.program_intelligence.priority_scorer import compute_asset_score
    ASSET_SCORE_CAP = 25
    try:
        for asset in db[ASSETS].find({"program_ids": program.get("_id")}).sort(
                "last_seen", -1).limit(ASSET_SCORE_CAP):
            asset_bundle = score_bundle(ctx)
            asset_bundle["asset_id"] = asset.get("_id")
            scope_status = asset.get("scope_status") or "UNKNOWN"
            asset_bundle["scope"] = {
                "authorization": scope_status,
                "authorized": scope_status == "IN_SCOPE",
                "reason": (f"asset scope authorization is {scope_status}"
                           if scope_status != "IN_SCOPE" else
                           "asset is within authorized scope (Module 02)"),
            }
            is_new = False
            if asset.get("first_seen"):
                from core.program_intelligence.timeutils import aware
                seen = aware(asset["first_seen"])
                is_new = bool(seen and seen >= aware(ctx["cutoff"]))
            asset_bundle["signals"] = {**asset_bundle["signals"],
                                       "new_assets": [str(asset["_id"])] if is_new else []}
            compute_asset_score(db, asset_bundle, now=now)
    except Exception as exc:  # noqa: BLE001 - asset scoring must not abort the pass
        log.warning("asset priority scoring failed: %s", exc)

    created = refreshed = ineligible = 0
    asset_score_cache: dict[str, dict] = {}
    for generator in generators.GENERATORS:
        try:
            recs = generator(db, ctx)
        except Exception as exc:  # noqa: BLE001
            log.warning("generator %s failed: %s", generator.__name__, exc)
            continue
        for rec in recs:
            authorization = rec.get("authorization") or "UNKNOWN"
            authorized = authorization in {"IN_SCOPE", "PROGRAM_LEVEL"}
            rec["priority_score"] = program_score_doc["total"] if authorized else 0.0
            rec["gate"] = {"status": "ELIGIBLE" if authorized else "INELIGIBLE",
                           "authorization": authorization}
            if not authorized:
                ineligible += 1
            _, was_created = upsert_recommendation(db, rec, now=now)
            created += 1 if was_created else 0
            refreshed += 0 if was_created else 1

    expired = expire_stale(db, now=now)
    return {"program_id": program["_id"], "created": created, "refreshed": refreshed,
            "ineligible": ineligible, "expired": expired,
            "program_score": {"total": program_score_doc["total"],
                              "category": program_score_doc["category"],
                              "confidence": program_score_doc["confidence"]}}


def expire_stale(db, *, now=None) -> int:
    now = now or utcnow()
    result = db[RECOMMENDATIONS].update_many(
        {"status": {"$in": [REC_STATUS_OPEN, "ACCEPTED"]},
         "expires_at": {"$lt": now}},
        {"$set": {"status": REC_STATUS_EXPIRED, "updated_at": now}})
    return int(getattr(result, "modified_count", 0) or 0)


def list_recommendations(db, *, program_id=None, category=None, status=None,
                         limit: int = 50, offset: int = 0) -> dict:
    query: dict = {}
    if program_id:
        query["program_id"] = program_id
    if category:
        query["category"] = category
    if status:
        query["status"] = status
    limit = max(1, min(int(limit or 50), REC_LIMIT_DEFAULT))
    offset = max(0, int(offset or 0))
    total = db[RECOMMENDATIONS].count_documents(query)
    docs = list(db[RECOMMENDATIONS].find(query).sort(
        [("priority_score", -1), ("created_at", -1)]).skip(offset).limit(limit))
    return {"items": docs, "total": total, "limit": limit, "offset": offset}
