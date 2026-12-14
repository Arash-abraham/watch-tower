"""Source adapters: map raw module events onto the canonical model.

Each adapter implements:

* ``get_source_module()``
* ``get_supported_event_types()``
* ``fetch(db, since)``  — raw source documents newer than the cursor
* ``normalize(raw)``    — canonical event dict or ``None`` to skip

Adapters never modify source documents. Idempotency is enforced by the
ingestion engine through ``(source_collection, source_id)`` provenance,
so re-running an adapter over the same documents is safe.
"""

from __future__ import annotations

import logging
from datetime import datetime

from core.intelligence.models import (
    CATEGORY_ASSET_DISCOVERY, CATEGORY_CERTIFICATE_CHANGE, CATEGORY_DNS_CHANGE,
    CATEGORY_INFRASTRUCTURE_CHANGE, CATEGORY_PROGRAM_CHANGE,
    CATEGORY_PROVIDER_HEALTH, CATEGORY_RELATIONSHIP_CHANGE,
    CATEGORY_SCOPE_CHANGE, CATEGORY_TECHNOLOGY_CHANGE,
    CATEGORY_TECHNOLOGY_EXPOSURE, SOURCE_ASSET, SOURCE_PLATFORM, SOURCE_SCOPE,
    SOURCE_TECHNOLOGY, make_event,
)

log = logging.getLogger(__name__)

FETCH_BATCH = 500

# String confidences (Module 02) -> floats.
_CONFIDENCE_WORDS = {"HIGH": 0.9, "MEDIUM": 0.6, "LOW": 0.3}


def _confidence(value, default: float = 0.5) -> float:
    if isinstance(value, str):
        return _CONFIDENCE_WORDS.get(value.upper(), default)
    if isinstance(value, (int, float)) and 0.0 <= float(value) <= 1.0:
        return float(value)
    return default


class BaseAdapter:
    source_module = ""
    source_collection = ""
    timestamp_field = ""

    def get_source_module(self) -> str:
        return self.source_module

    def get_supported_event_types(self) -> tuple:
        raise NotImplementedError

    def fetch(self, db, since: datetime | None) -> list[dict]:
        query = {}
        if since is not None:
            query[self.timestamp_field] = {"$gt": since}
        return list(
            db[self.source_collection].find(query)
            .sort(self.timestamp_field, 1).limit(FETCH_BATCH)
        )

    def cursor_value(self, raw: dict):
        return raw.get(self.timestamp_field)

    def normalize(self, raw: dict) -> dict | None:
        raise NotImplementedError


class AssetEventsAdapter(BaseAdapter):
    """Module 01 ``asset_events`` -> canonical events."""

    source_module = SOURCE_ASSET
    source_collection = "asset_events"
    timestamp_field = "timestamp"

    _CATEGORIES = {
        "ASSET_DISCOVERED": CATEGORY_ASSET_DISCOVERY,
        "ASSET_REDISCOVERED": CATEGORY_ASSET_DISCOVERY,
        "ASSET_REMOVED_FROM_OBSERVATION": CATEGORY_ASSET_DISCOVERY,
        "DNS_RECORD_ADDED": CATEGORY_DNS_CHANGE,
        "DNS_RECORD_REMOVED": CATEGORY_DNS_CHANGE,
        "DNS_RECORD_CHANGED": CATEGORY_DNS_CHANGE,
        "IP_CHANGED": CATEGORY_INFRASTRUCTURE_CHANGE,
        "CERTIFICATE_DISCOVERED": CATEGORY_CERTIFICATE_CHANGE,
        "CERTIFICATE_EXPIRING": CATEGORY_CERTIFICATE_CHANGE,
        "CERTIFICATE_REPLACED": CATEGORY_CERTIFICATE_CHANGE,
        "TECHNOLOGY_CHANGED": CATEGORY_TECHNOLOGY_CHANGE,
        "SCOPE_CLASSIFICATION_CHANGED": CATEGORY_SCOPE_CHANGE,
        "ASSET_ASSOCIATION_CHANGED": CATEGORY_RELATIONSHIP_CHANGE,
    }

    def get_supported_event_types(self) -> tuple:
        return tuple(self._CATEGORIES)

    def normalize(self, raw: dict) -> dict | None:
        event_type = raw.get("event_type") or ""
        category = self._CATEGORIES.get(event_type)
        if category is None:
            return None
        occurred = raw.get("timestamp")
        if not isinstance(occurred, datetime):
            raise ValueError(f"asset event {raw.get('_id')} has no timestamp")
        metadata = dict(raw.get("metadata") or {})
        return make_event(
            event_type=event_type, event_category=category,
            source_module=self.source_module, source_collection=self.source_collection,
            source_id=raw.get("_id"), occurred_at=occurred,
            program_id=raw.get("program_id"), asset_id=raw.get("asset_id"),
            previous_value=raw.get("previous_value"), new_value=raw.get("new_value"),
            confidence=_confidence(raw.get("confidence"), 0.7),
            source_provider=raw.get("source"),
            scope_status_at_event=metadata.get("scope_status"),
            evidence={"metadata": metadata} if metadata else {},
        )


class ScopeEventsAdapter(BaseAdapter):
    """Module 02 ``scope_change_events`` -> canonical events."""

    source_module = SOURCE_SCOPE
    source_collection = "scope_change_events"
    timestamp_field = "detected_at"

    _HEALTH_TYPES = {"SCOPE_COLLECTION_FAILED", "SCOPE_COLLECTION_RECOVERED"}

    def get_supported_event_types(self) -> tuple:
        return (
            "SCOPE_RULE_ADDED", "SCOPE_RULE_REMOVED", "SCOPE_RULE_MODIFIED",
            "SCOPE_EXPANDED", "SCOPE_RESTRICTED", "SCOPE_CATEGORY_CHANGED",
            "SCOPE_RESTRICTION_CHANGED", "SCOPE_SOURCE_CHANGED",
            "SCOPE_COLLECTION_FAILED", "SCOPE_COLLECTION_RECOVERED",
            "SCOPE_CONFLICT_DETECTED", "ASSET_SCOPE_RECLASSIFIED",
        )

    def normalize(self, raw: dict) -> dict | None:
        event_type = raw.get("event_type") or ""
        if event_type not in self.get_supported_event_types():
            return None
        category = (CATEGORY_PROVIDER_HEALTH if event_type in self._HEALTH_TYPES
                    else CATEGORY_SCOPE_CHANGE)
        occurred = raw.get("detected_at")
        if not isinstance(occurred, datetime):
            raise ValueError(f"scope event {raw.get('_id')} has no detected_at")
        detail = raw.get("detail") or {}
        return make_event(
            event_type=event_type, event_category=category,
            source_module=self.source_module, source_collection=self.source_collection,
            source_id=raw.get("_id"), occurred_at=occurred,
            program_id=raw.get("program_id"),
            previous_value={"version": raw.get("old_version")},
            new_value={"version": raw.get("new_version"), "detail": detail},
            confidence=_confidence(raw.get("confidence"), 0.8),
            source_provider=raw.get("source"),
            evidence={
                "impact": raw.get("impact"),
                "source_priority": raw.get("priority"),
                "source_priority_score": raw.get("priority_score"),
                "priority_factors": raw.get("priority_factors") or [],
                "program_name": raw.get("program_name"),
                "slug": raw.get("slug"),
            },
            metadata={"impact": raw.get("impact")},
        )


class TechnologyEventsAdapter(BaseAdapter):
    """Module 03 ``technology_events`` -> canonical events."""

    source_module = SOURCE_TECHNOLOGY
    source_collection = "technology_events"
    timestamp_field = "created_at"

    _EXPOSURE_HINTS = ("END_OF_LIFE", "ADVISORY_MATCH", "POSSIBLE_EXPOSURE",
                       "OUTDATED_TECHNOLOGY", "NEEDS_MANUAL_REVIEW")

    def get_supported_event_types(self) -> tuple:
        return (
            "TECHNOLOGY_FIRST_SEEN", "TECHNOLOGY_REDISCOVERED",
            "TECHNOLOGY_REMOVED_FROM_OBSERVATION", "TECHNOLOGY_VERSION_CHANGED",
            "TECHNOLOGY_CONFIDENCE_CHANGED", "TECHNOLOGY_CATEGORY_CHANGED",
            "TECHNOLOGY_CONFLICT_DETECTED", "TECHNOLOGY_PROVIDER_FAILED",
        )

    def normalize(self, raw: dict) -> dict | None:
        event_type = raw.get("event_type") or ""
        if event_type not in self.get_supported_event_types():
            return None
        if event_type == "TECHNOLOGY_PROVIDER_FAILED":
            category = CATEGORY_PROVIDER_HEALTH
        elif self._has_exposure_hint(raw):
            category = CATEGORY_TECHNOLOGY_EXPOSURE
        else:
            category = CATEGORY_TECHNOLOGY_CHANGE
        occurred = raw.get("created_at")
        if not isinstance(occurred, datetime):
            raise ValueError(f"technology event {raw.get('_id')} has no created_at")
        return make_event(
            event_type=event_type, event_category=category,
            source_module=self.source_module, source_collection=self.source_collection,
            source_id=raw.get("_id"), occurred_at=occurred,
            program_id=raw.get("program_id"), asset_id=raw.get("asset_id"),
            previous_value=raw.get("old"), new_value=raw.get("new"),
            confidence=0.5 if event_type == "TECHNOLOGY_PROVIDER_FAILED" else 0.8,
            source_provider=raw.get("provider"),
            evidence={
                "technology": raw.get("technology"),
                "hostname": raw.get("hostname"),
                "detail": raw.get("detail") or {},
                "source_priority": raw.get("priority"),
            },
            metadata={"technology": raw.get("technology"),
                      "hostname": raw.get("hostname")},
        )

    def _has_exposure_hint(self, raw: dict) -> bool:
        detail = raw.get("detail") or {}
        labels = detail.get("labels") or detail.get("exposure_labels") or []
        return any(label in self._EXPOSURE_HINTS for label in labels)


class PlatformChangesAdapter(BaseAdapter):
    """Legacy ``changes`` collection -> program-level canonical events.

    Only program lifecycle changes are ingested here. Legacy
    ``scope_added``/``scope_removed`` rows are intentionally skipped:
    Module 02 already emits richer, semantic scope events for the same
    underlying change, and ingesting both would double-count.
    """

    source_module = SOURCE_PLATFORM
    source_collection = "changes"
    timestamp_field = "detected_at"

    _TYPES = {
        "program_added": "PROGRAM_ADDED",
        "program_removed": "PROGRAM_REMOVED",
        "program_updated": "PROGRAM_UPDATED",
        "program_paused": "PROGRAM_PAUSED",
        "program_reopened": "PROGRAM_REOPENED",
    }

    def get_supported_event_types(self) -> tuple:
        return tuple(self._TYPES.values())

    def normalize(self, raw: dict) -> dict | None:
        mapped = self._TYPES.get(raw.get("type") or "")
        if mapped is None:
            return None  # legacy scope rows: covered by Module 02
        occurred = raw.get("detected_at")
        if not isinstance(occurred, datetime):
            raise ValueError(f"platform change {raw.get('_id')} has no detected_at")
        return make_event(
            event_type=mapped, event_category=CATEGORY_PROGRAM_CHANGE,
            source_module=self.source_module, source_collection=self.source_collection,
            source_id=raw.get("_id"), occurred_at=occurred,
            previous_value=None,
            new_value={"slug": raw.get("slug"), "program_name": raw.get("program_name"),
                       "target": raw.get("target")},
            confidence=0.9, source_provider=raw.get("source"),
            evidence={"slug": raw.get("slug"), "program_name": raw.get("program_name")},
        )


def default_adapters() -> list[BaseAdapter]:
    return [
        AssetEventsAdapter(),
        ScopeEventsAdapter(),
        TechnologyEventsAdapter(),
        PlatformChangesAdapter(),
    ]
