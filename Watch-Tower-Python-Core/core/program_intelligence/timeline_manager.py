"""Unified program timeline — merges real events across modules.

Reads (never writes) from Module 6 program events, Module 02 scope change
events, Module 01 asset events, Module 03 technology events and Module 05
recon runs. Paginated and date-filterable.
"""

from __future__ import annotations

import logging
from datetime import datetime

from core.asset_intelligence.store import ASSET_EVENTS, ASSETS
from core.program_intelligence.models import (
    PROGRAM_EVENTS, RESEARCH_PLANS, TIMELINE_ASSET, TIMELINE_PLAN,
    TIMELINE_PROGRAM, TIMELINE_RECON, TIMELINE_RECOMMENDATION, TIMELINE_SCOPE,
    TIMELINE_SOURCES, TIMELINE_TECHNOLOGY, TIMELINE_SCAN_LIMIT,
)
from core.recon.store import WORKFLOW_RUNS
from core.scope_intelligence.store import SCOPE_CHANGE_EVENTS
from core.technology_intelligence.store import TECHNOLOGY_EVENTS

log = logging.getLogger(__name__)

MAX_LIMIT = 200


def _within(item, date_from, date_to) -> bool:
    at = item.get("occurred_at")
    if at is None:
        return False
    if date_from and at < date_from:
        return False
    if date_to and at > date_to:
        return False
    return True


def _safe_find(db, collection: str, query: dict, sort_field: str, limit: int):
    try:
        return list(db[collection].find(query).sort(sort_field, -1).limit(limit))
    except Exception as exc:  # noqa: BLE001
        log.warning("timeline source %s unavailable: %s", collection, exc)
        return []


def _program_events(db, program_id, limit):
    items = []
    for ev in _safe_find(db, PROGRAM_EVENTS, {"program_id": program_id}, "occurred_at", limit):
        source = TIMELINE_RECOMMENDATION if str(ev.get("event_type", "")).startswith("RECOMMENDATION_") \
            else TIMELINE_PLAN if str(ev.get("event_type", "")).startswith("PLAN_") \
            else TIMELINE_PROGRAM
        items.append({
            "id": str(ev.get("_id")),
            "source": source,
            "event_type": ev.get("event_type"),
            "occurred_at": ev.get("occurred_at") or ev.get("observed_at"),
            "summary": ev.get("summary") or ev.get("event_type"),
            "evidence": ev.get("evidence") or {},
            "provenance": ev.get("provenance") or "program-intelligence",
        })
    return items


def _scope_events(db, program_id, limit):
    items = []
    for ev in _safe_find(db, SCOPE_CHANGE_EVENTS, {"program_id": program_id}, "detected_at", limit):
        detail = ev.get("detail") or {}
        rule = (detail.get("rule") or detail.get("new_rule") or {})
        value = rule.get("value") or detail.get("value") or ""
        items.append({
            "id": str(ev.get("_id")),
            "source": TIMELINE_SCOPE,
            "event_type": ev.get("event_type"),
            "occurred_at": ev.get("detected_at"),
            "summary": f"{ev.get('event_type')} {value}".strip(),
            "evidence": {"impact": ev.get("impact"), "detail": detail},
            "provenance": "module02-scope-intelligence",
        })
    return items


def _asset_events(db, program_id, limit):
    asset_ids = []
    try:
        asset_ids = [a["_id"] for a in db[ASSETS].find({"program_ids": program_id}, {"_id": 1}).limit(5000)]
    except Exception as exc:  # noqa: BLE001
        log.warning("asset id lookup failed for timeline: %s", exc)
        return []
    if not asset_ids:
        return []
    items = []
    query = {"asset_id": {"$in": asset_ids}}
    for ev in _safe_find(db, ASSET_EVENTS, query, "timestamp", limit):
        items.append({
            "id": str(ev.get("_id")),
            "source": TIMELINE_ASSET,
            "event_type": ev.get("event_type"),
            "occurred_at": ev.get("timestamp"),
            "summary": f"{ev.get('event_type')} {(ev.get('metadata') or {}).get('canonical_value', '')}".strip(),
            "evidence": {"new_value": ev.get("new_value"), "previous_value": ev.get("previous_value"),
                         "source": ev.get("source")},
            "provenance": "module01-asset-intelligence",
        })
    return items


def _technology_events(db, program_id, limit):
    items = []
    query = {"program_id": program_id}
    for ev in _safe_find(db, TECHNOLOGY_EVENTS, query, "created_at", limit):
        items.append({
            "id": str(ev.get("_id")),
            "source": TIMELINE_TECHNOLOGY,
            "event_type": ev.get("event_type"),
            "occurred_at": ev.get("created_at"),
            "summary": f"{ev.get('event_type')} {ev.get('technology') or ''}".strip(),
            "evidence": {"technology": ev.get("technology"), "old": ev.get("old"), "new": ev.get("new")},
            "provenance": "module03-technology-intelligence",
        })
    return items


def _recon_runs(db, program_id, limit):
    items = []
    query = {"$or": [{"program_id": program_id}, {"target_program_id": program_id}]}
    for run in _safe_find(db, WORKFLOW_RUNS, query, "created_at", limit):
        items.append({
            "id": str(run.get("_id")),
            "source": TIMELINE_RECON,
            "event_type": f"RECON_{run.get('status') or 'UNKNOWN'}",
            "occurred_at": run.get("created_at"),
            "summary": f"recon workflow {run.get('workflow_key') or run.get('workflow_id')} -> {run.get('status')}",
            "evidence": {"run_id": str(run.get("_id")), "trigger": run.get("trigger"),
                         "discovered_assets": run.get("discovered_assets")},
            "provenance": "module05-recon-automation",
        })
    return items


_LOADERS = {
    TIMELINE_PROGRAM: _program_events,
    TIMELINE_SCOPE: _scope_events,
    TIMELINE_ASSET: _asset_events,
    TIMELINE_TECHNOLOGY: _technology_events,
    TIMELINE_RECON: _recon_runs,
}


def program_timeline(db, program_id, *, source: str | None = None,
                     event_type: str | None = None,
                     date_from: datetime | None = None, date_to: datetime | None = None,
                     limit: int = 50, offset: int = 0) -> dict:
    limit = max(1, min(int(limit or 50), MAX_LIMIT))
    offset = max(0, int(offset or 0))
    per_source = TIMELINE_SCAN_LIMIT
    items: list[dict] = []
    requested = [source] if source in TIMELINE_SOURCES else list(_LOADERS)
    load_program = source is None or source in (TIMELINE_PROGRAM, TIMELINE_RECOMMENDATION, TIMELINE_PLAN)
    if load_program:
        items.extend(_program_events(db, program_id, per_source))
    for name in requested:
        if name in (TIMELINE_PROGRAM, TIMELINE_RECOMMENDATION, TIMELINE_PLAN):
            continue  # program events already loaded above
        loader = _LOADERS.get(name)
        if loader:
            items.extend(loader(db, program_id, per_source))

    items = [i for i in items if (i.get("occurred_at") is not None)]
    if source:
        items = [i for i in items if i["source"] == source]
    if event_type:
        items = [i for i in items if str(i.get("event_type")) == event_type]
    items = [i for i in items if _within(i, date_from, date_to)]
    items.sort(key=lambda i: i["occurred_at"], reverse=True)
    total = len(items)
    page = items[offset:offset + limit]
    return {"program_id": program_id, "items": page, "total": total,
            "limit": limit, "offset": offset,
            "sources": list(_LOADERS) + [TIMELINE_RECOMMENDATION, TIMELINE_PLAN]}
