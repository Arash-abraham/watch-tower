"""Historical event stream and change detection.

Events are append-only. ``previous_value``/``new_value`` are stored
as JSON-safe snapshots so the API can render diffs without re-querying
history collections.
"""

from __future__ import annotations

from datetime import datetime

from core.asset_intelligence.models import (
    EVENT_CERT_DISCOVERED,
    EVENT_CERT_EXPIRING,
    EVENT_CERT_REPLACED,
    EVENT_DNS_ADDED,
    EVENT_DNS_CHANGED,
    EVENT_DNS_REMOVED,
    EVENT_IP_CHANGED,
    EVENT_TECH_CHANGED,
)
from core.diff import utcnow


def make_event(event_type: str, asset_id, *, program_id=None, previous=None, new=None,
               source: str | None = None, confidence: float = 1.0, metadata: dict | None = None,
               timestamp: datetime | None = None) -> dict:
    return {
        "event_type": event_type,
        "asset_id": asset_id,
        "program_id": program_id,
        "previous_value": previous,
        "new_value": new,
        "source": source,
        "confidence": float(confidence),
        "metadata": metadata or {},
        "timestamp": timestamp or utcnow(),
        "notification_pending": True,
    }


def diff_dns_snapshots(old: list[dict], new: list[dict]) -> list[dict]:
    """Diff two DNS snapshots (lists of ``{record_type, value}``).

    Returns change dicts with ``kind`` in added/removed/changed.
    A value present under a different type counts as removed+added.
    """
    def key(record: dict) -> tuple[str, str]:
        return ((record.get("record_type") or "").upper(), (record.get("value") or "").strip().lower())

    old_map = {key(r): r for r in old or []}
    new_map = {key(r): r for r in new or []}
    changes: list[dict] = []
    for k in sorted(new_map.keys() - old_map.keys()):
        changes.append({"kind": "added", "record_type": k[0], "value": k[1]})
    for k in sorted(old_map.keys() - new_map.keys()):
        changes.append({"kind": "removed", "record_type": k[0], "value": k[1]})
    # TTL-only changes are "changed" (value identical, ttl differs).
    for k in sorted(old_map.keys() & new_map.keys()):
        old_ttl, new_ttl = old_map[k].get("ttl"), new_map[k].get("ttl")
        if old_ttl is not None and new_ttl is not None and old_ttl != new_ttl:
            changes.append({"kind": "changed", "record_type": k[0], "value": k[1], "old_ttl": old_ttl, "new_ttl": new_ttl})
    return changes


def dns_change_events(asset_id, changes: list[dict], *, program_id=None, source=None, confidence=1.0) -> list[dict]:
    events = []
    for change in changes:
        if change["kind"] == "added":
            events.append(make_event(EVENT_DNS_ADDED, asset_id, program_id=program_id, new=change,
                                     source=source, confidence=confidence, metadata={"record_type": change["record_type"]}))
        elif change["kind"] == "removed":
            events.append(make_event(EVENT_DNS_REMOVED, asset_id, program_id=program_id, previous=change,
                                     source=source, confidence=confidence, metadata={"record_type": change["record_type"]}))
        else:
            events.append(make_event(EVENT_DNS_CHANGED, asset_id, program_id=program_id, previous=change, new=change,
                                     source=source, confidence=confidence, metadata={"record_type": change["record_type"]}))
    return events


def ip_change_event(asset_id, old_ips: list[str], new_ips: list[str], *, program_id=None, source=None) -> dict | None:
    if sorted(old_ips or []) == sorted(new_ips or []):
        return None
    return make_event(EVENT_IP_CHANGED, asset_id, program_id=program_id,
                      previous={"ips": sorted(old_ips or [])}, new={"ips": sorted(new_ips or [])}, source=source)


def certificate_events(asset_id, *, is_new: bool, old_fingerprint: str | None = None,
                       new_fingerprint: str | None = None, expiring: bool = False,
                       program_id=None, source=None) -> list[dict]:
    events = []
    if is_new:
        events.append(make_event(EVENT_CERT_DISCOVERED, asset_id, program_id=program_id,
                                 new={"fingerprint": new_fingerprint}, source=source))
    if old_fingerprint and new_fingerprint and old_fingerprint != new_fingerprint:
        events.append(make_event(EVENT_CERT_REPLACED, asset_id, program_id=program_id,
                                 previous={"fingerprint": old_fingerprint}, new={"fingerprint": new_fingerprint}, source=source))
    if expiring:
        events.append(make_event(EVENT_CERT_EXPIRING, asset_id, program_id=program_id,
                                 new={"fingerprint": new_fingerprint}, source=source))
    return events


def technology_change_events(asset_id, old: list[dict], new: list[dict], *, program_id=None, source=None) -> list[dict]:
    def key(item: dict) -> tuple[str, str]:
        return ((item.get("name") or "").lower(), (item.get("version") or ""))

    old_map = {key(i): i for i in old or []}
    new_map = {key(i): i for i in new or []}
    events = []
    for k in sorted(new_map.keys() - old_map.keys()):
        events.append(make_event(EVENT_TECH_CHANGED, asset_id, program_id=program_id,
                                 new=new_map[k], source=source, metadata={"change": "added"}))
    for k in sorted(old_map.keys() - new_map.keys()):
        events.append(make_event(EVENT_TECH_CHANGED, asset_id, program_id=program_id,
                                 previous=old_map[k], source=source, metadata={"change": "removed"}))
    return events
