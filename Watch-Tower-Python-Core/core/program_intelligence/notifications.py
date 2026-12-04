"""Program intelligence notifications (Telegram + Discord).

Digest pattern consistent with Modules 02-04:

* one grouped digest per run, capped lines;
* deduplicated via ``notified_at`` on the source event/recommendation
  documents (never re-sent);
* only meaningful events: program policy/reward/status changes,
  newly created high-priority recommendations, plan lifecycle events;
* advisory matches are reported with qualified applicability only.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from config import config
from core import notifier
from core.diff import utcnow
from core.program_intelligence.models import (
    PROGRAM_EVENTS, RECOMMENDATIONS, PRIORITY_HIGH, PRIORITY_CRITICAL,
)

log = logging.getLogger(__name__)

_META_ID = "program_intelligence_notification_state"
_STATE_COLLECTION = "priority_settings"  # reused small-state store; settings_id distinct

NOTIFY_EVENT_TYPES = (
    "PROGRAM_POLICY_CHANGED", "PROGRAM_REWARD_CHANGED", "PROGRAM_STATUS_CHANGED",
)
NOTIFY_REC_CATEGORIES = {"NEW_SCOPE", "COVERAGE_GAP", "PROGRAM_POLICY_CHANGE",
                         "TECHNOLOGY_CHANGE", "AUTHENTICATION_SURFACE_CHANGE"}
HIGH_PRIORITY_TOTAL = 60.0
MAX_LINES = 15


def _cooldown_ok(db, now) -> bool:
    state = db[_STATE_COLLECTION].find_one({"settings_id": _META_ID})
    cooldown = int(getattr(config, "PI_NOTIFY_COOLDOWN_SECONDS", 900) or 900)
    if state and state.get("last_digest_at"):
        last = state["last_digest_at"]
        if last.tzinfo is None:
            last = last.replace(tzinfo=now.tzinfo)
        if now - last < timedelta(seconds=cooldown):
            return False
    return True


def build_digest(db, *, now=None, limit: int = MAX_LINES) -> list[str]:
    now = now or utcnow()
    lines: list[str] = []
    events = list(db[PROGRAM_EVENTS].find(
        {"event_type": {"$in": list(NOTIFY_EVENT_TYPES)}, "notified_at": {"$exists": False}})
        .sort("occurred_at", -1).limit(limit))
    for event in events:
        lines.append(f"• Program {str(event.get('event_type', 'CHANGE')).replace('_', ' ').lower()}: "
                     f"{event.get('summary') or event.get('program_id')}")

    remaining = limit - len(lines)
    if remaining > 0:
        recs = list(db[RECOMMENDATIONS].find(
            {"status": "OPEN", "notified_at": {"$exists": False},
             "priority_score": {"$gte": HIGH_PRIORITY_TOTAL}})
            .sort("priority_score", -1).limit(remaining))
        for rec in recs:
            lines.append(f"• [{rec.get('priority_score'):.0f}] {rec.get('category')}: "
                         f"{rec.get('title') or rec.get('_id')}")
    return lines


def mark_notified(db, *, now=None, event_ids=None, rec_ids=None) -> None:
    now = now or utcnow()
    if event_ids:
        db[PROGRAM_EVENTS].update_many({"_id": {"$in": list(event_ids)}}, {"$set": {"notified_at": now}})
    if rec_ids:
        db[RECOMMENDATIONS].update_many({"_id": {"$in": list(rec_ids)}}, {"$set": {"notified_at": now}})


def send_digest(db, *, now=None) -> int:
    """Send one grouped digest; returns number of notified items."""
    now = now or utcnow()
    if not _cooldown_ok(db, now):
        log.info("program intelligence digest skipped (cooldown)")
        return 0
    events = list(db[PROGRAM_EVENTS].find(
        {"event_type": {"$in": list(NOTIFY_EVENT_TYPES)}, "notified_at": {"$exists": False}})
        .sort("occurred_at", -1).limit(MAX_LINES))
    recs = list(db[RECOMMENDATIONS].find(
        {"status": "OPEN", "notified_at": {"$exists": False},
         "priority_score": {"$gte": HIGH_PRIORITY_TOTAL}})
        .sort("priority_score", -1).limit(max(0, MAX_LINES - len(events))))
    lines = [f"• Program {str(e.get('event_type', 'CHANGE')).replace('_', ' ').lower()}: {e.get('summary') or ''}"
             for e in events]
    lines += [f"• [{r.get('priority_score', 0):.0f}] {r.get('category')}: {r.get('title') or r.get('_id')}"
              for r in recs]
    if not lines:
        return 0
    text = "Watch Tower — Program Intelligence\n" + "\n".join(lines)
    sent_any = False
    for channel in notifier.configured_channels():
        if notifier.send(channel, text):
            sent_any = True
    if sent_any:
        mark_notified(db, now=now,
                      event_ids=[e["_id"] for e in events],
                      rec_ids=[r["_id"] for r in recs])
        db[_STATE_COLLECTION].update_one(
            {"settings_id": _META_ID},
            {"$set": {"settings_id": _META_ID, "last_digest_at": now}},
            upsert=True)
    return len(events) + len(recs)
