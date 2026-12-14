"""Technology change notifications (Telegram + Discord).

Same proven digest pattern as asset/scope intelligence, built on
``core.notifier``:

* only events at/above ``TECH_NOTIFY_MIN_PRIORITY`` are sent;
* events are deduplicated (``notified`` flag) and grouped into one
  digest capped at ``TECH_NOTIFY_MAX_ITEMS`` lines;
* ``TECH_NOTIFY_COOLDOWN_SECONDS`` spaces digests;
* per-program muting via ``TECH_NOTIFY_MUTED_PROGRAMS``;
* each digest links back to the dashboard technology pages.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from config import config
from core import notifier
from core.diff import utcnow
from core.technology_intelligence.models import PRIORITIES
from core.technology_intelligence.store import TECHNOLOGY_EVENTS, TECHNOLOGY_PROVIDER_STATUS

log = logging.getLogger(__name__)

_META_ID = "technology_notification_state"

EVENT_LABELS = {
    "TECHNOLOGY_FIRST_SEEN": "New technology",
    "TECHNOLOGY_REDISCOVERED": "Technology rediscovered",
    "TECHNOLOGY_REMOVED_FROM_OBSERVATION": "No longer observed",
    "TECHNOLOGY_VERSION_CHANGED": "VERSION CHANGED",
    "TECHNOLOGY_CONFIDENCE_CHANGED": "Confidence changed",
    "TECHNOLOGY_CATEGORY_CHANGED": "Category changed",
    "TECHNOLOGY_CONFLICT_DETECTED": "Signal conflict",
    "TECHNOLOGY_PROVIDER_FAILED": "Provider failed",
}


def eligible_priorities() -> list[str]:
    minimum = (getattr(config, "TECH_NOTIFY_MIN_PRIORITY", None) or "MEDIUM").upper()
    if minimum not in PRIORITIES:
        minimum = "MEDIUM"
    return list(PRIORITIES[: PRIORITIES.index(minimum) + 1])


def muted_programs() -> set[str]:
    raw = getattr(config, "TECH_NOTIFY_MUTED_PROGRAMS", None) or []
    return {str(p).strip().lower() for p in raw if str(p).strip()}


def _event_line(event: dict) -> str:
    label = EVENT_LABELS.get(event.get("event_type"), event.get("event_type"))
    host = event.get("hostname") or "?"
    technology = event.get("technology") or "?"
    extra = ""
    old, new = event.get("old") or {}, event.get("new") or {}
    if event.get("event_type") == "TECHNOLOGY_VERSION_CHANGED":
        extra = f" {old.get('version')} → {new.get('version')}"
    elif new.get("version"):
        extra = f" v{new['version']}"
    return f"• [{event.get('priority')}] {label}: {technology}{extra} on {host}"


def _cooldown_ok(db, now) -> bool:
    state = db[TECHNOLOGY_PROVIDER_STATUS].find_one({"_id": _META_ID})
    cooldown = int(getattr(config, "TECH_NOTIFY_COOLDOWN_SECONDS", 900) or 900)
    if state and state.get("last_digest_at"):
        last = state["last_digest_at"]
        if last.tzinfo is None:
            last = last.replace(tzinfo=now.tzinfo)
        if now - last < timedelta(seconds=cooldown):
            return False
    return True


def send_digest(db, *, now=None, dashboard_url: str | None = None) -> int:
    """Send one grouped digest of pending events. Returns sent count."""
    now = now or utcnow()
    if not _cooldown_ok(db, now):
        return 0
    muted = muted_programs()
    pending = list(db[TECHNOLOGY_EVENTS].find(
        {"notified": False, "priority": {"$in": eligible_priorities()}},
        sort=[("created_at", 1)]).limit(500))
    pending = [e for e in pending
               if str(e.get("program_id") or "").lower() not in muted]
    if not pending:
        return 0

    max_items = int(getattr(config, "TECH_NOTIFY_MAX_ITEMS", 30) or 30)
    lines = [_event_line(e) for e in pending[:max_items]]
    if len(pending) > max_items:
        lines.append(f"… and {len(pending) - max_items} more technology events")
    dashboard = dashboard_url or getattr(config, "DASHBOARD_URL", None) or ""
    footer = f"\nDashboard: {dashboard.rstrip('/')}/technology/changes" if dashboard else ""
    message = ("🔬 Technology intelligence digest\n"
               + "\n".join(lines) + footer)
    channels = notifier.configured_channels()
    if not channels:
        log.info("no notification channels configured; technology digest skipped")
        return 0
    delivered = []
    for channel in channels:
        try:
            if notifier.send(channel, message):
                delivered.append(channel)
        except Exception as exc:  # noqa: BLE001 - notifications never break the run
            log.warning("technology digest delivery via %s failed: %s", channel, exc)
    if not delivered:
        return 0

    db[TECHNOLOGY_EVENTS].update_many(
        {"_id": {"$in": [e["_id"] for e in pending]}},
        {"$set": {"notified": True, "notified_at": now}})
    db[TECHNOLOGY_PROVIDER_STATUS].update_one(
        {"_id": _META_ID}, {"$set": {"last_digest_at": now}}, upsert=True)
    return len(pending)
