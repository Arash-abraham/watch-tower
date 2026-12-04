"""Configurable, audited scoring weights.

Defaults sum to exactly 100. Configurable weights are stored in the
``priority_settings`` collection (settings_id="default"). They are
relative weights: totals are always reported on a 0-100 scale by
normalizing against the configured weight sum.
"""

from __future__ import annotations

from core.program_intelligence.models import PRIORITY_SETTINGS

SETTINGS_ID = "default"

DEFAULT_WEIGHTS = {
    "new_asset_scope": 15.0,
    "attack_surface": 15.0,
    "technology_intelligence": 15.0,
    "historical_change": 15.0,
    "coverage_gap": 15.0,
    "reward_attractiveness": 10.0,
    "policy_compatibility": 5.0,
    "freshness_confidence": 10.0,
}

# A setting whose removal drops the total below this many points is refused —
# prevents a misconfigured admin from zeroing out the model silently.
MIN_TOTAL_WEIGHT = 20.0


def validate_weights(weights: dict) -> dict[str, float]:
    unknown = set(weights) - set(DEFAULT_WEIGHTS)
    if unknown:
        raise ValueError(f"unknown factor(s): {', '.join(sorted(unknown))}")
    cleaned: dict[str, float] = {}
    for key in DEFAULT_WEIGHTS:
        value = weights.get(key, DEFAULT_WEIGHTS[key])
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"weight for {key} is not a number") from None
        if not (0.0 <= value <= 100.0):
            raise ValueError(f"weight for {key} must be between 0 and 100")
        cleaned[key] = value
    if sum(cleaned.values()) < MIN_TOTAL_WEIGHT:
        raise ValueError(f"total weight must be at least {MIN_TOTAL_WEIGHT}")
    return cleaned


def load_weights(db) -> dict[str, float]:
    try:
        doc = db[PRIORITY_SETTINGS].find_one({"settings_id": SETTINGS_ID})
    except Exception:  # noqa: BLE001 - fall back to defaults on any store failure
        return dict(DEFAULT_WEIGHTS)
    if not doc:
        return dict(DEFAULT_WEIGHTS)
    try:
        return validate_weights({**DEFAULT_WEIGHTS, **(doc.get("weights") or {})})
    except ValueError:
        return dict(DEFAULT_WEIGHTS)


def save_weights(db, weights: dict, *, actor: str, now) -> dict:
    previous = db[PRIORITY_SETTINGS].find_one({"settings_id": SETTINGS_ID})
    # Accumulate onto the currently persisted configuration (or defaults),
    # so an admin can tune one factor without reverting the others.
    base = DEFAULT_WEIGHTS
    if previous and isinstance(previous.get("weights"), dict):
        try:
            base = validate_weights({**DEFAULT_WEIGHTS, **previous["weights"]})
        except ValueError:
            base = DEFAULT_WEIGHTS
    cleaned = validate_weights({**base, **weights})
    doc = {
        "settings_id": SETTINGS_ID,
        "weights": cleaned,
        "previous_weights": (previous or {}).get("weights"),
        "updated_at": now,
        "updated_by": actor or "unknown",
    }
    db[PRIORITY_SETTINGS].update_one({"settings_id": SETTINGS_ID}, {"$set": doc}, upsert=True)
    return doc
