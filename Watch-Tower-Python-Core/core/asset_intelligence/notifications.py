"""Asset Intelligence notifications via the existing notifier.

Reuses ``core.notifier`` (Telegram + Discord, retry/429 handling).
Spam controls:

* only event types listed in ``ASSET_NOTIFY_EVENTS`` are sent;
* events are deduplicated per (event_type, asset, change) per digest;
* one digest message groups all pending events, capped at
  ``ASSET_NOTIFY_MAX_ITEMS`` lines ("... and N more" afterwards);
* a cooldown (``ASSET_NOTIFY_COOLDOWN_SECONDS``) spaces out digests;
* delivered events are marked so they are never re-sent
  (idempotent, like the existing change notifier).
"""

from __future__ import annotations

import logging
from datetime import timedelta

from config import config
from core import notifier
from core.asset_intelligence.store import ASSET_EVENTS, ASSETS
from core.diff import utcnow

log = logging.getLogger(__name__)

_META = "asset_statistics"  # reuse the stats collection for the cursor doc
_META_ID = "asset_notification_state"

EVENT_LABELS = {
    "ASSET_DISCOVERED": "New asset",
    "ASSET_REDISCOVERED": "Asset re-observed",
    "ASSET_REMOVED_FROM_OBSERVATION": "Asset no longer observed",
    "DNS_RECORD_ADDED": "DNS record added",
    "DNS_RECORD_REMOVED": "DNS record removed",
    "DNS_RECORD_CHANGED": "DNS record changed",
    "IP_CHANGED": "IP changed",
    "CERTIFICATE_DISCOVERED": "New certificate",
    "CERTIFICATE_EXPIRING": "Certificate expiring",
    "CERTIFICATE_REPLACED": "Certificate replaced",
    "TECHNOLOGY_CHANGED": "Technology changed",
    "SCOPE_CLASSIFICATION_CHANGED": "Scope classification changed",
    "ASSET_ASSOCIATION_CHANGED": "Program association changed",
}


def enabled_event_types() -> set[str]:
    configured = config.ASSET_NOTIFY_EVENTS or []
    return {item.upper() for item in configured}


def _dedup_key(event: dict) -> tuple:
    new = event.get("new_value") or {}
    prev = event.get("previous_value") or {}
    return (
        event.get("event_type"),
        str(event.get("asset_id")),
        str(sorted(new.items())) if isinstance(new, dict) else str(new),
        str(sorted(prev.items())) if isinstance(prev, dict) else str(prev),
    )


def build_asset_message(events: list[dict], assets_by_id: dict, *, max_items: int | None = None) -> str:
    """Render a grouped digest of asset events (no secrets, plain text)."""
    if not events:
        return ""
    max_items = max_items or config.ASSET_NOTIFY_MAX_ITEMS or 30
    grouped: dict[str, list[dict]] = {}
    for event in events:
        grouped.setdefault(event.get("event_type", "?"), []).append(event)
    lines = [
        "WATCH TOWER — asset intelligence",
        f"{len(events)} event(s) across {len(grouped)} type(s)",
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
            asset = assets_by_id.get(event.get("asset_id"))
            label = (asset or {}).get("display_value") or (asset or {}).get("canonical_value") or "?"
            detail = ""
            new = event.get("new_value")
            prev = event.get("previous_value")
            if event_type == "SCOPE_CLASSIFICATION_CHANGED" and isinstance(new, dict):
                detail = f" {((prev or {}).get('scope_status') or '?')} -> {new.get('scope_status')}"
            elif event_type.startswith("DNS_") and isinstance(new or prev, dict):
                record = new if isinstance(new, dict) else prev
                detail = f" {record.get('record_type', '')} {record.get('value', '')}".rstrip()
            elif event_type == "CERTIFICATE_EXPIRING" and isinstance(new, dict) and new.get("valid_to"):
                detail = f" expires {new['valid_to']}"
            lines.append(f"  · {label}{detail}")
            rendered += 1
        lines.append("")
    if hidden:
        lines.append(f"... and {hidden} more event(s). Open the dashboard for details.")
    else:
        lines.append("Open the dashboard for details.")
    return "\n".join(lines).rstrip()


def flush_notifications(db, now=None, *, force: bool = False) -> dict:
    """Send one digest of pending asset events. Idempotent per event."""
    now = now or utcnow()
    result = {"sent": 0, "events": 0, "skipped": None}
    channels = notifier.configured_channels()
    if not channels:
        result["skipped"] = "no notification channels configured"
        return result
    state = db[_META].find_one({"_id": _META_ID}) or {}
    cooldown = int(config.ASSET_NOTIFY_COOLDOWN_SECONDS or 0)
    last_sent = state.get("last_sent_at")
    if not force and last_sent is not None and cooldown > 0:
        if last_sent.tzinfo is None:
            last_sent = last_sent.replace(tzinfo=now.tzinfo)
        if now < last_sent + timedelta(seconds=cooldown):
            result["skipped"] = "cooldown active"
            return result
    wanted = enabled_event_types()
    pending = list(
        db[ASSET_EVENTS]
        .find({"notification_pending": True, "event_type": {"$in": sorted(wanted)}})
        .sort("timestamp", 1)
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
    asset_ids = list({event["asset_id"] for event in unique if event.get("asset_id") is not None})
    assets_by_id = {doc["_id"]: doc for doc in db[ASSETS].find({"_id": {"$in": asset_ids}})}
    message = build_asset_message(unique, assets_by_id)
    delivered = [channel for channel in channels if notifier.send(channel, message)]
    if not delivered:
        result["skipped"] = "delivery failed on all channels"
        return result
    processed = [event["_id"] for event in unique] + duplicates
    db[ASSET_EVENTS].update_many(
        {"_id": {"$in": processed}},
        {"$set": {"notification_pending": False, "notified_at": now, "notified_channels": delivered}},
    )
    db[_META].update_one({"_id": _META_ID}, {"$set": {"last_sent_at": now}}, upsert=True)
    result.update({"sent": len(delivered), "events": len(unique)})
    log.info("asset digest sent: %d events to %s", len(unique), ", ".join(delivered))
    return result
