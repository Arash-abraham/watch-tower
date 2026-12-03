"""Event correlation: group related events into incident candidates.

Correlation dimensions (section 9):

* **Asset correlation** — events on the same asset.
* **Program correlation** — program-wide events (scope, program meta).
* **Temporal correlation** — only events inside a configurable window
  join the same group.
* **Relationship correlation** — assets linked in the Module 01
  relationship graph fold into the same group when enabled.

Every group carries explainable evidence (why these events were
grouped). Events without any shared identity stay independent — two
events are never merged merely because they are simultaneous.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from core.intelligence.models import (
    CATEGORY_MULTI_SIGNAL, STATUS_DEAD_LETTER, utcnow,
)
from core.intelligence.store import INTEL_EVENTS

log = logging.getLogger(__name__)

DEFAULT_WINDOW_HOURS = 48
RELATIONSHIPS_COLLECTION = "asset_relationships"


def correlation_key(event: dict) -> str:
    """Deterministic grouping identity for an event."""
    if event.get("asset_id") is not None:
        return f"asset:{event['asset_id']}"
    if event.get("program_id") is not None:
        return f"program:{event['program_id']}"
    slug = (event.get("evidence") or {}).get("slug") or \
        (event.get("new_value") or {}).get("slug") if isinstance(event.get("new_value"), dict) else None
    if slug:
        return f"platform:{event.get('source_provider')}:{slug}"
    return f"type:{event.get('event_type')}"


class Correlator:
    def __init__(self, db, *, window_hours: int = DEFAULT_WINDOW_HOURS,
                 use_relationships: bool = True):
        self.db = db
        self.window = timedelta(hours=max(1, int(window_hours)))
        self.use_relationships = use_relationships

    def pending_events(self) -> list[dict]:
        """Non-noise events not yet attached to an incident."""
        return list(self.db[INTEL_EVENTS].find({
            "incident_id": None,
            "noise": {"$ne": True},
            "processing_status": {"$ne": STATUS_DEAD_LETTER},
        }).sort("occurred_at", 1))

    def build_groups(self, events: list[dict] | None = None,
                     now: datetime | None = None) -> list[dict]:
        """Group pending events; returns correlation group dicts."""
        now = now or utcnow()
        events = self.pending_events() if events is None else events
        asset_alias = self._relationship_aliases(events) if self.use_relationships else {}

        groups: dict[str, dict] = {}
        for event in events:
            key = correlation_key(event)
            key = asset_alias.get(key, key)
            group = groups.get(key)
            occurred = event.get("occurred_at") or now
            if group and (occurred - group["last_seen"]) > self.window:
                # Outside the temporal window: flush into a new group id.
                groups[f"{key}#{occurred.isoformat()}"] = group
                group = None
            if group is None:
                group = {
                    "correlation_key": key,
                    "event_ids": [],
                    "events": [],
                    "categories": set(),
                    "asset_ids": set(),
                    "program_ids": set(),
                    "first_seen": occurred,
                    "last_seen": occurred,
                    "evidence": [],
                }
                groups[key] = group
            group["event_ids"].append(event["_id"])
            group["events"].append(event)
            if event.get("event_category"):
                group["categories"].add(event["event_category"])
            if event.get("asset_id") is not None:
                group["asset_ids"].add(event["asset_id"])
            if event.get("program_id") is not None:
                group["program_ids"].add(event["program_id"])
            group["first_seen"] = min(group["first_seen"], occurred)
            group["last_seen"] = max(group["last_seen"], occurred)

        result = []
        for group in groups.values():
            group["categories"] = sorted(group["categories"])
            group["asset_ids"] = list(group["asset_ids"])
            group["program_ids"] = list(group["program_ids"])
            group["category"] = (CATEGORY_MULTI_SIGNAL
                                 if len(group["categories"]) > 1
                                 else (group["categories"][0] if group["categories"] else None))
            group["evidence"] = self._explain(group)
            result.append(group)
        return result

    def _relationship_aliases(self, events: list[dict]) -> dict[str, str]:
        """Map ``asset:<id>`` keys of related assets onto one shared key.

        Only assets that already appear in the pending event set are
        considered, and the alias evidence is preserved on the group.
        """
        asset_ids = {e["asset_id"] for e in events if e.get("asset_id") is not None}
        if len(asset_ids) < 2:
            return {}
        aliases: dict[str, str] = {}
        try:
            edges = self.db[RELATIONSHIPS_COLLECTION].find({
                "source_asset_id": {"$in": list(asset_ids)},
                "target_asset_id": {"$in": list(asset_ids)},
            })
            for edge in edges:
                a = f"asset:{edge.get('source_asset_id')}"
                b = f"asset:{edge.get('target_asset_id')}"
                canonical = min(a, b)
                aliases[a] = aliases.get(a, canonical)
                aliases[b] = aliases.get(b, canonical)
        except Exception:  # noqa: BLE001 - relationship graph optional
            log.debug("relationship correlation unavailable", exc_info=True)
        return aliases

    def _explain(self, group: dict) -> list[dict]:
        evidence = []
        if group["asset_ids"]:
            evidence.append({
                "dimension": "asset",
                "detail": f"{len(group['events'])} event(s) share "
                          f"{len(group['asset_ids'])} correlated asset(s)",
            })
        elif group["program_ids"]:
            evidence.append({
                "dimension": "program",
                "detail": f"{len(group['events'])} event(s) affect the same program",
            })
        evidence.append({
            "dimension": "temporal",
            "detail": "events fall inside one "
                      f"{int(self.window.total_seconds() // 3600)}h correlation window "
                      f"({group['first_seen'].isoformat()} → {group['last_seen'].isoformat()})",
        })
        if len(group["categories"]) > 1:
            evidence.append({
                "dimension": "multi_signal",
                "detail": "independent signal categories: " + ", ".join(group["categories"]),
            })
        return evidence
