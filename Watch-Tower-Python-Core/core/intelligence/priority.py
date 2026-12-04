"""Explainable, versioned, reproducible priority scoring (section 12).

``score_incident(events, impact, weights)`` returns the full factor
breakdown. Every contribution is ``weight * fraction`` where the
fraction (0..1) is derived only from stored facts, so re-running the
same model version over the same events reproduces the same score.

Principles enforced here:

* Duplicate occurrences never inflate the score (unique events only —
  dedup already merged recurrences into ``occurrences``).
* Missing evidence contributes 0, never a boost.
* UNKNOWN scope is treated with caution (reduced, never promoted).
* The score ranks investigation priority; it is not exploitability.
"""

from __future__ import annotations

from datetime import datetime

from core.intelligence.models import (
    CATEGORY_ASSET_DISCOVERY, CATEGORY_CERTIFICATE_CHANGE, CATEGORY_DNS_CHANGE,
    CATEGORY_INFRASTRUCTURE_CHANGE, CATEGORY_RELATIONSHIP_CHANGE,
    CATEGORY_SCOPE_CHANGE, CATEGORY_TECHNOLOGY_CHANGE,
    CATEGORY_TECHNOLOGY_EXPOSURE, SCORING_MODEL_VERSION, score_to_priority,
    utcnow,
)

DEFAULT_WEIGHTS = {
    "scope_expansion": 20,
    "new_asset_significance": 15,
    "technology_change": 15,
    "advisory_relevance": 15,
    "infrastructure_change": 10,
    "affected_assets": 10,
    "observation_confidence": 10,
    "program_context": 5,
}

_INFRA = {CATEGORY_DNS_CHANGE, CATEGORY_INFRASTRUCTURE_CHANGE,
          CATEGORY_CERTIFICATE_CHANGE, CATEGORY_RELATIONSHIP_CHANGE}

# Scope-status multipliers for new-asset significance. UNKNOWN is
# deliberately cautious; OUT_OF_SCOPE is nearly irrelevant for testing
# priority (and never a recommendation to test actively).
_SCOPE_FRACTION = {"IN_SCOPE": 1.0, "UNKNOWN": 0.4, "CONFLICT": 0.4,
                   "OUT_OF_SCOPE": 0.1, None: 0.4}


def load_weights(config_weights: dict | None = None) -> dict:
    weights = dict(DEFAULT_WEIGHTS)
    for key, value in (config_weights or {}).items():
        if key in weights:
            try:
                weights[key] = max(0, int(value))
            except (TypeError, ValueError):
                continue
    return weights


def _fraction_scope_expansion(events: list[dict]) -> tuple[float, str]:
    expansions = [e for e in events
                  if e.get("event_category") == CATEGORY_SCOPE_CHANGE
                  and ((e.get("evidence") or {}).get("impact") == "EXPANSION")]
    if not expansions:
        return 0.0, "no scope expansion events"
    return min(1.0, len(expansions) / 2.0), f"{len(expansions)} scope expansion event(s)"


def _fraction_new_asset(events: list[dict]) -> tuple[float, str]:
    discoveries = [e for e in events
                   if e.get("event_category") == CATEGORY_ASSET_DISCOVERY
                   and e.get("event_type") in ("ASSET_DISCOVERED", "ASSET_REDISCOVERED")]
    if not discoveries:
        return 0.0, "no new assets"
    best = max(_SCOPE_FRACTION.get(e.get("scope_status_at_event"), 0.4)
               for e in discoveries)
    return best, (f"{len(discoveries)} discovery event(s); best scope status factor "
                  f"{best} (UNKNOWN scope stays cautious)")


def _fraction_technology(events: list[dict]) -> tuple[float, str]:
    changes = [e for e in events
               if e.get("event_category") == CATEGORY_TECHNOLOGY_CHANGE]
    if not changes:
        return 0.0, "no technology changes"
    significant = [e for e in changes if e.get("event_type") in (
        "TECHNOLOGY_VERSION_CHANGED", "TECHNOLOGY_FIRST_SEEN",
        "TECHNOLOGY_CATEGORY_CHANGED", "TECHNOLOGY_CHANGED")]
    frac = 1.0 if significant else 0.5
    return frac, (f"{len(changes)} technology event(s), "
                  f"{len(significant)} structurally significant")


def _fraction_advisory(events: list[dict]) -> tuple[float, str]:
    exposures = [e for e in events
                 if e.get("event_category") == CATEGORY_TECHNOLOGY_EXPOSURE]
    if not exposures:
        return 0.0, "no advisory/exposure signals"
    return 1.0, (f"{len(exposures)} exposure review signal(s) — leads, "
                 "not confirmed vulnerabilities")


def _fraction_infrastructure(events: list[dict]) -> tuple[float, str]:
    changes = [e for e in events if e.get("event_category") in _INFRA]
    if not changes:
        return 0.0, "no infrastructure changes"
    return min(1.0, len(changes) / 3.0), f"{len(changes)} infrastructure change event(s)"


def _fraction_breadth(events: list[dict]) -> tuple[float, str]:
    assets = {e["asset_id"] for e in events if e.get("asset_id") is not None}
    if not assets:
        return 0.0, "no distinct assets affected"
    return min(1.0, len(assets) / 10.0), f"{len(assets)} unique asset(s) affected"


def _fraction_confidence(events: list[dict]) -> tuple[float, str]:
    values = [float(e.get("confidence", 0)) for e in events
              if isinstance(e.get("confidence"), (int, float))]
    if not values:
        return 0.0, "no confidence data (missing evidence never boosts)"
    mean = sum(values) / len(values)
    return mean, f"mean observation confidence {mean:.2f} over {len(values)} unique event(s)"


def _fraction_program(events: list[dict]) -> tuple[float, str]:
    if any(e.get("program_id") is not None for e in events):
        return 1.0, "events are attributed to a known program"
    return 0.0, "no program attribution"


_FACTORS = (
    ("scope_expansion", _fraction_scope_expansion),
    ("new_asset_significance", _fraction_new_asset),
    ("technology_change", _fraction_technology),
    ("advisory_relevance", _fraction_advisory),
    ("infrastructure_change", _fraction_infrastructure),
    ("affected_assets", _fraction_breadth),
    ("observation_confidence", _fraction_confidence),
    ("program_context", _fraction_program),
)


def score_incident(events: list[dict], *, weights: dict | None = None,
                   now: datetime | None = None) -> dict:
    """Score one incident from its unique correlated events."""
    weights = load_weights(weights if weights is not None else None) \
        if weights is None or set(weights) != set(DEFAULT_WEIGHTS) else weights
    factors = []
    total = 0.0
    for name, fn in _FACTORS:
        fraction, detail = fn(events)
        weight = weights.get(name, 0)
        points = round(weight * fraction, 2)
        total += points
        factors.append({
            "factor": name,
            "weight": weight,
            "raw_fraction": round(fraction, 4),
            "points": points,
            "detail": detail,
        })
    score = round(min(100.0, max(0.0, total)), 2)
    return {
        "score": score,
        "priority": score_to_priority(score),
        "factors": factors,
        "model_version": SCORING_MODEL_VERSION,
        "weights": dict(weights),
        "calculated_at": now or utcnow(),
        "disclaimer": "Priority ranks investigation effort. It is not "
                      "exploitability and never grants authorization.",
    }
