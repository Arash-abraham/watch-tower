"""Datetime normalization helpers.

MongoDB drivers return naive UTC datetimes by default while ``utcnow()``
is tz-aware — mixing them raises TypeError. All Module 06 comparisons
go through ``aware()``.
"""

from __future__ import annotations

from datetime import datetime, timezone


def aware(value) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime):
        try:
            value = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def age_days(now: datetime, then) -> float | None:
    then = aware(then)
    if then is None:
        return None
    delta = aware(now) - then
    return max(0.0, delta.days + delta.seconds / 86400.0)
