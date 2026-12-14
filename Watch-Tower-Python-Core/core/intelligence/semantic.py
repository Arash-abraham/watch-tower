"""Semantic noise classification for canonical events.

Noise here means: *keep the event, but do not let it drive incidents,
scores or notifications on its own*. Suppression is a flag, never a
deletion — it is reversible (clear the flag) and auditable (the reason
is stored on the event).

Rules encoded below mirror the conservative semantics of the source
modules:

* A failed provider/collection is an observability signal, not an
  asset or scope change.
* A technology confidence drift below the change threshold is not a
  technology change.
* A removal event that the source emitted before its own miss
  threshold would be noise (sources already enforce this; we re-check
  defensively when the evidence carries a miss count).
* Formatting-only value changes (identical after normalization) are
  noise.
"""

from __future__ import annotations

from core.intelligence.models import CATEGORY_PROVIDER_HEALTH

CONFIDENCE_DRIFT_THRESHOLD = 0.15

_PROVIDER_FAILURE_TYPES = {
    "SCOPE_COLLECTION_FAILED", "TECHNOLOGY_PROVIDER_FAILED",
}
_RECOVERY_TYPES = {"SCOPE_COLLECTION_RECOVERED"}


def _normalized(value):
    """Best-effort normalization for formatting-only comparison."""
    if isinstance(value, str):
        return value.strip().lower().rstrip(".")
    if isinstance(value, dict):
        return {k: _normalized(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return sorted((_normalized(v) for v in value), key=str)
    return value


def classify_noise(event: dict) -> tuple[bool, str | None]:
    """Return ``(is_noise, reason)`` for a canonical event."""
    event_type = event.get("event_type") or ""

    # Provider failures / recoveries: health telemetry, not change.
    if event_type in _PROVIDER_FAILURE_TYPES:
        return True, "provider_failure_is_not_a_change"
    if event_type in _RECOVERY_TYPES:
        return True, "provider_recovery_is_informational"
    if event.get("event_category") == CATEGORY_PROVIDER_HEALTH:
        return True, "provider_health_signal"

    # Confidence drift below the threshold is not a technology change.
    if event_type == "TECHNOLOGY_CONFIDENCE_CHANGED":
        old = (event.get("previous_value") or {})
        new = (event.get("new_value") or {})
        try:
            delta = abs(float(new.get("confidence", 0)) - float(old.get("confidence", 0)))
        except (TypeError, ValueError):
            delta = 1.0
        if delta < CONFIDENCE_DRIFT_THRESHOLD:
            return True, "confidence_drift_below_threshold"

    # Formatting-only changes: identical after normalization.
    prev, new = event.get("previous_value"), event.get("new_value")
    if prev is not None and new is not None and _normalized(prev) == _normalized(new):
        return True, "formatting_only_change"

    # Defensive miss-count check for removal events.
    if event_type.endswith("REMOVED_FROM_OBSERVATION"):
        detail = (event.get("evidence") or {}).get("detail") or {}
        miss_count = detail.get("miss_count")
        if isinstance(miss_count, int) and miss_count < 2:
            return True, "removal_below_miss_threshold"

    return False, None
