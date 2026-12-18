"""Findings notification outbox (Telegram + Discord).

Consistent with the other modules: queued documents with a dedup key, one
digest per cooldown window, idempotent marking, and only non-sensitive
content — id, cleaned title, status, severity, confidence. Never evidence,
request/response data, tokens, PII or file paths.

The outbox is shared: the Laravel findings API writes the same documents
(``finding_notifications``) for manually ingested findings, so a single
flush in the collector delivers both.
"""
from __future__ import annotations

import logging
import re
from datetime import timedelta

from pymongo import ASCENDING

from config import config
from core import notifier
from core.diff import utcnow

log = logging.getLogger(__name__)

FINDING_NOTIFICATIONS = "finding_notifications"
STATE_ID = "finding_notification_state"
_CONTROL = re.compile(r'[\x00-\x1f\x7f]')


def ensure_indexes(db) -> None:
    try:
        db[FINDING_NOTIFICATIONS].create_index("dedup_key", unique=True)
        db[FINDING_NOTIFICATIONS].create_index([("sent_at", ASCENDING), ("queued_at", ASCENDING)])
    except Exception:  # noqa: BLE001 - index creation is best effort
        log.debug("finding notification indexes could not be ensured", exc_info=True)


def queue_finding_event(db, event_type: str, finding: dict, *, now=None) -> bool:
    """Idempotent outbox write: one entry per (event_type, finding)."""
    finding_id = str(finding.get("_id") or "")
    if not finding_id:
        return False
    ensure_indexes(db)
    key = f"{event_type}:{finding_id}"
    now = now or utcnow()
    db[FINDING_NOTIFICATIONS].update_one(
        {"dedup_key": key},
        {"$setOnInsert": {
            "dedup_key": key,
            "event_type": event_type,
            "finding_id": finding_id,
            "program_id": str(finding.get("program_id") or ""),
            "title": _CONTROL.sub("", str(finding.get("title") or ""))[:200],
            "status": str(finding.get("status") or "NEW"),
            "severity": finding.get("severity"),
            "confidence": finding.get("confidence"),
            "queued_at": now,
            "sent_at": None,
        }},
        upsert=True,
    )
    return True


def _cooldown_ok(db, now) -> bool:
    state = db[FINDING_NOTIFICATIONS].find_one({"_id": STATE_ID})
    if not state or not state.get("last_digest_at"):
        return True
    last = state["last_digest_at"]
    if last.tzinfo is None:
        last = last.replace(tzinfo=now.tzinfo)
    cooldown = int(getattr(config, "FINDING_NOTIFY_COOLDOWN_SECONDS", 900) or 900)
    return now - last >= timedelta(seconds=cooldown)


def _mark_cooldown(db, now) -> None:
    db[FINDING_NOTIFICATIONS].update_one(
        {"_id": STATE_ID},
        {"$set": {"last_digest_at": now}},
        upsert=True,
    )


def _program_name(db, program_id: str):
    from bson import ObjectId

    candidates = [program_id]
    if ObjectId.is_valid(program_id):
        candidates.append(ObjectId(program_id))
    program = db["programs"].find_one({"_id": {"$in": candidates}})
    if program:
        return str(program.get("program_name") or program.get("slug") or program_id)
    return program_id


def build_digest(db, items, *, limit: int) -> list[str]:
    lines = []
    for item in items[:limit]:
        severity = item.get("severity") or "UNSCORED"
        confidence = item.get("confidence")
        confidence_label = f"{confidence:.0f}" if isinstance(confidence, (int, float)) else "—"
        title = _CONTROL.sub("", str(item.get("title") or "Untitled finding"))[:120]
        program = _program_name(db, str(item.get("program_id") or ""))
        finding_ref = str(item.get("finding_id") or "")[:12]
        lines.append(
            f"• [{severity}] {title} — {item.get('status', 'NEW')} "
            f"(confidence {confidence_label}) · {program} · id {finding_ref}…"
        )
    return lines


def send_pending(db, *, now=None, send_fn=None, channels=None) -> int:
    """Send one digest of queued finding events; returns items delivered."""
    if getattr(config, "FINDING_NOTIFY_ENABLED", True) is False:
        return 0
    now = now or utcnow()
    if channels is None:
        channels = notifier.configured_channels()
    if not channels:
        return 0

    limit = max(1, int(getattr(config, "FINDING_NOTIFY_MAX_ITEMS", 20) or 20))
    items = list(
        db[FINDING_NOTIFICATIONS]
        .find({"sent_at": None, "event_type": {"$exists": True}})
        .sort("queued_at", ASCENDING)
        .limit(limit)
    )
    if not items:
        return 0
    if not _cooldown_ok(db, now):
        log.info("findings digest skipped (cooldown)")
        return 0

    lines = build_digest(db, items, limit=limit)
    if not lines:
        return 0
    text = "Watch Tower — Findings\n" + "\n".join(lines)

    deliver = send_fn or notifier.send
    delivered = 0
    for channel in channels:
        try:
            if deliver(channel, text):
                delivered += 1
        except Exception:  # noqa: BLE001 - one broken channel must not lose the batch
            log.warning("finding digest failed for channel %s", channel, exc_info=True)

    if delivered:
        db[FINDING_NOTIFICATIONS].update_many(
            {"_id": {"$in": [item["_id"] for item in items]}},
            {"$set": {"sent_at": now}},
        )
        _mark_cooldown(db, now)
        log.info("findings digest: %d item(s) delivered", len(items))
    return len(items) if delivered else 0
