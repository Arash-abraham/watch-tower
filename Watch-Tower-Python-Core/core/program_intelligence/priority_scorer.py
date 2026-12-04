"""Deterministic 0-100 research-priority scorer.

Research priority answers: *where should an authorized researcher look
first?* It is explicitly NOT a vulnerability probability.

Rules enforced here:

* Scope authorization is a hard gate — anything not provably in scope is
  ineligible regardless of signal strength.
* Missing data never yields a high score: missing factors earn 0 and
  halve their confidence contribution; if half or more of the weight is
  missing the category is INSUFFICIENT_INTELLIGENCE.
* Stale data lowers confidence (factor confidence is halved).
* Correlated signals are not double-counted: asset/scope additions
  already consumed by the NEW_ASSET_OR_SCOPE factor are excluded from
  the HISTORICAL_CHANGE factor via the ``consumed_signal_ids`` input.
* Every score returns a full per-factor breakdown.
"""

from __future__ import annotations

import math
from typing import Any

from core.program_intelligence.models import (
    ASSET_SCORES, PROGRAM_SCORES, PRIORITY_INSUFFICIENT, PRIORITY_HIGH,
    PRIORITY_LOW, PRIORITY_CRITICAL, PRIORITY_MEDIUM,
)
from core.program_intelligence.scoring.models import FactorResult, ScoreResult
from core.program_intelligence.scoring.weights import DEFAULT_WEIGHTS, load_weights

FRESHNESS_HALF_LIFE_DAYS = 45.0
CRITICAL_THRESHOLD = 80.0
HIGH_THRESHOLD = 60.0
MEDIUM_THRESHOLD = 40.0
LOW_THRESHOLD = 10.0
MISSING_CATEGORY_CEILING = 0.5  # >= this fraction of weight missing -> INSUFFICIENT_INTELLIGENCE


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _num(value) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Individual factors — each returns a FactorResult. All inputs come from the
# intelligence bundle dict built by the engine from real stored observations.
# ---------------------------------------------------------------------------

def factor_new_asset_scope(signals: dict, weight: float) -> FactorResult:
    new_assets = signals.get("new_assets")          # list of asset identifiers|None
    new_entries = signals.get("new_scope_entries")  # list of scope strings|None
    if new_assets is None and new_entries is None:
        return FactorResult("new_asset_scope", weight, 0.0, 0.0, 0.0, missing=True,
                            detail="no recent-change data available")
    n_assets = len(new_assets or [])
    n_entries = len(new_entries or [])
    raw = _clamp(0.25 * n_assets + 0.5 * n_entries)
    points = raw * weight
    factors = []
    if n_entries:
        factors.append(f"{n_entries} new scope entr{'y' if n_entries == 1 else 'ies'} in window")
    if n_assets:
        factors.append(f"{n_assets} new asset observation{'s' if n_assets != 1 else ''}")
    return FactorResult("new_asset_scope", weight, raw, points, 0.9,
                        detail=(", ".join(factors) if factors else "no new assets or scope entries in window"),
                        increased=factors if factors else [],
                        decreased=[] if factors else ["no recent scope/asset additions"])


def factor_attack_surface(signals: dict, weight: float) -> FactorResult:
    asset_count = _num(signals.get("authorized_asset_count"))
    wildcard_count = _num(signals.get("wildcard_count")) or 0.0
    api_count = _num(signals.get("api_asset_count")) or 0.0
    if asset_count is None:
        return FactorResult("attack_surface", weight, 0.0, 0.0, 0.0, missing=True,
                            detail="no asset inventory available")
    units = asset_count + 3.0 * wildcard_count + 5.0 * api_count
    raw = _clamp(math.log10(1.0 + units) / math.log10(1.0 + 250.0))
    points = raw * weight
    detail = f"{int(asset_count)} authorized assets ({int(api_count)} API, {int(wildcard_count)} wildcard)"
    return FactorResult("attack_surface", weight, raw, points, 0.8, detail=detail,
                        increased=([detail] if raw >= 0.5 else []),
                        decreased=([] if raw >= 0.5 else ["limited authorized asset inventory"]))


def factor_technology(signals: dict, weight: float) -> FactorResult:
    tech = signals.get("technology_intelligence")  # {"potentially_relevant": n, "confirmed": n} | None
    if tech is None:
        return FactorResult("technology_intelligence", weight, 0.0, 0.0, 0.0, missing=True,
                            detail="technology intelligence unavailable")
    potentially = _num(tech.get("potentially_relevant")) or 0.0
    confirmed = _num(tech.get("confirmed")) or 0.0
    raw = _clamp(0.3 * potentially + 0.7 * confirmed)
    points = raw * weight
    detail = (f"{int(confirmed)} applicability-confirmed and {int(potentially)} potentially relevant "
              "advisory signal(s) on in-scope technology")
    increased = [detail] if (potentially or confirmed) else []
    return FactorResult("technology_intelligence", weight, raw, points, 0.7, detail=detail,
                        increased=increased,
                        decreased=([] if increased else ["no advisory-relevant technology signals"]))


def factor_historical_change(signals: dict, weight: float) -> FactorResult:
    changes = signals.get("recent_changes")  # list[dict] with 'id' and 'type' | None
    consumed = set(signals.get("consumed_signal_ids") or [])
    if changes is None:
        return FactorResult("historical_change", weight, 0.0, 0.0, 0.0, missing=True,
                            detail="no change history available")
    fresh = [c for c in changes if str(c.get("id")) not in consumed]
    policy_reward = sum(1 for c in fresh if str(c.get("type", "")).startswith(("POLICY", "REWARD", "SCOPE")))
    other = len(fresh) - policy_reward
    raw = _clamp(0.34 * policy_reward + 0.2 * other)
    points = raw * weight
    detail = f"{len(fresh)} correlated-change event(s) in window (policy/reward/scope: {policy_reward})"
    return FactorResult("historical_change", weight, raw, points, 0.85, detail=detail,
                        increased=([detail] if fresh else []),
                        decreased=([] if fresh else ["no recent program changes"]))


def factor_coverage_gap(signals: dict, weight: float) -> FactorResult:
    coverage = _num(signals.get("coverage_pct"))  # 0..1
    gaps = _num(signals.get("coverage_gap_entries"))
    if coverage is None:
        return FactorResult("coverage_gap", weight, 0.0, 0.0, 0.0, missing=True,
                            detail="coverage data unavailable")
    raw = _clamp((1.0 - coverage) * 0.8 + (0.2 if (gaps or 0) > 0 else 0.0))
    points = raw * weight
    detail = f"coverage {coverage:.0%}, {int(gaps or 0)} underexplored entr{'y' if gaps == 1 else 'ies'}"
    return FactorResult("coverage_gap", weight, raw, points, 0.75, detail=detail,
                        increased=([detail] if raw >= 0.4 else []),
                        decreased=([] if raw >= 0.4 else ["good coverage of authorized scope"]))


def factor_reward(signals: dict, weight: float) -> FactorResult:
    reward = signals.get("reward")  # {"offers_bounties": bool, "max_advertised_bounty": float|None} | None
    if reward is None:
        return FactorResult("reward_attractiveness", weight, 0.0, 0.0, 0.0, missing=True,
                            detail="reward data unavailable")
    offers = reward.get("offers_bounties")
    max_b = _num(reward.get("max_advertised_bounty"))
    if offers is False:
        raw, note = 0.0, "program does not offer bounties"
    elif max_b is None:
        raw, note = (0.1 if offers else 0.2), "bounty offered, advertised maximum unknown"
    elif max_b >= 10000:
        raw, note = 1.0, f"advertised maximum >= $10k (${max_b:,.0f})"
    elif max_b >= 5000:
        raw, note = 0.8, f"advertised maximum >= $5k (${max_b:,.0f})"
    elif max_b >= 1000:
        raw, note = 0.6, f"advertised maximum >= $1k (${max_b:,.0f})"
    elif max_b >= 100:
        raw, note = 0.3, f"advertised maximum >= $100 (${max_b:,.0f})"
    else:
        raw, note = 0.2, f"nominal advertised maximum (${max_b:,.0f})"
    points = raw * weight
    return FactorResult("reward_attractiveness", weight, raw, points, 0.8,
                        detail=note + " (advertised maximum, not expected payout)",
                        increased=([note] if raw >= 0.6 else []),
                        decreased=([] if raw >= 0.6 else ["limited or unknown advertised reward"]))


def factor_policy(signals: dict, weight: float) -> FactorResult:
    policy = signals.get("policy")  # {"offers_bounties": bool, "safe_harbor": bool, "managed": bool, "allows_disclosure": bool} | None
    if policy is None:
        return FactorResult("policy_compatibility", weight, 0.0, 0.0, 0.0, missing=True,
                            detail="policy data unavailable")
    raw = 0.0
    notes = []
    if policy.get("offers_bounties"):
        raw += 0.4; notes.append("bounty program")
    if policy.get("safe_harbor"):
        raw += 0.3; notes.append("safe harbor")
    if policy.get("managed"):
        raw += 0.2; notes.append("managed program")
    if policy.get("allows_disclosure"):
        raw += 0.1; notes.append("disclosure permitted")
    raw = _clamp(raw)
    detail = (", ".join(notes) if notes else "no favorable policy signals")
    return FactorResult("policy_compatibility", weight, raw, raw * weight, 0.8, detail=detail,
                        increased=([detail] if raw >= 0.5 else []),
                        decreased=([] if raw >= 0.5 else ["restrictive or unknown policy signals"]))


def factor_freshness(signals: dict, weight: float) -> FactorResult:
    fresh = signals.get("freshness")  # {"age_days": float|None, "confidence": float|None} | None
    if fresh is None:
        return FactorResult("freshness_confidence", weight, 0.0, 0.0, 0.0, missing=True,
                            detail="freshness data unavailable")
    age = _num(fresh.get("age_days"))
    conf = _num(fresh.get("confidence"))
    stale = age is not None and age > FRESHNESS_HALF_LIFE_DAYS
    if conf is None:
        conf = 0.5
    if age is None:
        age = 90.0
        stale = True
    raw = _clamp(1.0 - age / 90.0, 0.05, 1.0) * _clamp(conf)
    effective_confidence = _clamp(conf * (0.5 if stale else 1.0))
    detail = f"data age {age:.0f}d, confidence {conf:.0%}" + (" (stale)" if stale else "")
    return FactorResult("freshness_confidence", weight, raw, raw * weight, effective_confidence,
                        detail=detail, stale=stale,
                        increased=([detail] if not stale else []),
                        decreased=(["stale intelligence"] if stale else []))


_FACTOR_FUNCS = {
    "new_asset_scope": factor_new_asset_scope,
    "attack_surface": factor_attack_surface,
    "technology_intelligence": factor_technology,
    "historical_change": factor_historical_change,
    "coverage_gap": factor_coverage_gap,
    "reward_attractiveness": factor_reward,
    "policy_compatibility": factor_policy,
    "freshness_confidence": factor_freshness,
}


def compute_score(bundle: dict, weights: dict | None = None) -> ScoreResult:
    """Pure scoring — deterministic, no I/O."""
    weights = dict(weights or DEFAULT_WEIGHTS)
    weight_sum = sum(weights.values()) or 1.0
    scope = bundle.get("scope") or {}
    authorized = bool(scope.get("authorized"))
    signals = bundle.get("signals") or {}

    factors = [_FACTOR_FUNCS[key](signals, weights.get(key, DEFAULT_WEIGHTS[key]))
               for key in DEFAULT_WEIGHTS]

    raw_total = sum(f.points for f in factors)
    total = round(100.0 * raw_total / weight_sum, 1)
    missing_weight = sum(f.weight for f in factors if f.missing)
    missing_fraction = missing_weight / weight_sum
    missing_info = [f.factor for f in factors if f.missing]

    if not authorized:
        gate = {"status": "INELIGIBLE",
                "reason": scope.get("reason") or
                          f"asset scope authorization is {scope.get('authorization', 'UNKNOWN')} — "
                          "research priority cannot be assigned to unauthorized scope"}
        confidence = 0.0
        category = PRIORITY_INSUFFICIENT
        total = 0.0
    else:
        gate = {"status": "ELIGIBLE", "reason": scope.get("reason") or "asset is within authorized scope"}
        conf_base = (sum(f.points * f.confidence for f in factors) / raw_total) if raw_total > 0 else 0.0
        confidence = round(_clamp(conf_base * (0.5 + 0.5 * (1.0 - missing_fraction))), 3)
        if missing_fraction >= MISSING_CATEGORY_CEILING:
            category = PRIORITY_INSUFFICIENT
        elif total >= CRITICAL_THRESHOLD:
            category = PRIORITY_CRITICAL
        elif total >= HIGH_THRESHOLD:
            category = PRIORITY_HIGH
        elif total >= MEDIUM_THRESHOLD:
            category = PRIORITY_MEDIUM
        else:
            category = PRIORITY_LOW

    increased = [msg for f in factors for msg in f.increased]
    decreased = [msg for f in factors for msg in f.decreased]

    return ScoreResult(total=total, category=category, confidence=confidence, gate=gate,
                       factors=factors, missing_info=missing_info,
                       increased=increased, decreased=decreased, weights=weights)


# ---------------------------------------------------------------------------
# Database wrappers — persist breakdowns for later retrieval.
# ---------------------------------------------------------------------------

def _persist(db, collection: str, doc: dict) -> None:
    from core.program_intelligence import store
    store.ensure_program_intelligence_indexes(db)
    db[collection].insert_one(doc)


def _score_doc(bundle: dict, result: ScoreResult, *, target_key: str, target_id: Any, now) -> dict:
    return {
        target_key: target_id,
        "program_id": bundle.get("program_id"),
        "asset_id": bundle.get("asset_id"),
        "total": result.total,
        "category": result.category,
        "confidence": result.confidence,
        "gate": result.gate,
        "breakdown": [f.to_dict() for f in result.factors],
        "missing_info": result.missing_info,
        "increased": result.increased,
        "decreased": result.decreased,
        "weights": result.weights,
        "computed_at": now,
        "bundle_provenance": bundle.get("provenance"),
    }


def compute_program_score(db, bundle: dict, *, now=None, weights: dict | None = None) -> dict:
    from core.diff import utcnow
    now = now or utcnow()
    weights = weights or (load_weights(db) if db is not None else DEFAULT_WEIGHTS)
    result = compute_score(bundle, weights)
    doc = _score_doc(bundle, result, target_key="program_id", target_id=bundle.get("program_id"), now=now)
    if db is not None:
        _persist(db, PROGRAM_SCORES, doc)
    return doc


def compute_asset_score(db, bundle: dict, *, now=None, weights: dict | None = None) -> dict:
    from core.diff import utcnow
    now = now or utcnow()
    weights = weights or (load_weights(db) if db is not None else DEFAULT_WEIGHTS)
    result = compute_score(bundle, weights)
    doc = _score_doc(bundle, result, target_key="asset_id", target_id=bundle.get("asset_id"), now=now)
    if db is not None:
        _persist(db, ASSET_SCORES, doc)
    return doc


def latest_program_score(db, program_id) -> dict | None:
    return db[PROGRAM_SCORES].find_one({"program_id": program_id}, sort=[("computed_at", -1)])


def latest_asset_score(db, asset_id) -> dict | None:
    return db[ASSET_SCORES].find_one({"asset_id": asset_id}, sort=[("computed_at", -1)])
