"""Asset intelligence integration for a program (Module 01 reuse).

Assets are signals, never vulnerability evidence. Every field states its
provenance: discovery source, first/last observation, confidence.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta

from core.asset_intelligence.store import ASSETS
from core.diff import utcnow
from core.program_intelligence.timeutils import aware

log = logging.getLogger(__name__)

STALE_DAYS = 30

import re

_API_RE = re.compile(r"(/api(/|$|\?)|graphql|swagger|openapi|/rest/|/v\d+/)", re.I)


def analyze_assets(db, program_id, *, now=None, window_days: int = 30) -> dict:
    now = now or utcnow()
    cutoff = now - timedelta(days=window_days)
    try:
        assets = list(db[ASSETS].find({"program_ids": program_id}))
    except Exception as exc:  # noqa: BLE001 - missing collection -> documented absence
        log.warning("assets unavailable for %s: %s", program_id, exc)
        return {"available": False, "program_id": program_id, "reason": str(exc),
                "total_assets": 0, "by_type": {}, "by_status": {}, "by_scope_status": {},
                "stale_assets": 0, "new_assets_in_window": 0, "mean_confidence": None}

    by_type = Counter(a.get("asset_type") for a in assets)
    by_status = Counter(a.get("status") for a in assets)
    by_scope = Counter(a.get("scope_status") for a in assets)
    stale = sum(1 for a in assets if aware(a.get("last_seen")) is not None and aware(a.get("last_seen")) < now - timedelta(days=STALE_DAYS))
    new_in_window = sum(1 for a in assets if aware(a.get("first_seen")) is not None and aware(a.get("first_seen")) >= cutoff)
    confidences = [float(a.get("confidence") or 0.0) for a in assets]
    mean_confidence = round(sum(confidences) / len(confidences), 3) if confidences else None
    api_assets_count = sum(1 for a in assets
                           if _API_RE.search(str(a.get("canonical_value") or "")))
    providers: Counter = Counter()
    for a in assets:
        for p in a.get("providers") or []:
            providers[p] += 1

    return {
        "available": True,
        "program_id": program_id,
        "total_assets": len(assets),
        "by_type": dict(by_type),
        "by_status": dict(by_status),
        "by_scope_status": dict(by_scope),
        "http_available": by_status.get("ACTIVE", 0),
        "stale_assets": stale,
        "new_assets_in_window": new_in_window,
        "mean_confidence": mean_confidence,
        "api_assets_count": api_assets_count,
        "discovery_sources": dict(providers),
        "window_days": window_days,
        "provenance": "module01-asset-intelligence",
    }
