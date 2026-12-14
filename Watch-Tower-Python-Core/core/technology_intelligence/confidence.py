"""Explainable confidence scoring.

Confidence expresses *detection confidence* only — it is neither
certainty nor risk. Every score ships with a breakdown explaining
which signals contributed what, and conflicting signals are preserved
and marked, never silently resolved.
"""

from __future__ import annotations

from core.technology_intelligence.models import (
    MATCH_DNS_PATTERN, MATCH_HEADER, MATCH_HEADER_VALUE, MATCH_HTML_CONTENT,
    MATCH_HTML_META, MATCH_RESPONSE_METADATA, MATCH_SCRIPT_PATH,
    MATCH_TLS_ATTRIBUTE, MATCH_URL_PATTERN,
)

# Configurable weighting factors (overridable per call).
DEFAULT_WEIGHTS = {
    # Specificity multiplier per match type: a generator meta tag is
    # far more specific than a generic URL pattern.
    "specificity": {
        MATCH_HTML_META: 1.0,
        MATCH_HEADER: 0.95,
        MATCH_HEADER_VALUE: 0.95,
        MATCH_SCRIPT_PATH: 0.9,
        "CSS_PATH": 0.9,
        MATCH_HTML_CONTENT: 0.85,
        MATCH_RESPONSE_METADATA: 0.85,
        MATCH_TLS_ATTRIBUTE: 0.75,
        MATCH_DNS_PATTERN: 0.75,
        MATCH_URL_PATTERN: 0.7,
    },
    # Reliability per provider (1.0 = fully trusted pipeline).
    "provider_reliability": {},
    "default_provider_reliability": 0.95,
    # Diminishing-returns combination cap.
    "max_confidence": 0.99,
    # Penalty applied while a category conflict is unresolved.
    "conflict_penalty": 0.15,
}


def _signal_strength(match: dict, weights: dict) -> float:
    specificity = weights["specificity"].get(match.get("match_type"), 0.8)
    provider = match.get("provider") or ""
    reliability = weights["provider_reliability"].get(
        provider, weights["default_provider_reliability"])
    return max(0.0, min(1.0, float(match.get("confidence_weight", 0.5)) * specificity * reliability))


def score(matches: list[dict], *, weights: dict | None = None) -> dict:
    """Combine signature matches for ONE technology into a score.

    Independent signals raise confidence with diminishing returns:
    ``1 - prod(1 - strength_i)``, capped below 1.0 because detection
    is never certainty.

    Returns ``{confidence, breakdown, conflict}`` where ``breakdown``
    lists each contributing signal and ``conflict`` describes
    disagreeing categories (preserved, marked, not resolved).
    """
    weights = {**DEFAULT_WEIGHTS, **(weights or {})}
    if not matches:
        return {"confidence": 0.0, "breakdown": [], "conflict": None}

    breakdown = []
    remaining = 1.0
    seen_rules: set[str] = set()
    for match in matches:
        rule_id = match.get("signature_id") or f"{match.get('match_type')}:{match.get('technology')}"
        duplicate = rule_id in seen_rules
        strength = _signal_strength(match, weights)
        entry = {
            "signature_id": match.get("signature_id"),
            "match_type": match.get("match_type"),
            "provider": match.get("provider"),
            "signature_weight": float(match.get("confidence_weight", 0.5)),
            "strength": round(strength, 4),
            "counted": not duplicate,
        }
        breakdown.append(entry)
        if not duplicate:
            remaining *= (1.0 - strength)
            seen_rules.add(rule_id)

    confidence = min(weights["max_confidence"], 1.0 - remaining)

    categories = {m.get("category") for m in matches if m.get("category")}
    conflict = None
    if len(categories) > 1:
        conflict = {
            "kind": "CATEGORY_DISAGREEMENT",
            "categories": sorted(categories),
            "detail": "signature sources disagree on category; all signals preserved for manual review",
        }
        confidence = max(0.0, confidence - weights["conflict_penalty"])

    return {"confidence": round(confidence, 4), "breakdown": breakdown, "conflict": conflict}


def dominant_category(matches: list[dict]) -> str | None:
    """Pick the display category by accumulated signature weight.

    Only affects display — a conflict record still marks the
    disagreement and keeps every signal.
    """
    totals: dict[str, float] = {}
    for match in matches:
        category = match.get("category")
        if category:
            totals[category] = totals.get(category, 0.0) + float(match.get("confidence_weight", 0))
    if not totals:
        return None
    return max(sorted(totals), key=lambda c: totals[c])
