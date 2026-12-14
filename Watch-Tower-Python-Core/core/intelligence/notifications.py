"""Incident notifications through the existing notifier channels.

Mirrors the digest semantics of Modules 01–03: priority floor,
cooldown, item cap, and a `notified` flag so an unchanged incident is
never announced twice. New correlated evidence resets the flag (the
incident manager does that), which is the only way an incident can
notify again.
"""

from __future__ import annotations

import logging
from datetime import datetime

from core.intelligence.models import PRIORITY_RANK, utcnow
from core.intelligence.store import INTEL_INCIDENTS, INTEL_STATE, STATE_NOTIFY_ID

log = logging.getLogger(__name__)

DEFAULT_MIN_PRIORITY = "HIGH"
DEFAULT_MAX_ITEMS = 20
DEFAULT_COOLDOWN_SECONDS = 900


def _passes_floor(priority: str | None, floor: str) -> bool:
    return PRIORITY_RANK.get(priority or "", 99) <= PRIORITY_RANK.get(floor, 1)


def send_digest(db, *, notifier=None, min_priority: str = DEFAULT_MIN_PRIORITY,
                max_items: int = DEFAULT_MAX_ITEMS,
                cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS,
                dashboard_base: str = "/intel/incidents",
                now: datetime | None = None) -> dict:
    """Send one grouped digest of unnotified incidents. Returns counters."""
    if notifier is None:
        from core import notifier as notifier_module
        notifier = notifier_module
    now = now or utcnow()

    state = db[INTEL_STATE].find_one({"_id": STATE_NOTIFY_ID}) or {}
    last_sent = state.get("last_sent_at")
    if isinstance(last_sent, datetime) and \
            (now - last_sent).total_seconds() < max(0, cooldown_seconds):
        return {"sent": 0, "skipped": "cooldown"}

    candidates = list(db[INTEL_INCIDENTS].find(
        {"notified": {"$ne": True}}).sort("priority_score", -1))
    eligible = [i for i in candidates if _passes_floor(i.get("priority"), min_priority)]
    if not eligible:
        return {"sent": 0, "skipped": "nothing_eligible"}
    batch = eligible[:max(1, max_items)]

    lines = [f"Watch Tower: {len(batch)} intelligence incident(s) need review"]
    for incident in batch:
        lines.append(
            f"[{incident.get('priority')}] {incident.get('title')} — "
            f"score {incident.get('priority_score')}/100, "
            f"{incident.get('event_count', 0)} event(s) → "
            f"{dashboard_base}/{incident['_id']}")
    if len(eligible) > len(batch):
        lines.append(f"(+{len(eligible) - len(batch)} more in the dashboard)")
    lines.append("Priority ranks review effort, not confirmed risk.")
    text = "\n".join(lines)

    channels = notifier.configured_channels()
    delivered = 0
    for channel in channels:
        try:
            if notifier.send(channel, text):
                delivered += 1
        except Exception:  # noqa: BLE001 - channel isolation
            log.exception("intelligence digest failed for channel %s", channel)
    if channels and delivered == 0:
        return {"sent": 0, "skipped": "delivery_failed"}

    db[INTEL_INCIDENTS].update_many(
        {"_id": {"$in": [i["_id"] for i in batch]}},
        {"$set": {"notified": True, "notified_at": now}})
    db[INTEL_STATE].update_one(
        {"_id": STATE_NOTIFY_ID},
        {"$set": {"last_sent_at": now}}, upsert=True)
    return {"sent": len(batch), "channels": delivered}
