"""Event ingestion: validation, normalization, dedup, dead-letters.

Guarantees:

* **Idempotent** — a source document is ingested at most once
  (checked through ``(source_collection, source_id)`` provenance).
* **Fault-isolated** — one failing adapter or one malformed document
  never stops the others; malformed documents become DEAD_LETTER
  records carrying the error, the raw reference and nothing else.
* **Dedup merges, never discards** — a recurrence of the same logical
  event inside the window increments ``occurrences`` on the canonical
  event and records the extra provenance in ``merged_source_ids``;
  outside the window it becomes a new logical event (legitimate
  recurring change).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from core.intelligence.adapters import BaseAdapter, default_adapters
from core.intelligence.models import (
    STATUS_DEAD_LETTER, STATUS_NORMALIZED, utcnow, validate_event,
)
from core.intelligence.semantic import classify_noise
from core.intelligence.store import (
    INTEL_EVENTS, INTEL_STATE, STATE_CURSORS_ID, ensure_collections,
)

log = logging.getLogger(__name__)

DEFAULT_DEDUP_WINDOW_HOURS = 24


class IngestionEngine:
    def __init__(self, db, *, adapters: list[BaseAdapter] | None = None,
                 dedup_window_hours: int = DEFAULT_DEDUP_WINDOW_HOURS):
        self.db = db
        self.adapters = adapters if adapters is not None else default_adapters()
        self.dedup_window = timedelta(hours=max(0, int(dedup_window_hours)))
        ensure_collections(db)

    # -- cursors ---------------------------------------------------------
    def _cursors(self) -> dict:
        doc = self.db[INTEL_STATE].find_one({"_id": STATE_CURSORS_ID}) or {}
        return doc.get("cursors") or {}

    def _save_cursor(self, adapter: BaseAdapter, value) -> None:
        if value is None:
            return
        self.db[INTEL_STATE].update_one(
            {"_id": STATE_CURSORS_ID},
            {"$set": {f"cursors.{adapter.source_collection}": value,
                      "updated_at": utcnow()}},
            upsert=True,
        )

    # -- ingestion ---------------------------------------------------------
    def run(self, now: datetime | None = None) -> dict:
        """Pull new source events from every adapter. Returns counters."""
        now = now or utcnow()
        totals = {"fetched": 0, "ingested": 0, "merged": 0, "skipped": 0,
                  "dead_letters": 0, "adapter_errors": 0}
        cursors = self._cursors()
        for adapter in self.adapters:
            try:
                summary = self._run_adapter(
                    adapter, cursors.get(adapter.source_collection), now)
            except Exception:  # noqa: BLE001 - adapter fault isolation
                log.exception("intelligence adapter %s failed",
                              adapter.source_collection)
                totals["adapter_errors"] += 1
                continue
            for key in ("fetched", "ingested", "merged", "skipped", "dead_letters"):
                totals[key] += summary[key]
        return totals

    def _run_adapter(self, adapter: BaseAdapter, since, now: datetime) -> dict:
        summary = {"fetched": 0, "ingested": 0, "merged": 0, "skipped": 0,
                   "dead_letters": 0}
        raws = adapter.fetch(self.db, since)
        summary["fetched"] = len(raws)
        last_cursor = since
        for raw in raws:
            cursor = adapter.cursor_value(raw)
            if cursor is not None:
                last_cursor = cursor
            if self._already_ingested(adapter.source_collection, raw.get("_id")):
                summary["skipped"] += 1
                continue
            try:
                event = adapter.normalize(raw)
            except Exception as exc:  # noqa: BLE001 - per-document isolation
                self._dead_letter(adapter, raw, str(exc), now)
                summary["dead_letters"] += 1
                continue
            if event is None:  # intentionally unsupported row
                summary["skipped"] += 1
                continue
            problems = validate_event(event)
            if problems:
                self._dead_letter(adapter, raw, "; ".join(problems), now)
                summary["dead_letters"] += 1
                continue
            if self._merge_duplicate(event, now):
                summary["merged"] += 1
                continue
            self._insert(event, now)
            summary["ingested"] += 1
        self._save_cursor(adapter, last_cursor)
        return summary

    def _already_ingested(self, collection: str, source_id) -> bool:
        if source_id is None:
            return False
        if self.db[INTEL_EVENTS].find_one(
                {"source_collection": collection, "source_id": source_id},
                {"_id": 1}):
            return True
        return bool(self.db[INTEL_EVENTS].find_one(
            {"source_collection": collection, "merged_source_ids": source_id},
            {"_id": 1}))

    def _merge_duplicate(self, event: dict, now: datetime) -> bool:
        """Merge into an existing canonical event when inside the window."""
        if self.dedup_window.total_seconds() <= 0:
            return False
        existing = self.db[INTEL_EVENTS].find_one(
            {"deduplication_key": event["deduplication_key"],
             "processing_status": {"$ne": STATUS_DEAD_LETTER}},
            sort=[("last_occurred_at", -1)],
        )
        if not existing:
            return False
        last = existing.get("last_occurred_at") or existing.get("occurred_at")
        if not isinstance(last, datetime) or \
                abs((event["occurred_at"] - last).total_seconds()) > \
                self.dedup_window.total_seconds():
            return False  # outside the window: a legitimate recurrence
        self.db[INTEL_EVENTS].update_one(
            {"_id": existing["_id"]},
            {"$inc": {"occurrences": 1},
             "$set": {"last_occurred_at": event["occurred_at"],
                      "updated_at": now},
             "$push": {"merged_source_ids": event["source_id"]}},
        )
        return True

    def _insert(self, event: dict, now: datetime) -> None:
        noise, reason = classify_noise(event)
        event.update({
            "occurrences": 1,
            "merged_source_ids": [],
            "last_occurred_at": event["occurred_at"],
            "noise": noise,
            "noise_reason": reason,
            "processing_status": STATUS_NORMALIZED,
            "incident_id": None,
            "ingested_at": now,
            "created_at": now,
            "updated_at": now,
        })
        self.db[INTEL_EVENTS].insert_one(event)

    def _dead_letter(self, adapter: BaseAdapter, raw: dict, error: str,
                     now: datetime) -> None:
        log.warning("dead-lettering %s/%s: %s", adapter.source_collection,
                    raw.get("_id"), error)
        self.db[INTEL_EVENTS].insert_one({
            "schema_version": 1,
            "event_type": str(raw.get("event_type") or raw.get("type") or "UNKNOWN"),
            "event_category": None,
            "source_module": adapter.source_module,
            "source_collection": adapter.source_collection,
            "source_id": raw.get("_id"),
            "processing_status": STATUS_DEAD_LETTER,
            "error": error,
            "noise": True,
            "noise_reason": "dead_letter",
            "occurrences": 1,
            "incident_id": None,
            "occurred_at": raw.get(adapter.timestamp_field),
            "last_occurred_at": raw.get(adapter.timestamp_field),
            "ingested_at": now,
            "created_at": now,
            "updated_at": now,
        })
