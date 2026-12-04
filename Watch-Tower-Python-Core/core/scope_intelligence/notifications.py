"""Scope change notifications via the existing notifier.

Reuses ``core.notifier`` (Telegram + Discord, retry/429 handling)
with the same digest pattern as asset intelligence:

* only events at/above ``SCOPE_NOTIFY_MIN_PRIORITY`` are sent;
* one digest groups all pending events, capped at
  ``SCOPE_NOTIFY_MAX_ITEMS`` lines;
* a cooldown (``SCOPE_NOTIFY_COOLDOWN_SECONDS``) spaces digests;
* delivered events flip ``notified`` so they are never re-sent.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from config import config
from core import notifier
from core.diff import utcnow
from core.scope_intelligence.models import PRIORITIES
from core.scope_intelligence.store import SCOPE_CHANGE_EVENTS

log = logging.getLogger(__name__)

_META = "scope_audit_logs"  # state doc lives alongside the audit trail
_META_ID = "scope_notification_state"

EVENT_LABELS = {
    "SCOPE_RULE_ADDED": "Rule added",
    "SCOPE_RULE_REMOVED": "Rule removed",
    "SCOPE_RULE_MODIFIED": "Rule modified",
    "SCOPE_EXPANDED": "Scope EXPANDED",
    "SCOPE_RESTRICTED": "Scope RESTRICTED",
    "SCOPE_CATEGORY_CHANGED": "Category changed",
    "SCOPE_RESTRICTION_CHANGED": "Restrictions changed",
    "SCOPE_SOURCE_CHANGED": "Source changed",
    "SCOPE_COLLECTION_FAILED": "Collection FAILED",
    "SCOPE_COLLECTION_RECOVERED": "Collection recovered",
    "SCOPE_CONFLICT_DETECTED": "Rule conflict",
    "ASSET_SCOPE_RECLASSIFIED": "Asset reclassified",
}


def eligible_priorities() -> list[str]:
    minimum = (config.SCOPE_NOTIFY_MIN_PRIORITY or "MEDIUM").upper()
    if minimum not in PRIORITIES:
        minimum = "MEDIUM"
    # PRIORITIES is ordered CRITICAL..INFO.
    return list(PRIORITIES[: PRIORITIES.index(minimum) + 1])


def _event_line(event: dict) -> str:
    label = EVENT_LABELS.get(event.get("event_type"), event.get("event_type"))
    program = event.get("program_name") or event.get("slug") or event.get("source") or "?"
    detail = event.get("detail") or {}
    extra = ""
    rule = detail.get("rule") or detail.get("new_rule")
    if rule:
        extra = f" {rule.get('value')}"
    elif detail.get("asset"):
        extra = f" {detail['asset']}: {detail.get('old_status')} -> {detail.get('new_status')}"
    elif detail.get("message"):
        extra = f" {detail['message']}"
    return f"  · [{event.get('priority')}] {program}:{extra} ({label})"


def build_scope_message(events: list[dict], *, max_items: int | None = None) -> str:
    if not events:
        return ""
    max_items = max_items or config.SCOPE_NOTIFY_MAX_ITEMS or 30
    grouped: dict[str, list[dict]] = {}
    for event in events:
        grouped.setdefault(event.get("event_type", "?"), []).append(event)
    lines = [
        "WATCH TOWER — scope intelligence",
        f"{len(events)} scope event(s) across {len(grouped)} type(s)",
        "",
    ]
    rendered = 0
    hidden = 0
    for event_type in sorted(grouped):
        bucket = grouped[event_type]
        lines.append(f"{EVENT_LABELS.get(event_type, event_type)} ({len(bucket)})")
        for event in bucket:
            if rendered >= max_items:
                hidden += 1
                continue
            lines.append(_event_line(event))
            rendered += 1
        lines.append("")
    if hidden:
        lines.append(f"... and {hidden} more event(s). Open the dashboard for details.")
    else:
        lines.append("Open the dashboard for details.")
    return "\n".join(lines).rstrip()


def _dedup_key(event: dict) -> tuple:
    detail = event.get("detail") or {}
    rule = detail.get("rule") or detail.get("new_rule") or {}
    return (
        event.get("event_type"),
        str(event.get("program_id")),
        rule.get("rule_id") or detail.get("asset") or detail.get("message") or "",
        str(event.get("new_version")),
    )


def flush_notifications(db, now=None, *, force: bool = False) -> dict:
    """Send one digest of pending scope events. Idempotent per event."""
    now = now or utcnow()
    result = {"sent": 0, "events": 0, "skipped": None}
    channels = notifier.configured_channels()
    if not channels:
        result["skipped"] = "no notification channels configured"
        return result

    state = db[_META].find_one({"_id": _META_ID}) or {}
    cooldown = int(config.SCOPE_NOTIFY_COOLDOWN_SECONDS or 0)
    last_sent = state.get("last_sent_at")
    if not force and last_sent is not None and cooldown > 0:
        if last_sent.tzinfo is None:
            last_sent = last_sent.replace(tzinfo=now.tzinfo)
        if now < last_sent + timedelta(seconds=cooldown):
            result["skipped"] = "cooldown active"
            return result

    pending = list(
        db[SCOPE_CHANGE_EVENTS]
        .find({"notified": False, "priority": {"$in": eligible_priorities()}})
        .sort("detected_at", 1)
        .limit(500)
    )
    if not pending:
        result["skipped"] = "no pending events"
        return result

    seen: set = set()
    unique: list[dict] = []
    duplicates: list = []
    for event in pending:
        key = _dedup_key(event)
        if key in seen:
            duplicates.append(event["_id"])
            continue
        seen.add(key)
        unique.append(event)

    message = build_scope_message(unique)
    delivered = [channel for channel in channels if notifier.send(channel, message)]
    if not delivered:
        result["skipped"] = "delivery failed on all channels"
        return result

    processed = [event["_id"] for event in unique] + duplicates
    db[SCOPE_CHANGE_EVENTS].update_many(
        {"_id": {"$in": processed}},
        {"$set": {"notified": True, "notified_at": now, "notified_channels": delivered}},
    )
    db[_META].update_one({"_id": _META_ID}, {"$set": {"last_sent_at": now}}, upsert=True)
    result.update({"sent": len(delivered), "events": len(unique)})
    log.info("scope digest sent: %d events to %s", len(unique), ", ".join(delivered))
    return result
