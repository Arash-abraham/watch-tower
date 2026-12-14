"""Explainable priority scoring for scope change events.

Produces a 0-100 score plus a priority band. Every contributing
factor is stored alongside the score so analysts can see *why* an
event was ranked where it was. Weights are configurable via
environment variables (``SCOPE_WEIGHT_<FACTOR>``).

The score expresses *attention priority* — how quickly a human
should look at the change. It is explicitly NOT a probability that
a vulnerability exists.
"""

from __future__ import annotations

import os

from core.scope_intelligence.models import (
    IMPACT_EXPANSION,
    IMPACT_RESTRICTION,
    PRIORITY_CRITICAL,
    PRIORITY_HIGH,
    PRIORITY_INFO,
    PRIORITY_LOW,
    PRIORITY_MEDIUM,
    RULE_CIDR_RANGE,
    RULE_WILDCARD_DOMAIN,
)
from core.scope_intelligence.rules import cidr_size

DEFAULT_WEIGHTS = {
    # Impact direction
    "expansion": 30.0,          # scope grew — new attack surface
    "restriction": 22.0,        # scope shrank — testing may become unauthorized
    "neutral": 4.0,
    # Rule breadth
    "wildcard_rule": 20.0,      # wildcard rules affect many assets
    "large_cidr": 18.0,         # /20 or wider
    "medium_cidr": 10.0,        # /21 - /28
    # Specials
    "exclusion_added": 20.0,    # newly forbidden territory — urgent
    "conflict": 25.0,           # contradictory rules need review
    "restriction_text_changed": 12.0,
    "first_version": -15.0,     # initial snapshot is informational
    # Asset correlation (filled in when impact analysis ran)
    "per_affected_asset": 1.5,
    "affected_asset_cap": 25.0,
}


def load_weights(env=os.environ) -> dict[str, float]:
    weights = dict(DEFAULT_WEIGHTS)
    for key in weights:
        raw = env.get(f"SCOPE_WEIGHT_{key.upper()}")
        if raw is not None:
            try:
                weights[key] = float(raw)
            except ValueError:
                pass
    return weights


def _band(score: float) -> str:
    if score >= 80:
        return PRIORITY_CRITICAL
    if score >= 60:
        return PRIORITY_HIGH
    if score >= 40:
        return PRIORITY_MEDIUM
    if score >= 20:
        return PRIORITY_LOW
    return PRIORITY_INFO


def score_event(*, impact: str, rule: dict | None = None, is_exclusion_added: bool = False,
                is_conflict: bool = False, restriction_changed: bool = False,
                is_first_version: bool = False, affected_assets: int = 0,
                weights: dict[str, float] | None = None) -> dict:
    """Score one change event. Returns ``{score, priority, factors}``."""
    weights = weights or load_weights()
    factors: list[dict] = []

    def add(name: str, value: float, detail: str) -> None:
        if value:
            factors.append({"factor": name, "points": round(value, 2), "detail": detail})

    base = 10.0
    add("base", base, "baseline for any scope change event")

    if impact == IMPACT_EXPANSION:
        add("expansion", weights["expansion"], "scope expanded — new attack surface")
    elif impact == IMPACT_RESTRICTION:
        add("restriction", weights["restriction"], "scope restricted — authorization may be lost")
    else:
        add("neutral", weights["neutral"], "metadata-only change")

    if rule:
        if rule.get("rule_type") == RULE_WILDCARD_DOMAIN:
            add("wildcard_rule", weights["wildcard_rule"], f"wildcard rule {rule.get('value')}")
        elif rule.get("rule_type") == RULE_CIDR_RANGE:
            size = cidr_size(rule.get("normalized_value")) or 0
            if size >= 4096:
                add("large_cidr", weights["large_cidr"], f"CIDR covers {size} addresses")
            elif size > 16:
                add("medium_cidr", weights["medium_cidr"], f"CIDR covers {size} addresses")

    if is_exclusion_added:
        add("exclusion_added", weights["exclusion_added"], "new exclusion — testing it is now unauthorized")
    if is_conflict:
        add("conflict", weights["conflict"], "contradictory rules detected")
    if restriction_changed:
        add("restriction_text_changed", weights["restriction_text_changed"],
            "testing restrictions changed on an existing rule")
    if is_first_version:
        add("first_version", weights["first_version"], "initial snapshot of this program")

    if affected_assets:
        pts = min(affected_assets * weights["per_affected_asset"], weights["affected_asset_cap"])
        add("affected_assets", pts, f"{affected_assets} known assets affected")

    score = max(0.0, min(100.0, sum(f["points"] for f in factors)))
    return {"score": round(score, 1), "priority": _band(score), "factors": factors}
